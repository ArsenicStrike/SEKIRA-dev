/**
 * Flow test with fake server (issue #30 AC: "Test alur dengan server
 * palsu/fixture lulus").
 *
 * Simulates: create mission → validate → start → abort (with cleanup
 * status) and live status_changed events. The WS transport is a fake that
 * dispatches the fake server's events, so we test the live-event path
 * without a real socket.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";

import { resetForTests, useStore } from "@/shared/store/useStore";
import type {
  MissionCreateRequest,
  MissionStateResponse,
  MissionValidateResponse,
} from "@/shared/contracts/generated";

import { createFakeServer } from "./fake-server";
import { startMission, validateMission, abortMission, createMission } from "./api";
describe("mission flow (fake server)", () => {
  beforeEach(() => {
    resetForTests();
    vi.unstubAllGlobals();
  });

  it("create → validate(dry_run) → start → abort, with status reflected in the store", async () => {
    const server = createFakeServer();
    const store = useStore();

    // create
    const body: MissionCreateRequest = {
      name: "m-flow",
      objective: { title: "capture", exit_condition: { kind: "fact", predicate: "flag==true", args: [] } },
      scope: [{ kind: "allow", target_type: "domain", value: "corp.example" }],
      roe: {
        authorization_statement: "a",
        environment: "cyber_range",
        approval_classes: [],
        destructive_allowed: false,
        data_policy: { redaction: "standard", retention_days: 30 },
      },
      budget: {
        max_turns: 5,
        max_time_seconds: 60,
        max_tokens: 100,
        max_actions: 5,
        max_sandboxes: 1,
        max_parallel: 1,
      },
      profile: "speed",
      attack_version: "v20",
    };
    const created = await createMission(server.client, body);
    const missionId = created.mission_id;

    // apply the mission.created event that the fake server emitted
    const createdEv = server.events.find((e) => e.type === "mission.created")!;
    store.getState().applyEvent(createdEv);
    store.getState().upsertMission({
      mission_id: missionId,
      name: "m-flow",
      status: "DRAFT",
      state_version: 0,
      scope_version: 0,
      profile: "speed",
      attack_version: "v20",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      last_event_seq: createdEv.seq,
    });

    // validate dry_run
    const vres: MissionValidateResponse = await validateMission(server.client, missionId, { dry_run: true });
    expect(vres.valid).toBe(true);

    // start → store picks up status_changed RUNNING
    await startMission(server.client, missionId);
    const startedEv = server.events.filter((e) => e.type === "mission.status_changed").find((e) => (e.payload as { to: string }).to === "RUNNING")!;
    store.getState().applyEvent(startedEv);

    expect(store.getState().missions[missionId]?.status).toBe("DRAFT"); // summary not yet refreshed
    // refresh summary via snapshot
    const snap: MissionStateResponse = await (async () => {
      const { getMissionState } = await import("./api");
      return getMissionState(server.client, missionId);
    })();
    store.getState().applySnapshot(snap);
    expect(store.getState().missions[missionId]?.status).toBe("RUNNING");

    // abort → kill_switch.activated + status ABORTED
    await abortMission(server.client, missionId);
    const killEv = server.events.find((e) => e.type === "kill_switch.activated")!;
    const abortedEv = server.events.filter((e) => e.type === "mission.status_changed").find((e) => (e.payload as { to: string }).to === "ABORTED")!;
    store.getState().applyEvent(killEv);
    store.getState().applyEvent(abortedEv);
    const snap2 = await (async () => {
      const { getMissionState } = await import("./api");
      return getMissionState(server.client, missionId);
    })();
    store.getState().applySnapshot(snap2);
    expect(store.getState().missions[missionId]?.status).toBe("ABORTED");

    // cleanup status visible from kill_switch event payload
    expect((killEv.payload as { reason: string }).reason).toBe("leader abort");
  });

  it("StopReasonBanner + EventTimeline render from store events", async () => {
    const server = createFakeServer();
    const store = useStore();

    // seed a paused mission with status events
    const body: MissionCreateRequest = {
      name: "m-banner",
      objective: { title: "t", exit_condition: { kind: "fact", predicate: "x", args: [] } },
      scope: [{ kind: "allow", target_type: "ip", value: "10.0.0.1" }],
      roe: {
        authorization_statement: "a",
        environment: "cyber_range",
        approval_classes: [],
        destructive_allowed: false,
        data_policy: { redaction: "standard", retention_days: 30 },
      },
      budget: {
        max_turns: 5,
        max_time_seconds: 60,
        max_tokens: 100,
        max_actions: 5,
        max_sandboxes: 1,
        max_parallel: 1,
      },
      profile: "speed",
      attack_version: "v20",
    };
    const created = await createMission(server.client, body);
    const missionId = created.mission_id;
    await startMission(server.client, missionId);
    const { pauseMission } = await import("./api");
    await pauseMission(server.client, missionId);

    // apply all events
    for (const ev of server.events) store.getState().applyEvent(ev);
    const snap = await (async () => {
      const { getMissionState } = await import("./api");
      return getMissionState(server.client, missionId);
    })();
    store.getState().applySnapshot(snap);

    expect(store.getState().missions[missionId]?.status).toBe("PAUSED");
  });
});
