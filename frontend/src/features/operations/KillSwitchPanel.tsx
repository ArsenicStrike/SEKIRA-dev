/**
 * Kill switch panel (issue #35, frontend.md §5.9): always visible and
 * requires confirmation + step-up re-auth for global scope and per-mission
 * abort. Waits for the server response and shows cleanup status.
 */
import { useId, useState, type FormEvent } from "react";

import type { ApiClient } from "@/shared/api/client";
import { formatApiError } from "@/shared/api/errors";
import type { MissionStatus } from "@/shared/contracts/generated";
import { abortMission } from "@/features/mission/api";
import { requestReauth } from "@/features/approvals/api";

import { killSwitchAll, type KillSwitchAllResult } from "./api";

interface Props {
  client: ApiClient;
  missionId: string;
  missionName?: string | undefined;
  status: MissionStatus;
  cleanupStatus?: string | null | undefined;
  onUpdated?: () => void;
}

type Scope = "mission" | "all";

export function KillSwitchPanel({
  client,
  missionId,
  missionName,
  status,
  cleanupStatus,
  onUpdated,
}: Props) {
  const passwordId = useId();
  const [confirmScope, setConfirmScope] = useState<Scope | null>(null);
  const [reason, setReason] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);

  function open(scope: Scope) {
    setError(null);
    setReason("");
    setPassword("");
    setConfirmScope(scope);
  }

  function close() {
    if (busy) return;
    setConfirmScope(null);
    setPassword("");
  }

  async function handleConfirm(e: FormEvent) {
    e.preventDefault();
    if (!confirmScope) return;
    setBusy(true);
    setError(null);
    try {
      const auditReason = reason.trim() || "leader kill switch";
      // Step-up re-auth: one-time token is requested for this confirm only.
      const reauth = await requestReauth(client, password);
      const token = reauth.re_auth_token;
      if (confirmScope === "mission") {
        const res = (await abortMission(client, missionId, auditReason, token)) as unknown as {
          status?: string;
          state_version?: number;
        };
        setResult(
          `Kill switch mission aktif. Status cleanup: ${res.status ?? "ABORTING"}${
            typeof res.state_version === "number" ? ` (state_version ${res.state_version})` : ""
          }.`,
        );
      } else {
        const res: KillSwitchAllResult = await killSwitchAll(client, auditReason, token);
        const ids = res.aborted_mission_ids ?? res.affected?.map((a) => a.mission_id) ?? [];
        const count = res.count ?? ids.length;
        setResult(
          `Kill switch global aktif. Cleanup dimulai untuk ${count} mission${
            ids.length > 0 ? `: ${ids.join(", ")}` : ""
          }.`,
        );
      }
      setConfirmScope(null);
      setPassword("");
      onUpdated?.();
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-label="Kill Switch"
      data-testid="kill-switch-panel"
      style={{ display: "grid", gap: "0.5rem" }}
    >
      <h3 style={{ color: "var(--sekira-status-danger)" }}>Kill Switch</h3>
      <p style={{ color: "var(--sekira-light-3)", fontSize: "0.9rem" }}>
        {status === "RUNNING"
          ? "Mission RUNNING — kill switch darurat selalu tersedia untuk menghentikan eksekusi."
          : `Status mission: ${status}. Kill switch tetap tersedia bila diperlukan.`}
      </p>
      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
        <button
          type="button"
          data-testid="open-mission-kill-switch"
          onClick={() => open("mission")}
          style={{ background: "var(--sekira-status-danger)", color: "var(--sekira-light-1)" }}
        >
          Mission kill switch
        </button>
        <button
          type="button"
          data-testid="open-global-kill-switch"
          onClick={() => open("all")}
          style={{ background: "var(--sekira-status-danger)", color: "var(--sekira-light-1)" }}
        >
          Global kill switch
        </button>
      </div>

      {result && (
        <p
          role="status"
          data-testid="kill-switch-result"
          style={{ color: "var(--sekira-status-info)" }}
        >
          {result}
        </p>
      )}
      {cleanupStatus && (
        <p
          role="status"
          data-testid="kill-switch-cleanup"
          style={{ color: "var(--sekira-status-info)" }}
        >
          {cleanupStatus}
        </p>
      )}

      {confirmScope && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={
            confirmScope === "mission" ? "Confirm mission kill switch" : "Confirm global kill switch"
          }
          style={{
            position: "fixed",
            inset: 0,
            background: "var(--sekira-dark-6)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 70,
          }}
          onClick={close}
        >
          <form
            onSubmit={(e) => void handleConfirm(e)}
            onClick={(e) => e.stopPropagation()}
            style={{
              background: "var(--sekira-dark-1)",
              border: "1px solid var(--sekira-status-danger)",
              padding: "1.25rem",
              minWidth: "26rem",
              maxWidth: "34rem",
              display: "flex",
              flexDirection: "column",
              gap: "0.75rem",
            }}
          >
            <h2 style={{ color: "var(--sekira-light-1)" }}>
              {confirmScope === "mission"
                ? `Kill switch mission ${missionName ?? missionId}?`
                : "Kill switch global (semua mission)?"}
            </h2>
            <p style={{ color: "var(--sekira-light-3)" }}>
              {confirmScope === "mission"
                ? "Mission ini akan dihentikan preemptif dan cleanup dijalankan. Tindakan ini tercatat di audit."
                : "Semua mission non-terminal akan dihentikan preemptif. Pastikan ini tindakan darurat yang disengaja."}
            </p>
            <label htmlFor="kill-switch-reason" style={{ color: "var(--sekira-light-2)" }}>
              Alasan (audit)
            </label>
            <input
              id="kill-switch-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              disabled={busy}
              maxLength={500}
            />
            <label htmlFor={passwordId} style={{ color: "var(--sekira-light-2)" }}>
              Password Leader (step-up re-auth)
            </label>
            <input
              id={passwordId}
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={busy}
            />
            {error && (
              <p
                role="alert"
                data-testid="kill-switch-error"
                style={{ color: "var(--sekira-status-danger)" }}
              >
                {error}
              </p>
            )}
            <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end" }}>
              <button
                type="button"
                onClick={close}
                disabled={busy}
                style={{ color: "var(--sekira-light-2)", background: "none" }}
              >
                Cancel
              </button>
              <button
                type="submit"
                data-testid="confirm-kill-switch"
                disabled={busy || password.trim().length === 0}
                style={{ background: "var(--sekira-status-danger)", color: "white" }}
              >
                {busy ? "Menunggu server…" : "Konfirmasi kill switch"}
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
