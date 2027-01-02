/**
 * Pause / Abort confirmation modal (issue #30: "Abort meminta konfirmasi
 * dan menampilkan status cleanup").
 * Abort = kill switch scope=mission (frontend.md §5.1) and requires
 * step-up re-auth (security.md); cleanup status is shown from the
 * `kill_switch.activated` event after confirm.
 */
import { useId, useState, type ReactNode } from "react";

interface Props {
  action: "pause" | "abort";
  missionName: string;
  onPause?: () => void;
  onAbort?: (password?: string) => void;
  onClose: () => void;
  busy?: boolean;
  error?: string | null;
  /** Rendered after the abort response lands — cleanup status. */
  children?: ReactNode;
}

export function PauseAbortModal({
  action,
  missionName,
  onPause,
  onAbort,
  onClose,
  busy = false,
  error = null,
  children,
}: Props) {
  const passwordId = useId();
  const [password, setPassword] = useState("");
  const isAbort = action === "abort";
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={isAbort ? "Confirm abort" : "Confirm pause"}
      style={{
        position: "fixed",
        inset: 0,
        background: "var(--sekira-dark-6)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        zIndex: 50,
      }}
      onClick={busy ? undefined : onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          background: "var(--sekira-dark-1)",
          border: `1px solid var(${isAbort ? "--sekira-status-danger" : "--sekira-status-caution"})`,
          padding: "1.25rem",
          minWidth: "24rem",
          display: "flex",
          flexDirection: "column",
          gap: "0.75rem",
        }}
      >
        <h2 style={{ color: "var(--sekira-light-1)" }}>
          {isAbort ? `Abort ${missionName}?` : `Pause ${missionName}?`}
        </h2>
        <p style={{ color: "var(--sekira-light-3)" }}>
          {isAbort
            ? "Abort memanggil kill switch scope=mission. Cleanup sandbox/session dilakukan oleh backend; status cleanup ditampilkan dari event."
            : "Pause berlaku di batas turn: aksi/branch berjalan ditunggu selesai."}
        </p>
        {isAbort && (
          <>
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
          </>
        )}
        {error && (
          <p role="alert" data-testid="abort-error" style={{ color: "var(--sekira-status-danger)" }}>
            {error}
          </p>
        )}
        {isAbort && children}
        <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end" }}>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            style={{ color: "var(--sekira-light-2)", background: "none" }}
          >
            Cancel
          </button>
          {isAbort ? (
            <button
              type="button"
              onClick={() => onAbort?.(password)}
              disabled={busy || password.trim().length === 0}
              style={{ background: "var(--sekira-status-danger)", color: "white" }}
            >
              {busy ? "Menunggu server…" : "Confirm abort"}
            </button>
          ) : (
            <button
              type="button"
              onClick={onPause}
              disabled={busy}
              style={{ background: "var(--sekira-status-caution)", color: "var(--sekira-dark-1)" }}
            >
              Confirm pause
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
