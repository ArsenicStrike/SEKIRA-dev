/**
 * In-memory fake backend for component/flow tests (issue #30 AC: "Test
 * alur dengan server palsu/fixture lulus").
 *
 * Simulates the mission lifecycle endpoints + a WS event stream just
 * faithfully enough for the UI flow: create → validate → start →
 * status_changed events → abort → kill_switch.activated.
 *
 * Not a general test harness — scoped to the mission slice.
 */
import { createApiClient, type ApiClient } from "@/shared/api/client";
import type {
  EventFields,
  Mission,
  MissionListResponse,
  MissionStateResponse,
  MissionValidateResponse,
} from "@/shared/contracts/generated";

export interface FakeServer {
  client: ApiClient;
  /** Push a synthetic event to any registered WS listeners. */
  pushEvent(ev: EventFields): void;
  /** Registered WS event handlers (one per connected "socket"). */
  wsListeners: Array<(ev: EventFields) => void>;
  /** All events pushed so far, in seq order. */
  events: EventFields[];
  missions: Record<string, Mission>;
}

export function createFakeServer(): FakeServer {
  const state: {
    seq: number;
    missions: Record<string, Mission>;
    wsListeners: Array<(ev: EventFields) => void>;
    events: EventFields[];
  } = { seq: 0, missions: {}, wsListeners: [], events: [] };

  function makeMission(name: string): Mission {
    const id = `mis_${Object.keys(state.missions).length + 1}`;
    const m: Mission = {
      type: "Mission",
      schema_version: 1,
      mission_id: id,
      name,
      description: null,
      labels: {},
      status: "DRAFT",
      state_version: 0,
      scope_version: 0,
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
      profile: "speed",
      seed: 1,
      attack_version: "v20",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      last_event_seq: 0,
    };
    state.missions[id] = m;
    return m;
  }

  function emit(type: EventFields["type"], missionId: string, payload: Record<string, unknown>) {
    state.seq += 1;
    const ev: EventFields = {
      event_id: `evt_${state.seq}`,
      mission_id: missionId,
      seq: state.seq,
      type,
      version: 1,
      occurred_at: "2026-01-01T00:00:00Z",
      actor: { kind: "leader", id: "ldr_1" },
      causation_id: null,
      correlation_id: "c1",
      state_version: state.seq,
      payload,
      prev_event_hash: null,
      event_hash: `h${state.seq}`,
    };
    state.events.push(ev);
    state.wsListeners.forEach((l) => l(ev));
    return ev;
  }

  const fetchImpl = (async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? (JSON.parse(init.body as string) as Record<string, unknown>) : {};

    if (method === "POST" && path === "/api/v1/missions") {
      const m = makeMission((body.name as string) ?? "unnamed");
      emit("mission.created", m.mission_id, { mission_id: m.mission_id, name: m.name });
      return jsonResponse(201, m);
    }

    if (method === "GET" && path === "/api/v1/missions") {
      const list: MissionListResponse = {
        items: Object.values(state.missions).map((m) => ({
          mission_id: m.mission_id,
          name: m.name,
          status: m.status,
          state_version: m.state_version,
          scope_version: m.scope_version,
          profile: m.profile,
          attack_version: m.attack_version,
          created_at: m.created_at,
          updated_at: m.updated_at,
          last_event_seq: m.last_event_seq,
        })),
        next_cursor: null,
      };
      return jsonResponse(200, list);
    }

    if (method === "POST" && path === "/auth/reauth") {
      return jsonResponse(200, {
        re_auth_token: "rea_test_token",
        expires_at: "2026-01-01T00:05:00Z",
      });
    }

    const mMatch = path.match(/^\/api\/v1\/missions\/([^/]+)\/(.+)$/);
    if (mMatch) {
      const missionId = mMatch[1];
      const action = mMatch[2];
      if (missionId === undefined || action === undefined) return jsonResponse(404, {});
      const m = state.missions[missionId];
      if (!m) return jsonResponse(404, { error: { code: "NOT_FOUND", message: "mission not found", request_id: "req_404", retryable: false } });

      // Mirror backend state machine (mission/application): validate requires
      // DRAFT, commits to SCOPED unless dry_run; start requires SCOPED → RUNNING.
      if (method === "POST" && action === "validate") {
        if (m.status !== "DRAFT") {
          return jsonResponse(409, {
            error: { code: "STATE_CONFLICT", message: `validate requires DRAFT, got ${m.status}`, request_id: "req_409", retryable: false },
          });
        }
        const dryRun = Boolean((body as { dry_run?: unknown }).dry_run);
        const res: MissionValidateResponse = {
          mission_id: missionId,
          valid: true,
          dry_run: dryRun,
          errors: [],
          mission: m,
          state_version: m.state_version,
        };
        if (!dryRun) {
          m.status = "SCOPED";
          m.state_version += 1;
          emit("mission.status_changed", missionId, { from: "DRAFT", to: "SCOPED", reason: "scope commit" });
        }
        return jsonResponse(200, res);
      }
      if (method === "POST" && action === "start") {
        if (m.status !== "SCOPED") {
          return jsonResponse(409, {
            error: { code: "STATE_CONFLICT", message: `start requires SCOPED, got ${m.status}`, request_id: "req_409", retryable: false },
          });
        }
        m.status = "RUNNING";
        m.state_version += 1;
        emit("mission.status_changed", missionId, { from: "SCOPED", to: "RUNNING", reason: "leader start" });
        return jsonResponse(200, { mission: m, state_version: m.state_version, event_ids: [state.events.at(-1)?.event_id ?? ""] });
      }
      if (method === "POST" && action === "pause") {
        m.status = "PAUSED";
        m.state_version += 1;
        emit("mission.status_changed", missionId, { from: "RUNNING", to: "PAUSED", reason: "turn boundary" });
        return jsonResponse(200, { mission: m, state_version: m.state_version, event_ids: [state.events.at(-1)?.event_id ?? ""] });
      }
      if (method === "POST" && action === "abort") {
        m.status = "ABORTING";
        m.state_version += 1;
        emit("kill_switch.activated", missionId, { scope: "mission", reason: "leader abort", mission_ids: [missionId] });
        m.status = "ABORTED";
        m.state_version += 1;
        emit("mission.status_changed", missionId, { from: "ABORTING", to: "ABORTED", reason: "cleanup done" });
        return jsonResponse(200, { mission: m, state_version: m.state_version, event_ids: [state.events.at(-1)?.event_id ?? ""] });
      }
      if (method === "GET" && action === "state") {
        const snap: MissionStateResponse = {
          mission_id: missionId,
          status: m.status,
          state_version: m.state_version,
          scope_version: m.scope_version,
          last_seq: state.seq,
          mission: m,
        };
        return jsonResponse(200, snap);
      }
    }

    return jsonResponse(404, { error: { code: "NOT_FOUND", message: `${method} ${path} unhandled`, request_id: "req_404", retryable: false } });
  }) as unknown as typeof fetch;

  function jsonResponse(status: number, body: unknown): Response {
    return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  }

  return {
    client: createApiClient({ fetchImpl }),
    pushEvent: (ev) => state.wsListeners.forEach((l) => l(ev)),
    wsListeners: state.wsListeners,
    get events() {
      return state.events;
    },
    get missions() {
      return state.missions;
    },
  };
}
