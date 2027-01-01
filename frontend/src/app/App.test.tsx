import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";

import { App } from "@/app/App";

describe("App", () => {
  beforeEach(() => {
    // No real network in unit tests: the app pages call the shared API
    // client (same-origin fetch → /api/v1). Provide a minimal 200 stub so
    // render smoke tests stay deterministic; flow tests use fake-server
    // injection at the feature level instead.
    const ok = new Response(JSON.stringify({ items: [], next_cursor: null }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
    vi.stubGlobal("fetch", vi.fn(async () => ok.clone()));
  });

  it("merender RouterProvider dengan TopBar landmark", async () => {
    const { unmount } = render(<App />);
    expect(await screen.findByText("SEKIRA")).toBeInTheDocument();
    // mission list page is the default route; its loading indicator shows
    await waitFor(() => expect(screen.getByRole("status")).toBeInTheDocument());
    unmount();
  });
});
