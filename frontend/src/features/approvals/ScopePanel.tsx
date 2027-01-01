/**
 * Scope screen (frontend.md §5.9, issue #35): active scope + scope_version,
 * proposals with status, approve/reject after confirmation + step-up re-auth.
 */
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "@/shared/api/client";
import { ApiError } from "@/shared/api/client";
import { formatApiError, maskSensitive } from "@/shared/api/errors";
import type {
  Approval,
  ScopeProposal,
  ScopeResponse,
} from "@/shared/contracts/generated";

import {
  approveScopeProposal,
  getScope,
  listApprovals,
  listScopeProposals,
  rejectScopeProposal,
  requestReauth,
} from "./api";
import { DecisionDialog } from "./DecisionDialog";

interface Props {
  client: ApiClient;
  missionId: string;
  /** Bump to re-fetch after a related WS event or parent refresh. */
  refreshKey?: number;
  onUpdated?: () => void;
}

type Decision = "approve" | "reject";

function decisionLabel(decision: Decision): string {
  return decision === "approve" ? "Approve" : "Reject";
}

function proposalStatusReason(proposal: ScopeProposal, approvals: Approval[]): string | null {
  const approval = approvals.find((a) => a.approval_id === proposal.approval_id);
  if (approval?.reason) return approval.reason;
  if (proposal.reason) return proposal.reason;
  if (proposal.status === "EXPIRED") return "Kedaluwarsa (melewati expires_at)";
  if (proposal.status === "INVALIDATED") return "Diinvalidasi (state/scope berubah)";
  if (proposal.status === "REJECTED") return "Ditolak Leader";
  return null;
}

export function ScopePanel({ client, missionId, refreshKey = 0, onUpdated }: Props) {
  const [scope, setScope] = useState<ScopeResponse | null>(null);
  const [proposals, setProposals] = useState<ScopeProposal[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [loading, setLoading] = useState(true);
  const [panelError, setPanelError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<{ proposal: ScopeProposal; decision: Decision } | null>(
    null,
  );
  const [dialogError, setDialogError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [scopeRes, proposalRes, approvalRes] = await Promise.all([
        getScope(client, missionId),
        listScopeProposals(client, missionId),
        listApprovals(client, missionId),
      ]);
      setScope(scopeRes);
      setProposals(proposalRes.proposals);
      setApprovals(approvalRes.approvals);
      setPanelError(null);
    } catch (e) {
      setPanelError(formatApiError(e));
    } finally {
      setLoading(false);
    }
  }, [client, missionId]);

  useEffect(() => {
    void Promise.resolve().then(() => load());
  }, [load, refreshKey]);

  function openDecision(proposal: ScopeProposal, decision: Decision) {
    setDialogError(null);
    setDialog({ proposal, decision });
  }

  async function confirmDecision(reason: string, password: string) {
    if (!dialog) return;
    setBusy(true);
    setDialogError(null);
    try {
      const reauth = await requestReauth(client, password);
      const body = { reason, re_auth_token: reauth.re_auth_token };
      if (dialog.decision === "approve") {
        await approveScopeProposal(client, missionId, dialog.proposal.proposal_id, body);
      } else {
        await rejectScopeProposal(client, missionId, dialog.proposal.proposal_id, body);
      }
      setDialog(null);
      await load();
      onUpdated?.();
    } catch (e) {
      const message = formatApiError(e);
      if (e instanceof ApiError && e.status === 409) {
        setDialog(null);
        await load();
        setPanelError(message);
        onUpdated?.();
      } else {
        setDialogError(message);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Scope" data-testid="scope-panel" style={{ display: "grid", gap: "0.5rem" }}>
      <h3 style={{ color: "var(--sekira-light-1)" }}>Scope</h3>
      {loading && !scope && (
        <p role="status" style={{ color: "var(--sekira-light-4)" }}>
          Memuat scope…
        </p>
      )}
      {panelError && (
        <p role="alert" data-testid="scope-error" style={{ color: "var(--sekira-status-danger)" }}>
          {panelError}
        </p>
      )}
      {scope && (
        <div data-testid="scope-summary">
          <p style={{ color: "var(--sekira-light-3)" }}>
            scope_version: <strong data-testid="scope-version">{scope.scope_version}</strong>
          </p>
          {scope.rules.length === 0 ? (
            <p style={{ color: "var(--sekira-light-4)" }}>Belum ada aturan scope aktif.</p>
          ) : (
            <ul aria-label="Active scope rules" style={{ paddingLeft: "1.1rem" }}>
              {scope.rules.map((rule) => (
                <li key={rule.scope_id} style={{ color: "var(--sekira-light-2)" }}>
                  <strong>{rule.kind}</strong> {rule.target_type} {rule.value}
                  {rule.ports?.length ? ` ports=${rule.ports.join(",")}` : ""}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <h4 style={{ color: "var(--sekira-light-2)" }}>Scope proposals</h4>
      {proposals.length === 0 ? (
        <p style={{ color: "var(--sekira-light-4)" }}>Tidak ada usulan scope.</p>
      ) : (
        <ul aria-label="Scope proposals" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {proposals.map((proposal) => {
            const reason = proposalStatusReason(proposal, approvals);
            const pending = proposal.status === "PENDING";
            return (
              <li
                key={proposal.proposal_id}
                data-testid={`proposal-${proposal.proposal_id}`}
                style={{
                  border: "1px solid var(--sekira-dark-3)",
                  padding: "0.5rem",
                  marginBottom: "0.5rem",
                  color: "var(--sekira-light-2)",
                }}
              >
                <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
                  <strong>{proposal.proposal_id}</strong>
                  <span data-testid={`proposal-status-${proposal.proposal_id}`}>
                    {proposal.status}
                  </span>
                  <span style={{ color: "var(--sekira-light-4)" }}>
                    base scope_version {proposal.base_scope_version}
                  </span>
                </div>
                <div style={{ color: "var(--sekira-light-3)", fontSize: "0.9rem" }}>
                  {proposal.diff.map((op, idx) => (
                    <span key={`${proposal.proposal_id}-${idx}`}>
                      {idx > 0 ? "; " : ""}
                      {op.op} {op.rule.kind} {op.rule.target_type} {op.rule.value}
                      {op.rule.ports?.length ? `:${op.rule.ports.join(",")}` : ""}
                    </span>
                  ))}
                </div>
                {proposal.rationale && (
                  <p style={{ color: "var(--sekira-light-3)", fontSize: "0.9rem" }}>
                    Rationale: {maskSensitive(proposal.rationale)}
                  </p>
                )}
                {proposal.expires_at && (
                  <p style={{ color: "var(--sekira-light-4)", fontSize: "0.85rem" }}>
                    Expires: {proposal.expires_at}
                  </p>
                )}
                {!pending && reason && (
                  <p
                    data-testid={`proposal-reason-${proposal.proposal_id}`}
                    style={{ color: "var(--sekira-status-danger)", fontSize: "0.9rem" }}
                  >
                    Alasan: {maskSensitive(reason)}
                  </p>
                )}
                {pending && (
                  <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.4rem" }}>
                    <button
                      type="button"
                      data-testid={`approve-proposal-${proposal.proposal_id}`}
                      onClick={() => openDecision(proposal, "approve")}
                      style={{
                        background: "var(--sekira-status-success)",
                        color: "var(--sekira-dark-1)",
                      }}
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      data-testid={`reject-proposal-${proposal.proposal_id}`}
                      onClick={() => openDecision(proposal, "reject")}
                      style={{
                        background: "var(--sekira-status-danger)",
                        color: "var(--sekira-light-1)",
                      }}
                    >
                      Reject
                    </button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {dialog && (
        <DecisionDialog
          title={`${decisionLabel(dialog.decision)} scope proposal`}
          subject={`Proposal ${dialog.proposal.proposal_id}: ${dialog.proposal.diff
            .map((op) => `${op.rule.kind} ${op.rule.target_type} ${op.rule.value}`)
            .join("; ")}`}
          consequence={
            dialog.decision === "approve"
              ? "Scope aktif akan berubah dan scope_version bertambah setelah server mengonfirmasi."
              : "Usulan ditolak; scope aktif tidak berubah."
          }
          confirmLabel={`Konfirmasi ${decisionLabel(dialog.decision)}`}
          requiresStepUp
          busy={busy}
          error={dialogError}
          onConfirm={(reason, password) => void confirmDecision(reason, password)}
          onClose={() => setDialog(null)}
        />
      )}
    </section>
  );
}
