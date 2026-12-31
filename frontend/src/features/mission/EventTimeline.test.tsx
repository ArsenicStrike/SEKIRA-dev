import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import type { EventFields } from "@/shared/contracts/generated";
import { EventTimeline } from "./EventTimeline";

function ev(seq: number, type: EventFields["type"], payload: Record<string, unknown>, id = `evt_${seq}`): EventFields {
  return {
    event_id: id,
    mission_id: "mis_1",
    seq,
    type,
    version: 1,
    occurred_at: "2026-01-01T00:00:00Z",
    actor: { kind: "leader", id: "ldr_1" },
    causation_id: null,
    correlation_id: "c1",
    state_version: seq,
    payload,
    prev_event_hash: null,
    event_hash: `h${seq}`,
  };
}

describe("EventTimeline", () => {
  it("renders mission.created, status_changed, kill_switch.activated in seq order", () => {
    const events: Record<string, EventFields> = {
      evt_1: ev(1, "mission.created", { mission_id: "mis_1", name: "M1" }),
      evt_2: ev(2, "mission.status_changed", { from: "DRAFT", to: "SCOPED", reason: null }),
      evt_3: ev(3, "kill_switch.activated", { scope: "mission", reason: "leader abort" }),
    };
    render(<EventTimeline events={events} order={["evt_1", "evt_2", "evt_3"]} />);
    // status transition text is visible
    expect(screen.getByText(/DRAFT → SCOPED/i)).toBeInTheDocument();
    // kill switch reason visible
    expect(screen.getByText(/leader abort/i)).toBeInTheDocument();
  });

  it("shows empty state when no events", () => {
    render(<EventTimeline events={{}} order={[]} />);
    expect(screen.getByText(/no events yet/i)).toBeInTheDocument();
  });
});
