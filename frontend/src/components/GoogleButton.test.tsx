import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import GoogleButton from "./GoogleButton";

const mocks = vi.hoisted(() => ({ popup: vi.fn(), out: vi.fn(async () => undefined) }));
vi.mock("firebase/app", () => ({ initializeApp: () => ({}), getApps: () => [] }));
vi.mock("firebase/auth", () => ({
  GoogleAuthProvider: class { setCustomParameters() {} },
  initializeAuth: () => ({}), inMemoryPersistence: {}, browserPopupRedirectResolver: {},
  signInWithPopup: mocks.popup, signOut: mocks.out,
}));

function mount() {
  const exchange = vi.fn(async () => undefined);
  vi.stubEnv("VITE_FIREBASE_PROJECT", "scout-test");
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({
    projectId: "scout-test", authDomain: "scout-test.firebaseapp.com",
    appId: "example", apiKey: "test-only",
  })));
  render(<QueryClientProvider client={new QueryClient()}>
    <GoogleButton busy={false} onBusy={vi.fn()} exchange={exchange} />
  </QueryClientProvider>);
  return exchange;
}

afterEach(() => {
  vi.clearAllMocks();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("exchanges just the Firebase proof and ends SDK sign-in", async () => {
  mocks.popup.mockResolvedValueOnce({ user: { getIdToken: async () => "proof" } });
  const exchange = mount();
  const button = screen.getByRole("button", { name: "Continue with Google" });
  await waitFor(() => expect(button).toBeEnabled());
  await userEvent.click(button);
  await waitFor(() => expect(mocks.out).toHaveBeenCalledOnce());
  expect(exchange).toHaveBeenCalledWith("proof");
  expect(localStorage.length).toBe(0);
});

it("recovers from a blocked popup without opening a session", async () => {
  mocks.popup.mockRejectedValueOnce(Object.assign(new Error("blocked"), { code: "auth/popup-blocked" }));
  const exchange = mount();
  const button = screen.getByRole("button", { name: "Continue with Google" });
  await waitFor(() => expect(button).toBeEnabled());
  await userEvent.click(button);
  expect(await screen.findByText(/Allow a Google sign-in popup/)).toBeVisible();
  expect(exchange).not.toHaveBeenCalled();
  expect(mocks.out).toHaveBeenCalledOnce();
});
