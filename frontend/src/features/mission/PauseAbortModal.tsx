/**
 * Pause / Abort confirmation modal (issue #30: "Abort meminta konfirmasi
 * dan menampilkan status cleanup").
 * Abort = kill switch scope=mission (frontend.md §5.1); cleanup status is
 * shown from the `kill_switch.activated` event after confirm.
 */
import type { ReactNode } from "react";

interface Props {
  action: "pause" | "abort";
  missionName: string;
  onPause?: () => void;
  onAbort?: () => void;
  onClose: () => void;
  /** Rendered after the abort response lands — cleanup status. */
  children?: ReactNode;
}

export function PauseAbortModal({ action, missionName, onPause, onAbort, onClose, children }: Props) {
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
      onClick={onClose}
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
        {isAbort && children}
        <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end" }}>
          <button
            type="button"
            onClick={onClose}
            style={{ color: "var(--sekira-light-2)", background: "none" }}
          >
            Cancel
          </button>
          {isAbort ? (
            <button
              type="button"
              onClick={onAbort}
              style={{ background: "var(--sekira-status-danger)", color: "white" }}
            >
              Confirm abort
            </button>
          ) : (
            <button
              type="button"
              onClick={onPause}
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
