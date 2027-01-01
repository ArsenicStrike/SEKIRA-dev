/**
 * Flow test with fake server (issue #30 AC: "Test alur dengan server
 * palsu/fixture lulus").
 *
 * The fake server mirrors the backend state machine: validate(DRAFT, commit)
 * → SCOPED, start(SCOPED) → RUNNING, abort → ABORTING/ABORTED +
 * kill_switch.activated. Tests exercise the UI-level api functions and the
 * store status transitions that MissionControlPage drives.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import { resetForTests, useStore } from "@/shared/store/useStore";
import type {
  MissionCreateRequest,
  MissionStateResponse,
} from "@/shared/contracts/generated";

import { createFakeServer } from "./fake-server";
import {
  abortMission,
  createMission,
  getMissionState,
  pauseMission,
  startMission,
  validateMission,
} from "./api";
import { ApiError } from "@/shared/api/client";

function makeCreateBody(name: string): MissionCreateRequest {
  return {
    name,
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
}

describe("mission flow (fake server)", () => {
  beforeEach(() => {
    resetForTests();
    vi.unstubAllGlobals();
  });

  it("DRAFT → validate(commit) → SCOPED → start → RUNNING → abort → ABORTED", async () => {
    const server = createFakeServer();
    const store = useStore();

    const created = await createMission(server.client, makeCreateBody("m-flow"));
    const missionId = created.mission_id;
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
      last_event_seq: 0,
    });

    // committing validate: DRAFT → SCOPED (the flow MissionControlPage runs)
    const vres = await validateMission(server.client, missionId, {});
    expect(vres.valid).toBe(true);
    expect(vres.dry_run).toBe(false);
    let snap: MissionStateResponse = await getMissionState(server.client, missionId);
    store.getState().applySnapshot(snap);
    expect(store.getState().missions[missionId]?.status).toBe("SCOPED");

    // start: SCOPED → RUNNING
    await startMission(server.client, missionId);
    snap = await getMissionState(server.client, missionId);
    store.getState().applySnapshot(snap);
    expect(store.getState().missions[missionId]?.status).toBe("RUNNING");

    // live event path: apply emitted events
    for (const ev of server.events) store.getState().applyEvent(ev);
    const killEv = server.events.find((e) => e.type === "kill_switch.activated");
    // not aborted yet — none
    expect(killEv).toBeUndefined();

    // abort → ABORTED + kill_switch event with cleanup reason
    await abortMission(server.client, missionId);
    snap = await getMissionState(server.client, missionId);
    store.getState().applySnapshot(snap);
    expect(store.getState().missions[missionId]?.status).toBe("ABORTED");
    const killEvent = server.events.find((e) => e.type === "kill_switch.activated")!;
    expect((killEvent.payload as { reason: string }).reason).toBe("leader abort");
  });

  it("start from DRAFT is rejected (state machine) — UI must commit first", async () => {
    const server = createFakeServer();
    const created = await createMission(server.client, makeCreateBody("m-raw"));

    // start without committing scope → 409 STATE_CONFLICT
    let caught: unknown;
    try {
      await startMission(server.client, created.mission_id);
    } catch (e) {
      caught = e;
    }
    expect(caught).toBeInstanceOf(ApiError);
    expect((caught as ApiError).code).toBe("STATE_CONFLICT");
    expect((caught as ApiError).status).toBe(409);
  });

  it("pause flow: RUNNING → PAUSED, reason surfaced via status_changed event", async () => {
    const server = createFakeServer();
    const store = useStore();
    const created = await createMission(server.client, makeCreateBody("m-pause"));
    const missionId = created.mission_id;
    await validateMission(server.client, missionId, {});
    await startMission(server.client, missionId);
    await pauseMission(server.client, missionId);

    const snap: MissionStateResponse = await getMissionState(server.client, missionId);
    store.getState().applySnapshot(snap);
    expect(store.getState().missions[missionId]?.status).toBe("PAUSED");

    const pauseEv = server.events
      .filter((e) => e.type === "mission.status_changed")
      .find((e) => (e.payload as { to: string }).to === "PAUSED")!;
    expect((pauseEv.payload as { reason: string }).reason).toBe("turn boundary");
  });
});
