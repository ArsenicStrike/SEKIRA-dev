/**
 * Human-readable API error mapping shared by feature panels (issue #35).
 *
 * Handles the error codes called out by the issue explicitly:
 * 403 STEP_UP_REQUIRED, 409 conflicts, 422 policy/validation, 503 dependency.
 * Never includes request bodies, tokens, or secrets in the rendered message.
 */
import { ApiError } from "./client";

function requestSuffix(error: ApiError): string {
  return error.requestId ? ` (request ${error.requestId})` : "";
}

export function formatApiError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return "Aksi gagal. Periksa koneksi lalu coba lagi.";
  }
  const req = requestSuffix(error);
  if (error.status === 403 && error.code === "STEP_UP_REQUIRED") {
    return "Step-up re-auth diperlukan: konfirmasi password Leader, lalu kirim token sekali pakai.";
  }
  if (error.status === 409 || error.code === "STATE_CONFLICT") {
    return `Konflik state (409): ${error.message}. Muat ulang data terbaru sebelum mencoba lagi.${req}`;
  }
  if (error.status === 422 || error.code === "POLICY_REJECTED") {
    return `Ditolak validasi/kebijakan (422): ${error.message}${req}`;
  }
  if (error.status === 503 || error.code === "DEPENDENCY_UNAVAILABLE") {
    return `Layanan sementara tidak tersedia (503): ${error.message}. Coba lagi nanti.${req}`;
  }
  if (error.code === "APPROVAL_EXPIRED" || error.code === "APPROVAL_INVALIDATED") {
    return `${error.message}${req}`;
  }
  if (error.status === 401) {
    return `Autentikasi diperlukan (401): ${error.message}${req}`;
  }
  if (error.status >= 500) {
    return `Kesalahan server (${error.status}): ${error.message}${req}`;
  }
  return `${error.code || "ERROR"} (${error.status}): ${error.message}${req}`;
}

/** Mask secret-looking substrings in free-form text before rendering. */
export function maskSensitive(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .replace(/(password|passwd|secret|token|api[_-]?key|authorization)\s*[:=]\s*\S+/gi, "$1=••••")
    .replace(/Bearer\s+[A-Za-z0-9._-]+/gi, "Bearer ••••")
    .replace(/\b(re_)?auth[_-]?token\s*[:=]\s*\S+/gi, "token=••••");
}

/** Fingerprints are display-only proof of binding; never show them in full. */
export function maskFingerprint(value: string | null | undefined): string {
  if (!value) return "—";
  if (value.length <= 8) return "••••";
  return `${value.slice(0, 6)}…${value.slice(-4)}`;
}
