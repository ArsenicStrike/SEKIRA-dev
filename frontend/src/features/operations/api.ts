/**
 * Typed REST wrappers for mission operations: budget, guidance, kill switch.
 */
import type { ApiClient } from "@/shared/api/client";
import type {
  BudgetLedger,
  Guidance,
  GuidanceCreateRequest,
  GuidanceListResponse,
} from "@/shared/contracts/generated";

export function getBudget(client: ApiClient, missionId: string) {
  return client.get<BudgetLedger>(`/api/v1/missions/${missionId}/budget`);
}

export function listGuidance(client: ApiClient, missionId: string) {
  return client.get<GuidanceListResponse>(`/api/v1/missions/${missionId}/guidance`);
}

export function recordGuidance(
  client: ApiClient,
  missionId: string,
  body: GuidanceCreateRequest,
) {
  return client.post<Guidance>(`/api/v1/missions/${missionId}/guidance`, body);
}

export interface KillSwitchAllResult {
  aborted_mission_ids?: string[];
  count?: number;
  scope?: "all" | "mission";
  affected?: Array<{ mission_id: string; from: string; to: string; reason?: string | null }>;
  event_ids?: string[];
}

export function killSwitchAll(client: ApiClient, reason: string, reAuthToken?: string) {
  return client.post<KillSwitchAllResult>("/api/v1/kill-switch", {
    scope: "all",
    reason,
    ...(reAuthToken ? { re_auth_token: reAuthToken } : {}),
  });
}
