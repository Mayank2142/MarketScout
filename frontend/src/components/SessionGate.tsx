import { QueryClient, QueryClientProvider, queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, LogOut } from "lucide-react";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { z } from "zod/mini";
import { ApiError, errorMessage, scoutJson } from "../lib/api";
import { DraftContext } from "../lib/drafts";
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

function SignIn({ onChange }: { onChange: (session: Session) => void }) {
  const [key, setKey] = useState("");
  const signIn = useMutation({
    mutationFn: () => scoutJson("/session", sessionSchema, { body: { access_key: key.trim() } }),
    onSuccess: onChange,
    gcTime: 0,
  });
  return <main className="shell session-page">
    <section className="surface session-card" aria-labelledby="sign-in-title">
      <KeyRound size={25} aria-hidden="true" />
      <h1 id="sign-in-title">Sign in to Market Scout</h1>
      <p className="muted">Use the access key issued by your workspace administrator.</p>
      <form className="stack" onSubmit={(event) => { event.preventDefault(); if (!signIn.isPending && key.trim()) signIn.mutate(); }}>
        <label className="field">Access key
          <input className="control" type="password" autoComplete="current-password" maxLength={100}
            required value={key} onChange={(event) => setKey(event.target.value)} />
        </label>
        {signIn.isError && <Notice error>{errorMessage(signIn.error)}</Notice>}
        <Button type="submit" variant="primary" disabled={signIn.isPending || !key.trim()}>
          {signIn.isPending ? "Signing in…" : "Sign in"}
        </Button>
      </form>
    </section>
  </main>;
}

export function SessionControls() {
  const session = useContext(SessionContext);
  const signOut = useMutation({
    mutationFn: () => scoutJson("/session/end", sessionSchema, { body: {} }),
    onSuccess: (value) => session?.onChange(value),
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

function PrivateWorkspace({ user, onChange, children }: { user: string | null; onChange: (session: Session) => void; children: ReactNode }) {
  const [client] = useState(makeQueryClient);
  const [drafts] = useState(() => new Map<string, unknown>());
  useEffect(() => () => client.clear(), [client]);
  return <SessionContext.Provider value={user ? { user, onChange } : null}>
    <DraftContext.Provider value={drafts}><QueryClientProvider client={client}>{children}</QueryClientProvider></DraftContext.Provider>
  </SessionContext.Provider>;
}

export function SessionGate({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const session = useQuery(sessionQuery);
  useEffect(() => {
    const expired = () => {
      void client.cancelQueries({ queryKey: sessionQuery.queryKey });
      client.setQueryData(sessionQuery.queryKey, { shared: true, user: null });
    };
    window.addEventListener("scout:session-ended", expired);
    return () => window.removeEventListener("scout:session-ended", expired);
  }, [client]);
  const change = (value: Session) => {
    void client.cancelQueries({ queryKey: sessionQuery.queryKey });
    client.setQueryData(sessionQuery.queryKey, value);
  };

  if (session.isPending) return <div className="shell session-page"><Loading label="Opening workspace…" /></div>;
  if (session.isError) return <div className="shell session-page"><Notice error>
    {errorMessage(session.error)} <Button variant="quiet" onClick={() => void session.refetch()}>Retry</Button>
  </Notice></div>;
  if (session.data.shared && !session.data.user) return <SignIn onChange={change} />;
  return <PrivateWorkspace key={session.data.shared ? "user:" + session.data.user : "local"}
    user={session.data.user} onChange={change}>{children}</PrivateWorkspace>;
}
