import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { StopReasonBanner } from "./StopReasonBanner";

describe("StopReasonBanner", () => {
  it("renders nothing for RUNNING", () => {
    const { container } = render(<StopReasonBanner status="RUNNING" reason={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders STUCK with reason + guidance hint", () => {
    render(<StopReasonBanner status="STUCK" reason="loop halted" />);
    expect(screen.getAllByText(/STUCK/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/loop halted/i)).toBeInTheDocument();
    expect(screen.getByText(/Guidance dapat diberikan/i)).toBeInTheDocument();
  });

  it("renders WAITING_APPROVAL and PAUSED", () => {
    const { rerender } = render(<StopReasonBanner status="WAITING_APPROVAL" reason={null} />);
    expect(screen.getAllByText(/WAITING_APPROVAL/i).length).toBeGreaterThan(0);
    rerender(<StopReasonBanner status="PAUSED" reason="turn boundary" />);
    expect(screen.getAllByText(/PAUSED/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/turn boundary/i).length).toBeGreaterThan(0);
  });
});
