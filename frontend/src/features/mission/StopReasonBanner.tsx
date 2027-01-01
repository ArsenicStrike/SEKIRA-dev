/**
 * Stop-reason banner (issue #30: "Tampilan alasan berhenti / STUCK /
 * WAITING_APPROVAL / PAUSED").
 * Guidance hint shown for STUCK/PAUSED — opens `POST /missions/{id}/guidance`
 * (api.md §2); wire-up lands with the guidance screen, hint is informational
 * for now.
 */
import type { MissionStatus } from "@/shared/contracts/generated";

const BANNERED: Record<string, string> = {
  STUCK: "Mission stopped: verifier/loop cannot proceed. Provide guidance or adjust scope/budget.",
  WAITING_APPROVAL: "Mission waiting on Leader approval of a pending action/scope proposal.",
  PAUSED: "Mission paused at a turn boundary. Resume from checkpoint or provide guidance.",
};

interface Props {
  status: MissionStatus;
  /** Last known reason from a `mission.status_changed` event. */
  reason: string | null;
}

export function StopReasonBanner({ status, reason }: Props) {
  const banner = BANNERED[status];
  if (!banner) return null;
  return (
    <div
      role="alert"
      data-testid="stop-reason"
      style={{
        border: "1px solid var(--sekira-status-warning)",
        background: "var(--sekira-warning-6)",
        color: "var(--sekira-light-1)",
        padding: "0.75rem 1rem",
        display: "flex",
        flexDirection: "column",
        gap: "0.25rem",
      }}
    >
      <strong style={{ color: "var(--sekira-status-warning)" }}>{status}</strong>
      <span>{banner}</span>
      {reason ? <span style={{ color: "var(--sekira-light-3)" }}>Reason: {reason}</span> : null}
      {(status === "STUCK" || status === "PAUSED") && (
        <span style={{ color: "var(--sekira-light-3)", fontSize: "0.85rem" }}>
          {status} — Guidance dapat diberikan, atau resume dari checkpoint.
        </span>
      )}
    </div>
  );
}
