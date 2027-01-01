import { describe, expect, it } from "vitest";

import { ApiError } from "./client";
import { formatApiError, maskFingerprint, maskSensitive } from "./errors";

function apiError(status: number, code: string, message: string): ApiError {
  return new ApiError({ status, code, message, requestId: "req_1" });
}

describe("formatApiError", () => {
  it("maps 403 STEP_UP_REQUIRED, 409, 422, and 503 to clear messages", () => {
    expect(formatApiError(apiError(403, "STEP_UP_REQUIRED", "token required"))).toContain(
      "Step-up re-auth diperlukan",
    );
    expect(formatApiError(apiError(409, "STATE_CONFLICT", "expired"))).toContain(
      "Konflik state (409)",
    );
    expect(formatApiError(apiError(422, "POLICY_REJECTED", "denied"))).toContain(
      "Ditolak validasi/kebijakan (422)",
    );
    expect(formatApiError(apiError(503, "DEPENDENCY_UNAVAILABLE", "down"))).toContain(
      "Layanan sementara tidak tersedia (503)",
    );
  });

  it("masks secret-looking values and truncates fingerprints", () => {
    expect(maskSensitive("host app password=supersecret token:abc")).not.toContain("supersecret");
    expect(maskSensitive("host app password=supersecret token:abc")).not.toContain("abc");
    expect(maskSensitive("Bearer abc.def.ghi")).toBe("Bearer ••••");
    expect(maskSensitive(null)).toBe("—");
    const fp = "sha256:0123456789abcdef0123456789abcdef";
    const masked = maskFingerprint(fp);
    expect(masked).not.toBe(fp);
    expect(masked).not.toContain("789abcdef");
    expect(maskFingerprint("short")).toBe("••••");
  });
});
