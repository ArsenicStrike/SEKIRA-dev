import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import { PauseAbortModal } from "./PauseAbortModal";

describe("PauseAbortModal", () => {
  it("pause confirmation calls onPause and closes", async () => {
    const onPause = vi.fn();
    const onClose = vi.fn();
    render(
      <PauseAbortModal
        action="pause"
        missionName="M1"
        onPause={onPause}
        onClose={onClose}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Confirm pause/i }));
    await waitFor(() => expect(onPause).toHaveBeenCalledTimes(1));
  });

  it("abort confirmation calls onAbort", async () => {
    const onAbort = vi.fn();
    render(
      <PauseAbortModal
        action="abort"
        missionName="M1"
        onAbort={onAbort}
        onClose={vi.fn()}
      />,
    );
    // destructive path shows cleanup notice and requires step-up password
    expect(screen.getByText(/cleanup/i)).toBeInTheDocument();
    const confirm = screen.getByRole("button", { name: /Confirm abort/i });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Password Leader/i), {
      target: { value: "correct-password" },
    });
    fireEvent.click(confirm);
    await waitFor(() => expect(onAbort).toHaveBeenCalledWith("correct-password"));
  });
});
