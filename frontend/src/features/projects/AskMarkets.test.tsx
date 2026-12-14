import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AskMarkets } from "./AskMarkets";

function board(source: "live" | "fixture") {
  const item = { id: "private", name: "project", role: "", goal: "", notes: "Private notes",
    revision: 1, archived: false, source, markets: [] };
  const client = new QueryClient();
  client.setQueryData(["settings"], { live_configured: true, model_provider: "gemini" });
  render(<QueryClientProvider client={client}>
    <AskMarkets item={item} reports={[]} change={vi.fn()} busy={false} />
  </QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

it("previews a translation without sending project data or automatically asking", async () => {
  const user = userEvent.setup();
  const fetcher = vi.fn().mockResolvedValue(Response.json({ question: "Pay in Pune?" }));
  vi.stubGlobal("fetch", fetcher);
  board("live");
  const input = screen.getByLabelText("Market question");
  await user.type(input, "पुणे में वेतन?");
  expect(fetcher).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: /Translate to English/ }));
  expect(await screen.findByText("Pay in Pune?")).toBeVisible();
  expect(input).toHaveValue("पुणे में वेतन?");
  expect(fetcher.mock.calls[0][0]).toBe("/api/v1/projects/private/translate");
  expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual({ question: "पुणे में वेतन?" });
  await user.click(screen.getByRole("button", { name: "Use translation" }));
  expect(input).toHaveValue("Pay in Pune?");
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("keeps the fixture board offline", () => {
  board("fixture");
  expect(screen.queryByRole("button", { name: /Translate to English/ })).toBeNull();
});
