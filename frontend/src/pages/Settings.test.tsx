import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import SettingsPage from "./Settings";

function settings(active: "gemini" | "openai", available: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const response = { live_configured: true, model_provider: active, openai_available: available };
  const fetcher = vi.fn(async (url: string, options?: RequestInit) => {
    if (url.endsWith("/preferences")) return Response.json({ preferred_currency: "INR", supported_currencies: ["INR"] });
    if (url.endsWith("/provider")) return Response.json({ ...response, ...JSON.parse(String(options?.body)) });
    return Response.json(response);
  });
  vi.stubGlobal("fetch", fetcher);
  render(<QueryClientProvider client={client}><SettingsPage /></QueryClientProvider>);
  return fetcher;
}

afterEach(() => vi.unstubAllGlobals());

it("saves provider without sending credentials or changing currency", async () => {
  const user = userEvent.setup();
  const fetcher = settings("gemini", true);
  const choice = await screen.findByLabelText("AI provider");
  expect(choice).toHaveValue("gemini");
  await user.selectOptions(choice, "openai");
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith("/provider"))).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "Save provider" }));
  expect(await screen.findByText("OpenAI saved.")).toBeVisible();
  const writes = fetcher.mock.calls.filter(([url]) => url.endsWith("/provider"));
  expect(writes).toHaveLength(1);
  expect(JSON.parse(String(writes[0][1]?.body))).toEqual({ model_provider: "openai" });
  expect(screen.getByLabelText("Default report currency")).toHaveValue("INR");
});

it("blocks unverified OpenAI but permits a return to Gemini", async () => {
  const user = userEvent.setup();
  settings("openai", false);
  const choice = await screen.findByLabelText("AI provider");
  expect(screen.getByRole("option", { name: /OpenAI/ })).toBeDisabled();
  await user.selectOptions(choice, "gemini");
  await user.click(screen.getByRole("button", { name: "Save provider" }));
  expect(await screen.findByText("Gemini saved.")).toBeVisible();
});
