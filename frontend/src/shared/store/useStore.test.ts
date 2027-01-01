import { describe, expect, it } from "vitest";

import { createEventStore, resetForTests } from "./useStore";
import type { EventFields, MissionStateResponse, MissionSummary } from "@/shared/contracts/generated";

function resetStore() {
  resetForTests();
}

function summary(missionId: string, status: import("@/shared/contracts/generated").MissionStatus = "DRAFT"): MissionSummary {
  return {
    mission_id: missionId,
    name: "Mission " + missionId,
    objective_title: "capture flag",
    status,
    state_version: 1,
    scope_version: 1,
    profile: "stealth",
    attack_version: "v20",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    last_event_seq: 0,
  };
}

function ev(seq: number, missionId: string, type: EventFields["type"] = "mission.status_changed", payload: Record<string, unknown> = {}): EventFields {
  return {
    event_id: `evt_${missionId}_${seq}`,
    mission_id: missionId,
    seq,
    type,
    version: 1,
    occurred_at: "2026-01-01T00:00:00Z",
    actor: { kind: "leader", id: "ldr_1" },
    causation_id: null,
    correlation_id: "corr_1",
    state_version: seq,
    payload,
    prev_event_hash: null,
    event_hash: `sha256:${seq}`,
  };
}

function stateResponse(missionId: string, lastSeq: number): MissionStateResponse {
  return {
    mission_id: missionId,
    status: "RUNNING",
    state_version: lastSeq,
    scope_version: 1,
    last_seq: lastSeq,
    mission: {
      type: "Mission",
      schema_version: 1,
      mission_id: missionId,
      name: "M " + missionId,
      description: null,
      labels: {},
      status: "RUNNING",
      state_version: lastSeq,
      scope_version: 1,
      objective: {
        objective_id: "ob_1",
        title: "capture",
        description: null,
        exit_condition: { kind: "fact", predicate: "flag == true", args: [] },
        status: "ACTIVE",
        evidence_refs: [],
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      },
      scope: [],
      roe: {
        authorization_statement: "authorized",
        environment: "cyber_range",
        approval_classes: [],
        destructive_allowed: false,
        data_policy: { redaction: "standard", retention_days: 30 },
      },
      budget: {
        max_turns: 10,
        max_time_seconds: 3600,
        max_tokens: 1000,
        max_actions: 10,
        max_sandboxes: 1,
        max_parallel: 1,
      },
      profile: "stealth",
      seed: 1,
      attack_version: "v20",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      last_event_seq: lastSeq,
    },
  };
}

describe("createEventStore", () => {
  it("applyEvent stores event + updates lastSeq + connectionStatus stays", () => {
    resetStore();
    const store = createEventStore();
    store.getState().setConnectionStatus("live");
    store.getState().applyEvent(ev(1, "mis_1"));
    const s = store.getState();
    expect(s.events["evt_mis_1_1"]).toBeDefined();
    expect(s.lastSeq).toBe(1);
    expect(s.connectionStatus).toBe("live");
  });

  it("duplicate event_id is ignored (state untouched)", () => {
    resetStore();
    const store = createEventStore();
    store.getState().applyEvent(ev(1, "mis_1"));
    const before = store.getState();
    // re-apply same event_id — must not mutate
    store.getState().applyEvent(ev(1, "mis_1"));
    expect(store.getState()).toEqual(before);
  });

  it("a late out-of-order duplicate cannot regress lastSeq", () => {
    resetStore();
    const store = createEventStore();
    store.getState().applyEvent(ev(2, "mis_1"));
    store.getState().applyEvent(ev(1, "mis_1")); // lower seq, new event_id
    expect(store.getState().lastSeq).toBe(2); // not 1
  });

  it("needsSnapshot() true when next event seq jumps past lastSeq+1", () => {
    resetStore();
    const store = createEventStore();
    store.getState().applyEvent(ev(1, "mis_1"));
    expect(store.getState().needsSnapshot(ev(5, "mis_1"))).toBe(true);
    expect(store.getState().needsSnapshot(ev(2, "mis_1"))).toBe(false);
  });

  it("applySnapshot clears stale events, sets lastSeq, upserts mission summary", () => {
    resetStore();
    const store = createEventStore();
    store.getState().applyEvent(ev(1, "mis_1"));
    store.getState().applyEvent(ev(2, "mis_1"));
    store.getState().applySnapshot(stateResponse("mis_1", 20));
    const s = store.getState();
    expect(s.lastSeq).toBe(20);
    expect(s.events["evt_mis_1_1"]).toBeUndefined();
    expect(s.missions["mis_1"]?.status).toBe("RUNNING");
  });

  it("upsertMission stores summary by id", () => {
    resetStore();
    const store = createEventStore();
    store.getState().upsertMission(summary("mis_1"));
    store.getState().upsertMission(summary("mis_2"));
    const s = store.getState();
    expect(s.missions["mis_1"]?.status).toBe("DRAFT");
    expect(s.missions["mis_2"]?.name).toBe("Mission mis_2");
  });

  it("connectionStatus transitions offline/connecting/live", () => {
    resetStore();
    const store = createEventStore();
    store.getState().setConnectionStatus("offline");
    expect(store.getState().connectionStatus).toBe("offline");
    store.getState().setConnectionStatus("connecting");
    expect(store.getState().connectionStatus).toBe("connecting");
    store.getState().setConnectionStatus("live");
    expect(store.getState().connectionStatus).toBe("live");
  });
});
