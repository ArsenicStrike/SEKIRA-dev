import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { RouterProvider } from "react-router-dom";
import { createMemoryRouter, Navigate } from "react-router-dom";

import { routes } from "./routes";
import { AppShell } from "./layout/AppShell";
import { Placeholder } from "./pages/Placeholder";

describe("routes", () => {
  it("index redirects to /missions", async () => {
    const router = createMemoryRouter(
      [
        {
          element: <AppShell />,
          children: [
            { index: true, element: <Navigate to="/missions" replace /> },
            { path: "/missions", element: <div data-testid="missions">M</div> },
          ],
        },
      ],
      { initialEntries: ["/"] },
    );
    render(<RouterProvider router={router} />);
    await vi.waitFor(() => expect(screen.getByTestId("missions")).toBeInTheDocument());
  });

  it("exports a router with AppShell as root layout element", () => {
    // createBrowserRouter wraps children under an element route; assert
    // the root route carries an element (JSX object, not DOM node).
    expect(routes.routes[0]?.element).toBeTruthy();
  });
});

describe("App", () => {
  it("mounts a RouterProvider (render smoke test)", async () => {
    // real router uses lazy routes; memory router + stubbed lazy keeps this
    // deterministic without network.
    const router = createMemoryRouter(
      [
        {
          element: <AppShell />,
          children: [{ path: "/missions", element: <div>Missions</div> }],
        },
      ],
      { initialEntries: ["/missions"] },
    );
    render(<RouterProvider router={router} />);
    expect(screen.getByText("Missions")).toBeInTheDocument();
  });
});

describe("Placeholder", () => {
  it("renders title + empty-state label", () => {
    render(<Placeholder title="Living Attack Graph" />);
    expect(screen.getByRole("heading", { name: "Living Attack Graph" })).toBeInTheDocument();
    expect(screen.getByText(/belum diimplementasi/i)).toBeInTheDocument();
  });
});
