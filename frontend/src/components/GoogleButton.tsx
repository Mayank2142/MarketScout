import { useQuery, useMutation } from "@tanstack/react-query";
import { initializeApp, getApps } from "firebase/app";
import { GoogleAuthProvider, initializeAuth, inMemoryPersistence, browserPopupRedirectResolver, signInWithPopup, signOut, type Auth } from "firebase/auth";
import { z } from "zod/mini";
import { ApiError, errorMessage } from "../lib/api";
import { Notice } from "./ui/feedback";

const config = z.object({ projectId: z.string(), apiKey: z.string(), appId: z.string(), authDomain: z.string() });
let instance: Auth | undefined;

async function prepare({ signal }: { signal: AbortSignal }) {
  if (instance) return instance;
  // Firebase Hosting publishes this public web configuration at runtime.
  const response = await fetch("/__/firebase/init.json", { signal, redirect: "error" });
  if (!response.ok) throw new Error("Firebase configuration unavailable");
  const values = config.parse(await response.json());
  if (values.projectId !== import.meta.env.VITE_FIREBASE_PROJECT ||
      values.authDomain !== values.projectId + ".firebaseapp.com") throw new Error("Unexpected auth project");
  const app = getApps().find(a => a.name === "scout") ?? initializeApp(values, "scout");
  return instance ??= initializeAuth(app, {
    persistence: inMemoryPersistence, popupRedirectResolver: browserPopupRedirectResolver,
  });
}

function explain(problem: unknown) {
  if (problem instanceof ApiError) return errorMessage(problem);
  const code = problem instanceof Error && "code" in problem ? problem.code : null;
  if (code === "auth/popup-blocked") return "Allow a Google sign-in popup for this site and try again.";
  if (code === "auth/popup-closed-by-user") return "Google sign-in closed. You can try again.";
  return "Google sign-in is unavailable. Try again or use a workspace key.";
}

export default function GoogleButton({ exchange, busy, onBusy }: {
  exchange: (token: string) => Promise<void>; busy: boolean; onBusy: (value: boolean) => void;
}) {
  const auth = useQuery({ queryKey: ["firebase-web"], queryFn: prepare, staleTime: Infinity, retry: false });
  const login = useMutation({
    mutationFn: async () => {
      if (!auth.data) return;
      const provider = new GoogleAuthProvider();
      provider.setCustomParameters({ prompt: "select_account" });
      try {
        const result = await signInWithPopup(auth.data, provider);
        await exchange(await result.user.getIdToken());
      } finally {
        await signOut(auth.data).catch(() => undefined);
      }
    },
    gcTime: 0, retry: false,
    onSettled: () => onBusy(false),
  });
  return <div className="ms-google">
    <button type="button" disabled={busy || login.isPending || auth.isPending} onClick={() => {
      if (auth.isError) { void auth.refetch(); return; }
      onBusy(true);
      login.mutate();
    }}>
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
        <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.07 5.07 0 0 1-2.2 3.32v2.76h3.57c2.09-1.92 3.27-4.74 3.27-8.09z"/>
        <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.76c-.98.66-2.24 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84A11 11 0 0 0 12 23z"/>
        <path fill="#FBBC05" d="M5.84 14.09A6.6 6.6 0 0 1 5.5 12c0-.73.13-1.43.34-2.09V7.07H2.18A11 11 0 0 0 1 12c0 1.77.43 3.45 1.18 4.93z"/>
        <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.2 1.64l3.15-3.15A10.56 10.56 0 0 0 12 1a11 11 0 0 0-9.82 6.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
      </svg>
      {auth.isError ? "Retry Google sign-in" : login.isPending ? "Signing in…" : "Continue with Google"}
    </button>
    {auth.isError && <Notice error>{explain(auth.error)}</Notice>}
    {login.isError && <Notice error>{explain(login.error)}</Notice>}
  </div>;
}
