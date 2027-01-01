import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { LeftSidebar, RightSidebar } from "./Sidebar";

describe("LeftSidebar (WORKSPACE)", () => {
  it("renders the workspace nav items from frontend.md §1", () => {
    render(<LeftSidebar />);
    for (const item of [
      "Dashboard",
      "Mission Control",
      "Objectives",
      "Attack Graph",
      "Sessions",
      "Findings",
      "Reports",
      "Logs & Events",
      "Data Explorer",
      "Artifacts & Outputs",
      "Memory",
    ]) {
      expect(screen.getByText(item)).toBeInTheDocument();
    }
  });
});

describe("RightSidebar (OPERATIONS)", () => {
  it("renders the operations items with status labels", () => {
    render(<RightSidebar />);
    for (const item of [
      "Kill Switch",
      "Approvals",
      "Budget",
      "Loop Inspector",
      "Scope",
      "Model & Tools",
      "Connection",
      "System Health",
    ]) {
      expect(screen.getByText(item)).toBeInTheDocument();
    }
  });
});
