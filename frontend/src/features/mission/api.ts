/**
 * Typed REST wrappers for mission lifecycle (api.md §2).
 *
 * These are the ONLY place the mission feature talks to the backend —
 * components never call `fetch` directly (AGENTS.md §2, frontend.md §3).
 * All responses are the shared contract types from generated.ts.
 */
import type { ApiClient } from "@/shared/api/client";
import type {
  Mission,
  MissionCreateRequest,
  MissionListResponse,
  MissionStateResponse,
  MissionValidateRequest,
  MissionValidateResponse,
  MissionLifecycleResponse,
  MissionSummary,
} from "@/shared/contracts/generated";

export function listMissions(client: ApiClient) {
  return client.get<MissionListResponse>("/api/v1/missions");
}

export function createMission(client: ApiClient, body: MissionCreateRequest) {
  return client.post<Mission>("/api/v1/missions", body);
}

export function getMission(client: ApiClient, missionId: string) {
  return client.get<Mission>(`/api/v1/missions/${missionId}`);
}

export function validateMission(
  client: ApiClient,
  missionId: string,
  body: MissionValidateRequest = {},
) {
  return client.post<MissionValidateResponse>(`/api/v1/missions/${missionId}/validate`, body);
}

export function startMission(client: ApiClient, missionId: string) {
  return client.post<MissionLifecycleResponse>(`/api/v1/missions/${missionId}/start`, {});
}

export function pauseMission(client: ApiClient, missionId: string) {
  return client.post<MissionLifecycleResponse>(`/api/v1/missions/${missionId}/pause`, {});
}

export function resumeMission(client: ApiClient, missionId: string) {
  return client.post<MissionLifecycleResponse>(`/api/v1/missions/${missionId}/resume`, {});
}

export function abortMission(
  client: ApiClient,
  missionId: string,
  reason = "leader abort",
  reAuthToken?: string,
) {
  const body: { reason: string; re_auth_token?: string } = { reason };
  if (reAuthToken) body.re_auth_token = reAuthToken;
  return client.post<MissionLifecycleResponse>(`/api/v1/missions/${missionId}/abort`, body);
}

export function getMissionState(client: ApiClient, missionId: string) {
  return client.get<MissionStateResponse>(`/api/v1/missions/${missionId}/state`);
}

// ponytail: summary upsert helper for the list page; upgrade path = full
// Mission entity normalisation when the detail screen lands.
export type { MissionSummary };
