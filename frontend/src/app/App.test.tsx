import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { App } from "@/app/App";

describe("App", () => {
  it("merender shell dasar", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "SEKIRA" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Frontend scaffold siap");
  });
});
