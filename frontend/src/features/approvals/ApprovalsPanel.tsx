/**
 * Approvals screen (frontend.md §5.6, issue #35): queue with action/target/
 * expected effect/risk/expiry, approve/deny after confirmation, step-up
 * re-auth with single-use token, explicit expiry/invalidation reasons.
 * No auto-approve action exists; all decisions wait for the server.
 */
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "@/shared/api/client";
import { ApiError } from "@/shared/api/client";
import { formatApiError, maskFingerprint, maskSensitive } from "@/shared/api/errors";
import type { Approval, ApprovalDecision } from "@/shared/contracts/generated";

import { decideApproval, listApprovals, requestReauth } from "./api";
import { DecisionDialog } from "./DecisionDialog";

interface Props {
  client: ApiClient;
  missionId: string;
  refreshKey?: number;
  onUpdated?: () => void;
}

interface DialogState {
  approval: Approval;
  decision: ApprovalDecision;
  requiresStepUp: boolean;
}

function needsStepUp(approval: Approval): boolean {
  return approval.subject_type === "scope_proposal" || approval.risk_class === "critical";
}

function decisionText(decision: ApprovalDecision): string {
  return decision === "approve" ? "Approve" : "Deny";
}

function approvalTarget(approval: Approval): string {
  if (approval.target) return approval.target;
  if (approval.subject_type === "scope_proposal") {
    return `proposal ${approval.proposal_id ?? approval.subject_id}`;
  }
  return "—";
}

function approvalEffect(approval: Approval): string {
  if (approval.expected_effect) return approval.expected_effect;
  if (approval.rationale) return approval.rationale;
  if (approval.subject_type === "scope_proposal") return "Perubahan scope aktif";
  return "—";
}

function statusReason(approval: Approval): string | null {
  if (approval.reason) return approval.reason;
  if (approval.status === "EXPIRED") return "Kedaluwarsa (melewati expires_at)";
  if (approval.status === "INVALIDATED") return "Diinvalidasi (state/action binding berubah)";
  return null;
}

export function ApprovalsPanel({ client, missionId, refreshKey = 0, onUpdated }: Props) {
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [loading, setLoading] = useState(true);
  const [panelError, setPanelError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<DialogState | null>(null);
  const [dialogError, setDialogError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await listApprovals(client, missionId);
      setApprovals(res.approvals);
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

  function openDecision(approval: Approval, decision: ApprovalDecision) {
    setDialogError(null);
    setDialog({ approval, decision, requiresStepUp: needsStepUp(approval) });
  }

  async function confirmDecision(reason: string, password: string) {
    if (!dialog) return;
    setBusy(true);
    setDialogError(null);
    try {
      const body: {
        decision: ApprovalDecision;
        reason?: string;
        re_auth_token?: string;
      } = { decision: dialog.decision, reason };
      if (dialog.requiresStepUp) {
        const reauth = await requestReauth(client, password);
        body.re_auth_token = reauth.re_auth_token;
      }
      await decideApproval(client, dialog.approval.approval_id, body);
      setDialog(null);
      await load();
      onUpdated?.();
    } catch (e) {
      const message = formatApiError(e);
      if (e instanceof ApiError && e.status === 403 && e.code === "STEP_UP_REQUIRED") {
        // Server says step-up is required even though the client did not
        // pre-detect it (e.g. newly marked critical): expose the password
        // field and require an explicit retry; never auto-retry.
        setDialog((prev) => (prev ? { ...prev, requiresStepUp: true } : prev));
        setDialogError(message);
      } else if (e instanceof ApiError && e.status === 409) {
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
    <section
      aria-label="Approvals"
      data-testid="approvals-panel"
      style={{ display: "grid", gap: "0.5rem" }}
    >
      <h3 style={{ color: "var(--sekira-light-1)" }}>Approvals</h3>
      <p style={{ color: "var(--sekira-light-4)", fontSize: "0.85rem" }}>
        Keputusan hanya setelah konfirmasi Leader; tidak ada auto-approve. Risk critical/scope
        proposal memakai step-up re-auth token sekali pakai.
      </p>
      {loading && approvals.length === 0 && (
        <p role="status" style={{ color: "var(--sekira-light-4)" }}>
          Memuat approvals…
        </p>
      )}
      {panelError && (
        <p
          role="alert"
          data-testid="approvals-error"
          style={{ color: "var(--sekira-status-danger)" }}
        >
          {panelError}
        </p>
      )}
      {!loading && approvals.length === 0 && !panelError && (
        <p style={{ color: "var(--sekira-light-4)" }}>Tidak ada approval.</p>
      )}

      <ul aria-label="Approval queue" style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {approvals.map((approval) => {
          const pending = approval.status === "PENDING";
          const reason = statusReason(approval);
          return (
            <li
              key={approval.approval_id}
              data-testid={`approval-${approval.approval_id}`}
              style={{
                border: "1px solid var(--sekira-dark-3)",
                padding: "0.6rem",
                marginBottom: "0.5rem",
                color: "var(--sekira-light-2)",
              }}
            >
              <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
                <strong>{approval.approval_id}</strong>
                <span data-testid={`approval-status-${approval.approval_id}`}>
                  {approval.status}
                </span>
                {approval.risk_class && (
                  <span data-testid={`approval-risk-${approval.approval_id}`}>
                    risk: {approval.risk_class}
                  </span>
                )}
                <span style={{ color: "var(--sekira-light-4)" }}>
                  {approval.subject_type}
                </span>
              </div>

              <dl
                style={{
                  display: "grid",
                  gridTemplateColumns: "max-content 1fr",
                  gap: "0.15rem 0.5rem",
                  margin: "0.4rem 0",
                  fontSize: "0.9rem",
                }}
              >
                <dt style={{ color: "var(--sekira-light-4)" }}>Action</dt>
                <dd style={{ margin: 0 }}>{maskSensitive(approval.subject_id)}</dd>
                <dt style={{ color: "var(--sekira-light-4)" }}>Target</dt>
                <dd style={{ margin: 0 }}>{maskSensitive(approvalTarget(approval))}</dd>
                <dt style={{ color: "var(--sekira-light-4)" }}>Expected effect</dt>
                <dd style={{ margin: 0 }}>{maskSensitive(approvalEffect(approval))}</dd>
                <dt style={{ color: "var(--sekira-light-4)" }}>Requested by</dt>
                <dd style={{ margin: 0 }}>
                  {approval.requested_by.kind}/{maskSensitive(approval.requested_by.id)}
                </dd>
                <dt style={{ color: "var(--sekira-light-4)" }}>Action fingerprint</dt>
                <dd data-testid={`approval-fingerprint-${approval.approval_id}`} style={{ margin: 0 }}>
                  {maskFingerprint(approval.action_fingerprint)}
                </dd>
                <dt style={{ color: "var(--sekira-light-4)" }}>Expires</dt>
                <dd style={{ margin: 0 }}>{approval.expires_at ?? "—"}</dd>
                {approval.decision && (
                  <>
                    <dt style={{ color: "var(--sekira-light-4)" }}>Decision</dt>
                    <dd style={{ margin: 0 }}>{approval.decision}</dd>
                  </>
                )}
              </dl>

              {reason && (
                <p
                  data-testid={`approval-reason-${approval.approval_id}`}
                  style={{ color: "var(--sekira-status-danger)", fontSize: "0.9rem" }}
                >
                  Alasan: {maskSensitive(reason)}
                </p>
              )}

              {pending ? (
                <div style={{ display: "flex", gap: "0.5rem" }}>
                  <button
                    type="button"
                    data-testid={`approve-approval-${approval.approval_id}`}
                    onClick={() => openDecision(approval, "approve")}
                    style={{
                      background: "var(--sekira-status-success)",
                      color: "var(--sekira-dark-1)",
                    }}
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    data-testid={`deny-approval-${approval.approval_id}`}
                    onClick={() => openDecision(approval, "deny")}
                    style={{
                      background: "var(--sekira-status-danger)",
                      color: "var(--sekira-light-1)",
                    }}
                  >
                    Deny
                  </button>
                </div>
              ) : (
                <p style={{ color: "var(--sekira-light-4)", fontSize: "0.85rem" }}>
                  Tidak ada aksi untuk approval berstatus {approval.status}.
                </p>
              )}
            </li>
          );
        })}
      </ul>

      {dialog && (
        <DecisionDialog
          title={`${decisionText(dialog.decision)} approval`}
          subject={`${dialog.approval.approval_id} — ${approvalTarget(dialog.approval)}: ${approvalEffect(
            dialog.approval,
          )}`}
          consequence={
            dialog.decision === "approve"
              ? "Approval dicatat atas nama Leader; aksi berisiko hanya boleh berjalan setelah server mengonfirmasi."
              : "Aksi ditolak dan tidak boleh dijalankan; alasan disimpan untuk audit."
          }
          confirmLabel={`Konfirmasi ${decisionText(dialog.decision)}`}
          requiresStepUp={dialog.requiresStepUp}
          busy={busy}
          error={dialogError}
          onConfirm={(reason, password) => void confirmDecision(reason, password)}
          onClose={() => setDialog(null)}
        />
      )}
    </section>
  );
}
