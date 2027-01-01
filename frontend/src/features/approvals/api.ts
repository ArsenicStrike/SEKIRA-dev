/**
 * Typed REST wrappers for scope, approvals, and step-up re-auth (api.md §2).
 * Components never call fetch directly; all calls go through the shared client.
 */
import type { ApiClient } from "@/shared/api/client";
import type {
  ApprovalDecisionRequest,
  ApprovalDecisionResponse,
  ApprovalListResponse,
  ReauthRequest,
  ReauthResponse,
  ScopeDecisionResponse,
  ScopeProposalListResponse,
  ScopeResponse,
} from "@/shared/contracts/generated";

export function getScope(client: ApiClient, missionId: string) {
  return client.get<ScopeResponse>(`/api/v1/missions/${missionId}/scope`);
}

export function listScopeProposals(client: ApiClient, missionId: string) {
  return client.get<ScopeProposalListResponse>(
    `/api/v1/missions/${missionId}/scope/proposals`,
  );
}

export function approveScopeProposal(
  client: ApiClient,
  missionId: string,
  proposalId: string,
  body: { reason?: string; re_auth_token?: string },
) {
  return client.post<ScopeDecisionResponse>(
    `/api/v1/missions/${missionId}/scope/proposals/${proposalId}/approve`,
    body,
  );
}

export function rejectScopeProposal(
  client: ApiClient,
  missionId: string,
  proposalId: string,
  body: { reason?: string; re_auth_token?: string },
) {
  return client.post<ScopeDecisionResponse>(
    `/api/v1/missions/${missionId}/scope/proposals/${proposalId}/reject`,
    body,
  );
}

export function listApprovals(client: ApiClient, missionId: string) {
  return client.get<ApprovalListResponse>(`/api/v1/missions/${missionId}/approvals`);
}

export function decideApproval(
  client: ApiClient,
  approvalId: string,
  body: ApprovalDecisionRequest,
) {
  return client.post<ApprovalDecisionResponse>(
    `/api/v1/approvals/${approvalId}/decision`,
    body,
  );
}

export function requestReauth(client: ApiClient, password: string) {
  const body: ReauthRequest = { password };
  return client.post<ReauthResponse>("/auth/reauth", body);
}
