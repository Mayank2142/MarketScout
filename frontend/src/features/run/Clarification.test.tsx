import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { RunSnapshot } from "./contracts";
import { Clarification } from "./Clarification";

const run: RunSnapshot = {
  run_id: "460570ed-aac3-4e8b-93f3-f2adba266e01", status: "waiting_input", stage: "clarify_interrupt",
  scope: null, clarification_round: 1, pending_questions: [{ id: "r1-q1", text: "Which role?" }, { id: "r1-q2", text: "Which city?" }],
  unresolved_questions: [], interrupt_id: "interrupt", as_of_utc: null, error_code: null,
  progress_counts: {}, search_stop_reason: null, search_incomplete: false, brief_available: false,
};

it("validates each reply and sends the actual checkpoint question IDs", async () => {
  const user = userEvent.setup();
  const resume = vi.fn();
  render(<Clarification run={run} busy={false} onResume={resume} onCancel={() => {}} />);
  await user.type(screen.getByLabelText("Which role?"), "  Mechanical engineer  ");
  await user.click(screen.getByRole("button", { name: "Resume search" }));
  expect(await screen.findByText("Enter an answer.")).toBeVisible();
  expect(resume).toHaveBeenCalledTimes(0);
  await user.type(screen.getByLabelText("Which city?"), "Austin, Texas");
  await user.click(screen.getByRole("button", { name: "Resume search" }));
  await waitFor(() => expect(resume).toHaveBeenCalledExactlyOnceWith({
    "r1-q1": "Mechanical engineer", "r1-q2": "Austin, Texas",
  }));
});

it("allows cancellation without answering the intake questions", async () => {
  const cancel = vi.fn();
  render(<Clarification run={run} busy={false} onResume={() => {}} onCancel={cancel} />);
  await userEvent.click(screen.getByRole("button", { name: "Cancel run" }));
  expect(cancel).toHaveBeenCalledTimes(1);
});
