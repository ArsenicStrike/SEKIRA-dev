/**
 * Live event timeline (frontend.md §5.1 TURN + issue #30 AC "live tanpa
 * reload"). Reads events from the normalized store (no local state).
 * Target content is rendered as escaped text only (frontend.md §6).
 */
import type { EventFields } from "@/shared/contracts/generated";

import {
  KillSwitchActivatedPayload,
  MissionStatusChangedPayload,
} from "@/shared/contracts/generated";

interface Props {
  events: Record<string, EventFields>;
  /** event_ids in ascending seq order. */
  order: string[];
}

function describeEvent(ev: EventFields): string {
  const p = ev.payload;
  switch (ev.type) {
    case "mission.created":
      return "mission created";
    case "mission.status_changed": {
      const sc = p as unknown as MissionStatusChangedPayload;
      return `${sc.from} → ${sc.to}${sc.reason ? ` (${sc.reason})` : ""}`;
    }
    case "kill_switch.activated": {
      const ks = p as unknown as KillSwitchActivatedPayload;
      return `kill switch (${ks.scope}): ${ks.reason}`;
    }
    default:
      return ev.type;
  }
}

export function EventTimeline({ events, order }: Props) {
  if (order.length === 0) {
    return (
      <p style={{ color: "var(--sekira-light-4)" }} data-testid="timeline-empty">
        No events yet.
      </p>
    );
  }
  return (
    <ol
      aria-label="Mission events"
      style={{
        listStyle: "none",
        padding: 0,
        margin: 0,
        display: "flex",
        flexDirection: "column",
        gap: "0.35rem",
      }}
    >
      {order.map((id) => {
        const ev = events[id];
        if (!ev) return null;
        return (
          <li key={id} style={{ fontSize: "0.9rem", color: "var(--sekira-light-2)" }}>
            <time dateTime={ev.occurred_at} style={{ color: "var(--sekira-light-4)" }}>
              {ev.occurred_at}
            </time>{" "}
            · <strong>{ev.type}</strong> · {describeEvent(ev)}
          </li>
        );
      })}
    </ol>
  );
}
