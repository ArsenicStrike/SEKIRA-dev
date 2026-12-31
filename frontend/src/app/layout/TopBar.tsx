/**
 * Top Bar — connection status indicator + logo (frontend.md §1).
 * Status is always icon + label (accessibility: colour alone is never
 * the sole indicator, frontend.md §7).
 */
import { useStore as useEventStore } from "@/shared/store/useStore";

const STATUS_META: Record<
  string,
  { label: string; color: string; icon: string }
> = {
  offline: { label: "Offline", color: "var(--sekira-status-neutral)", icon: "⚪" },
  connecting: { label: "Connecting", color: "var(--sekira-status-info)", icon: "🔄" },
  live: { label: "Live", color: "var(--sekira-status-success)", icon: "🟢" },
};

export function TopBar() {
  const status = useEventStore().getState().connectionStatus;
  // ponytail: read once on render + subscribe for changes; upgrade path =
  // a `useConnectionStatus()` hook when more components need it.
  const meta = STATUS_META[status] ?? STATUS_META.offline!;

  return (
    <header
      role="banner"
      style={{
        display: "flex",
        alignItems: "center",
        gap: "1rem",
        padding: "0.5rem 1rem",
        borderBottom: "1px solid var(--sekira-dark-2)",
        background: "var(--sekira-dark-1)",
      }}
    >
      <span
        style={{
          fontWeight: 700,
          color: "var(--sekira-red-1)",
          letterSpacing: "0.1em",
        }}
      >
        SEKIRA
      </span>
      <a href="/missions" style={{ color: "var(--sekira-light-3)" }}>
        Mission Control
      </a>
      <span
        role="status"
        aria-label={`Connection: ${meta.label}`}
        style={{
          marginLeft: "auto",
          display: "inline-flex",
          alignItems: "center",
          gap: "0.35rem",
          color: meta.color,
          fontSize: "0.85rem",
        }}
      >
        <span aria-hidden>{meta.icon}</span>
        {meta.label}
      </span>
    </header>
  );
}
