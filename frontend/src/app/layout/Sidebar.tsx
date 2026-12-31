/**
 * Sidebars — WORKSPACE (left) + OPERATIONS (right) nav (frontend.md §1).
 *
 * ponytail: static nav lists; the active-route highlight and toggle
 * behaviour are added when the full layout lands. For #30's slice the
 * sidebars just render the canonical item names so screen-reader /
 * keyboard users have stable landmarks.
 */

const WORKSPACE_ITEMS = [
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
] as const;

const OPERATIONS_ITEMS = [
  "Kill Switch",
  "Approvals",
  "Budget",
  "Loop Inspector",
  "Scope",
  "Model & Tools",
  "Connection",
  "System Health",
] as const;

export function LeftSidebar() {
  return (
    <nav
      aria-label="Workspace"
      style={{ display: "flex", flexDirection: "column", gap: "0.25rem", width: "11rem" }}
    >
      {WORKSPACE_ITEMS.map((item) => (
        <button
          key={item}
          type="button"
          style={{
            textAlign: "left",
            color: "var(--sekira-light-3)",
            background: "none",
            border: "none",
            padding: "0.4rem 0.6rem",
            cursor: "pointer",
          }}
        >
          {item}
        </button>
      ))}
    </nav>
  );
}

export function RightSidebar() {
  return (
    <nav
      aria-label="Operations"
      style={{ display: "flex", flexDirection: "column", gap: "0.25rem", width: "11rem" }}
    >
      {OPERATIONS_ITEMS.map((item) => (
        <button
          key={item}
          type="button"
          style={{
            textAlign: "left",
            color: "var(--sekira-light-3)",
            background: "none",
            border: "none",
            padding: "0.4rem 0.6rem",
            cursor: "pointer",
          }}
        >
          {item}
        </button>
      ))}
    </nav>
  );
}
