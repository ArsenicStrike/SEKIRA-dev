import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { App } from "@/app/App";

describe("App", () => {
  it("merender RouterProvider", async () => {
    render(<App />);
    // AppShell TopBar is the stable landmark
    expect(await screen.findByText("SEKIRA")).toBeInTheDocument();
  });
});
