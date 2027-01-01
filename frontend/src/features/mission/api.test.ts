import { describe, expect, it } from "vitest";

import { createApiClient } from "@/shared/api/client";
import type {
  MissionCreateRequest,
  MissionLifecycleResponse,
  MissionListResponse,
  MissionStateResponse,
  MissionValidateResponse,
} from "@/shared/contracts/generated";

import {
  abortMission,
  createMission,
  getMissionState,
  listMissions,
  pauseMission,
  startMission,
  validateMission,
} from "./api";

/** Minimal fake REST layer: returns canned responses, records calls. */
function fakeClient(responses: Record<string, unknown>) {
  const calls: Array<{ method: string; path: string; body?: unknown }> = [];
  const fetchImpl = (async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({
      method,
      path,
      body: init?.body ? JSON.parse(init.body as string) : undefined,
    });
    const key = `${method} ${path}`;
    const res = responses[key] ?? responses[path];
    return new Response(JSON.stringify(res ?? {}), { status: res ? 200 : 404 });
  }) as unknown as (url: string, init?: RequestInit) => Promise<Response>;
  const client = createApiClient({ fetchImpl });
  return { client, calls };
}

const VALID_CREATE: MissionCreateRequest = {
  name: "captain flag",
  objective: {
    title: "capture",
    exit_condition: { kind: "fact", predicate: "flag == true", args: [] },
  },
  scope: [{ kind: "allow", target_type: "domain", value: "example.corp" }],
  roe: {
    authorization_statement: "authorized",
    environment: "cyber_range",
    approval_classes: [],
    destructive_allowed: false,
    data_policy: { redaction: "standard", retention_days: 30 },
  },
  budget: {
    max_turns: 5,
    max_time_seconds: 60,
    max_tokens: 100,
    max_actions: 10,
    max_sandboxes: 1,
    max_parallel: 1,
  },
  profile: "speed",
  attack_version: "v20",
};

const STATE: MissionStateResponse = {
  mission_id: "mis_1",
  status: "RUNNING",
  state_version: 7,
  scope_version: 1,
  last_seq: 7,
  mission: {
    type: "Mission",
    schema_version: 1,
    mission_id: "mis_1",
    name: "M1",
    description: null,
    labels: {},
    status: "RUNNING",
    state_version: 7,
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
    roe: VALID_CREATE.roe,
    budget: VALID_CREATE.budget,
    profile: "speed",
    seed: 1,
    attack_version: "v20",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    last_event_seq: 7,
  },
};

const LIFECYCLE: MissionLifecycleResponse = {
  mission: STATE.mission,
  state_version: 8,
  event_ids: ["evt_9"],
};

describe("mission api", () => {
  it("listMissions GETs /api/v1/missions and returns items", async () => {
    const list: MissionListResponse = {
      items: [
        {
          mission_id: "mis_1",
          name: "M1",
          status: "DRAFT",
          state_version: 1,
          scope_version: 1,
          profile: "speed",
          attack_version: "v20",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
          last_event_seq: 0,
        },
      ],
      next_cursor: null,
    };
    const { client, calls } = fakeClient({ "GET /api/v1/missions": list });
    const out = await listMissions(client);
    expect(out.items).toHaveLength(1);
    expect(calls).toEqual([{ method: "GET", path: "/api/v1/missions" }]);
  });

  it("createMission POSTs a MissionCreateRequest to /api/v1/missions", async () => {
    const { client, calls } = fakeClient({ "POST /api/v1/missions": STATE.mission });
    const mission = await createMission(client, VALID_CREATE);
    expect(mission.mission_id).toBe("mis_1");
    expect(calls[0]?.method).toBe("POST");
    expect((calls[0]?.body as MissionCreateRequest).name).toBe("captain flag");
  });

  it("validateMission POSTs dry_run flag to /missions/{id}/validate", async () => {
    const validate: MissionValidateResponse = {
      mission_id: "mis_1",
      valid: true,
      dry_run: true,
      errors: [],
      mission: STATE.mission,
      state_version: 2,
    };
    const { client, calls } = fakeClient({ "POST /api/v1/missions/mis_1/validate": validate });
    const out = await validateMission(client, "mis_1", { dry_run: true });
    expect(out.valid).toBe(true);
    expect(calls[0]?.body).toEqual({ dry_run: true });
  });

  it("startMission POSTs to /missions/{id}/start", async () => {
    const { client, calls } = fakeClient({ "POST /api/v1/missions/mis_1/start": LIFECYCLE });
    const out = await startMission(client, "mis_1");
    expect(out.event_ids).toEqual(["evt_9"]);
    expect(calls[0]?.path).toBe("/api/v1/missions/mis_1/start");
  });

  it("pauseMission POSTs to /missions/{id}/pause", async () => {
    const { client, calls } = fakeClient({ "POST /api/v1/missions/mis_1/pause": LIFECYCLE });
    await pauseMission(client, "mis_1");
    expect(calls[0]?.path).toBe("/api/v1/missions/mis_1/pause");
  });

  it("abortMission POSTs to /missions/{id}/abort", async () => {
    const { client, calls } = fakeClient({ "POST /api/v1/missions/mis_1/abort": LIFECYCLE });
    await abortMission(client, "mis_1");
    expect(calls[0]?.path).toBe("/api/v1/missions/mis_1/abort");
  });

  it("getMissionState GETs /missions/{id}/state", async () => {
    const { client, calls } = fakeClient({ "GET /api/v1/missions/mis_1/state": STATE });
    const out = await getMissionState(client, "mis_1");
    expect(out.last_seq).toBe(7);
    expect(calls[0]?.method).toBe("GET");
  });
});
