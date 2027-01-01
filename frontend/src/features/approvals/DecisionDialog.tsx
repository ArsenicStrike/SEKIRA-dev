/**
 * Confirmation dialog for sensitive decisions (approve/deny/scope).
 * Never auto-approves: the caller waits for the server response after the
 * Leader confirms. Step-up password is collected only when required and is
 * never persisted or rendered outside this password input.
 */
import { useId, useState, type FormEvent } from "react";

import { maskSensitive } from "@/shared/api/errors";

interface Props {
  title: string;
  subject: string;
  consequence: string;
  confirmLabel: string;
  requiresStepUp: boolean;
  busy: boolean;
  error: string | null;
  onConfirm: (reason: string, password: string) => void;
  onClose: () => void;
}

export function DecisionDialog({
  title,
  subject,
  consequence,
  confirmLabel,
  requiresStepUp,
  busy,
  error,
  onConfirm,
  onClose,
}: Props) {
  const reasonId = useId();
  const passwordId = useId();
  const [reason, setReason] = useState("");
  const [password, setPassword] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onConfirm(reason.trim(), password);
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      style={{
        position: "fixed",
        inset: 0,
        background: "var(--sekira-dark-6)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        zIndex: 60,
      }}
      onClick={busy ? undefined : onClose}
    >
      <form
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
        style={{
          background: "var(--sekira-dark-1)",
          border: "1px solid var(--sekira-status-caution)",
          padding: "1.25rem",
          minWidth: "26rem",
          maxWidth: "34rem",
          display: "flex",
          flexDirection: "column",
          gap: "0.75rem",
        }}
      >
        <h2 style={{ color: "var(--sekira-light-1)" }}>{title}</h2>
        <p data-testid="decision-subject" style={{ color: "var(--sekira-light-2)" }}>
          {maskSensitive(subject)}
        </p>
        <p data-testid="decision-consequence" style={{ color: "var(--sekira-light-3)" }}>
          {consequence}
        </p>

        <label htmlFor={reasonId} style={{ color: "var(--sekira-light-2)" }}>
          Alasan (audit)
        </label>
        <textarea
          id={reasonId}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          rows={2}
          maxLength={1000}
          disabled={busy}
        />

        {requiresStepUp && (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.25rem" }}>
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
              aria-describedby={`${passwordId}-note`}
            />
            <span
              id={`${passwordId}-note`}
              style={{ color: "var(--sekira-light-4)", fontSize: "0.85rem" }}
            >
              Token re-auth sekali pakai dibuat saat konfirmasi dan tidak ditampilkan.
            </span>
          </div>
        )}

        {error && (
          <p
            role="alert"
            data-testid="decision-error"
            style={{ color: "var(--sekira-status-danger)" }}
          >
            {error}
          </p>
        )}

        <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end" }}>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            style={{ color: "var(--sekira-light-2)", background: "none" }}
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy || (requiresStepUp && password.trim().length === 0)}
            style={{
              background:
                confirmLabel.toLowerCase().includes("tolak") ||
                confirmLabel.toLowerCase().includes("deny")
                  ? "var(--sekira-status-danger)"
                  : "var(--sekira-status-success)",
              color: "var(--sekira-dark-1)",
            }}
          >
            {busy ? "Menunggu server…" : confirmLabel}
          </button>
        </div>
      </form>
    </div>
  );
}
