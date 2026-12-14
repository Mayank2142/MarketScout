import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { useDraft } from "../lib/drafts";
import { makeQueryClient, SessionControls, SessionGate } from "./SessionGate";

vi.mock("./MarketGlobe", () => ({ MarketGlobe: () => null }));

function Member() {
  const [saved] = useDraft("search", { request: "", reviewSearchPlan: false });
  return <><SessionControls /><p>Private workspace</p><p>{saved.request}</p>{saved.reviewSearchPlan && <span>Review first</span>}</>;
}

function mount() {
  const fetcher = vi.fn(async (url: string, options: RequestInit) => {
    if (!url.startsWith("/api/v1/session")) throw new Error("Unexpected guest request");
    return Response.json({ shared: true, user: options.body && !url.endsWith("/end") ? "member" : null });
  });
  vi.stubGlobal("fetch", fetcher);
  vi.stubGlobal("scrollTo", vi.fn());
  render(<QueryClientProvider client={makeQueryClient()}><SessionGate><Member /></SessionGate></QueryClientProvider>);
  return fetcher;
}

afterEach(() => vi.unstubAllGlobals());

it("opens public briefs without requiring a key or calling providers", async () => {
  const user = userEvent.setup();
  const fetcher = mount();
  await screen.findByRole("link", { name: "Continue as guest" });
  expect(screen.queryByLabelText("Access key")).toBeNull();
  expect(screen.queryByText("Private workspace")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Next sample market" }));
  expect(screen.getByRole("heading", { name: "Mechanical Engineer" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Compare sample coverage" }));
  expect(screen.getByRole("table")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  expect(screen.getByRole("dialog")).toBeVisible();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("hands off a planner draft once, requires review and clears it on logout", async () => {
  const user = userEvent.setup();
  const fetcher = mount();
  await user.type(await screen.findByLabelText("Job title"), "Data Analyst");
  await user.type(screen.getByLabelText("Location"), "Pune");
  await user.click(screen.getByRole("button", { name: "Create request" }));
  expect(fetcher).toHaveBeenCalledTimes(1);
  await user.click(screen.getByRole("button", { name: "Sign in with this request" }));
  await user.type(screen.getByLabelText("Access key"), "test-only");
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Sign in" }));
  expect(await screen.findByText("Review first")).toBeVisible();
  expect(screen.getByText("Data Analyst in Pune in the last 30 days")).toBeVisible();
  expect(location.href).not.toContain("Pune");
  await user.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("Job title")).toHaveValue("");
  expect(screen.queryByText("Private workspace")).toBeNull();
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual(["/api/v1/session", "/api/v1/session", "/api/v1/session/end"]);
});
