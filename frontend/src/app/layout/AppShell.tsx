/**
 * AppShell — TopBar + two sidebars (WORKSPACE left, OPERATIONS right) +
 * main content region (frontend.md §1).
 */
import { Outlet } from "react-router-dom";

import { LeftSidebar, RightSidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

export function AppShell() {
  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        minHeight: "100vh",
      }}
    >
      <TopBar />
      <div
        style={{
          display: "flex",
          flex: 1,
          gap: "1rem",
          padding: "0 1rem",
        }}
      >
        <LeftSidebar />
        <main
          style={{
            flex: 1,
            padding: "1rem 0",
          }}
        >
          <Outlet />
        </main>
        <RightSidebar />
      </div>
    </div>
  );
}
