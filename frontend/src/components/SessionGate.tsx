import { QueryClient, QueryClientProvider, queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogOut } from "lucide-react";
import { lazy, Suspense, createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { z } from "zod/mini";
import { ApiError, errorMessage, scoutJson } from "../lib/api";
import { DraftContext } from "../lib/drafts";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "./ui/dialog";
import { Button } from "./ui/button";
import { Loading, Notice } from "./ui/feedback";

const sessionSchema = z.object({ shared: z.boolean(), user: z.nullable(z.string()) });
type Session = z.infer<typeof sessionSchema>;
const sessionQuery = queryOptions({
  queryKey: ["session"],
  queryFn: ({ signal }) => scoutJson("/session", sessionSchema, { signal }),
  staleTime: Infinity,
  refetchInterval: (query) => query.state.data?.user ? 30_000 : false,
  refetchOnWindowFocus: (query) => query.state.data?.shared ? "always" : false,
});

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: (count, error) => error instanceof ApiError && (error.status === 0 || error.status >= 500) && error.status !== 503 && count < 1 },
      mutations: { retry: false },
    },
  });
}

const SessionContext = createContext<{ user: string; onChange: (session: Session) => void } | null>(null);

const GoogleButton = lazy(() => import("./GoogleButton"));
const googleEnabled = Boolean(import.meta.env.VITE_FIREBASE_PROJECT);

async function exchange(body: { access_key: string } | { google_token: string }) {
  const session = await scoutJson("/session", sessionSchema, { body });
  if (import.meta.env.VITE_SCOUT_API_ORIGIN) {
    const verified = await scoutJson("/session", sessionSchema);
    if (!verified.user || verified.user !== session.user) throw new ApiError("cookies_blocked", 403);
  }
  return session;
}

function SignIn({ onChange }: { onChange: (session: Session) => void }) {
  const [key, setKey] = useState("");
  const [googleBusy, setGoogleBusy] = useState(false);
  const signIn = useMutation({
    mutationFn: () => exchange({ access_key: key.trim() }),
    onSuccess: onChange,
    gcTime: 0,
  });
  return <>
      <DialogTitle className="dialog-title">Member sign-in</DialogTitle>
      <DialogDescription className="dialog-description">{googleEnabled
        ? "Sign in to your own workspace for saved briefs and live research."
        : "Use your private workspace key to run live searches and open saved briefs."}</DialogDescription>
      {googleEnabled && <Suspense fallback={<Loading label="Loading Google sign-in…" />}>
        <GoogleButton busy={signIn.isPending} onBusy={setGoogleBusy}
          exchange={async google_token => onChange(await exchange({ google_token }))} />
        <div className="ms-or">or use a workspace key</div>
      </Suspense>}
      <form className="stack" onSubmit={(event) => { event.preventDefault(); if (!googleBusy && !signIn.isPending && key.trim()) signIn.mutate(); }}>
        <label className="field">Access key
          <input className="control" type="password" autoComplete="current-password" maxLength={100}
            required value={key} onChange={(event) => setKey(event.target.value)} />
        </label>
        {signIn.isError && <Notice error>{errorMessage(signIn.error)}</Notice>}
        <Button type="submit" variant="primary" disabled={googleBusy || signIn.isPending || !key.trim()}>
          {signIn.isPending ? "Signing in…" : "Sign in"}
        </Button>
      </form>
  </>;
}

const Landing = lazy(() => import("../pages/Landing"));

function PublicEntry({ onChange }: { onChange: (session: Session, request?: string) => void }) {
  const [request, setRequest] = useState<string>();
  const [open, setOpen] = useState(false);
  return <Suspense fallback={<Loading label="Opening Market Scout…" />}>
    <Landing onSignIn={(draft) => { setRequest(draft); setOpen(true); }} dialog={
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="ms-login">
          <SignIn onChange={(session) => onChange(session, request)} />
        </DialogContent>
      </Dialog>
    } />
  </Suspense>;
}

export function SharedOnly({ children }: { children: ReactNode }) {
  return useContext(SessionContext) ? <>{children}</> : null;
}

export function SessionControls() {
  const session = useContext(SessionContext);
  const signOut = useMutation({
    mutationFn: () => scoutJson("/session/end", sessionSchema, { body: {} }),
    onSuccess: (value) => {
      window.history.replaceState(null, "", "/");
      session?.onChange(value);
    },
  });
  if (!session) return null;
  return <div className="session-controls">
    <Button className="session-signout" aria-label="Sign out" title={"Signed in as " + session.user}
      disabled={signOut.isPending} onClick={() => signOut.mutate()}>
      <LogOut size={17} aria-hidden="true" /><span>Sign out</span>
    </Button>
    {signOut.isError && <span className="session-error" role="alert">Sign-out failed. Try again.</span>}
  </div>;
}

function PrivateWorkspace({ user, onChange, children, request }: { request?: string; user: string | null; onChange: (session: Session) => void; children: ReactNode }) {
  const [client] = useState(makeQueryClient);
  const [drafts] = useState(() => {
    const cache = new Map<string, unknown>();
    if (request) cache.set("search", { request, reviewSearchPlan: true, edited: true });
    return cache;
  });
  useEffect(() => {
    if (request) document.getElementById("hiring-request")?.focus();
  }, [request]);
  useEffect(() => () => client.clear(), [client]);
  return <SessionContext.Provider value={user ? { user, onChange } : null}>
    <DraftContext.Provider value={drafts}><QueryClientProvider client={client}>{children}</QueryClientProvider></DraftContext.Provider>
  </SessionContext.Provider>;
}

export function SessionGate({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const session = useQuery(sessionQuery);
  const [handoff, setHandoff] = useState<{ user: string; request: string }>();
  useEffect(() => {
    const expired = () => {
      setHandoff(undefined);
      void client.cancelQueries({ queryKey: sessionQuery.queryKey });
      client.setQueryData(sessionQuery.queryKey, { shared: true, user: null });
    };
    window.addEventListener("scout:session-ended", expired);
    return () => window.removeEventListener("scout:session-ended", expired);
  }, [client]);
  const change = (value: Session, request?: string) => {
    setHandoff(value.user && request ? { user: value.user, request } : undefined);
    if (request || ["#plan", "#briefs", "#product", "#faq", "#top"].includes(window.location.hash)) {
      window.history.replaceState(null, "", request ? "/" : window.location.pathname + window.location.search);
      window.scrollTo(0, 0);
    }
    void client.cancelQueries({ queryKey: sessionQuery.queryKey });
    client.setQueryData(sessionQuery.queryKey, value);
  };

  if (session.isPending) return <div className="shell session-page"><Loading label="Opening workspace…" /></div>;
  if (session.isError) return <div className="shell session-page"><Notice error>
    {errorMessage(session.error)} <Button variant="quiet" onClick={() => void session.refetch()}>Retry</Button>
  </Notice></div>;
  if (session.data.shared && !session.data.user) return <PublicEntry onChange={change} />;
  return <PrivateWorkspace key={session.data.shared ? "user:" + session.data.user : "local"}
    request={handoff && handoff.user === session.data.user ? handoff.request : undefined}
    user={session.data.user} onChange={change}>{children}</PrivateWorkspace>;
}
