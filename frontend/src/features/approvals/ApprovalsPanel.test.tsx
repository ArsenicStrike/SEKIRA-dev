import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Approval } from "@/shared/contracts/generated";
import { createMockApi, errorBody, type RecordedCall } from "@/test/mockApi";

import { ApprovalsPanel } from "./ApprovalsPanel";

function makeApproval(overrides: Partial<Approval> = {}): Approval {
  return {
    approval_id: "apr_1",
    mission_id: "mis_1",
    subject_type: "action",
    subject_id: "act_1",
    proposal_id: null,
    status: "PENDING",
    decision: null,
    action_fingerprint: "sha256:0123456789abcdef0123456789abcdef",
    risk_class: "critical",
    state_version: 3,
    requested_by: { kind: "planner", id: "planner_1" },
    requested_at: "2026-01-01T00:00:00Z",
    decided_by: null,
    decided_at: null,
    consumed_at: null,
    reason: null,
    expires_at: "2026-01-01T01:00:00Z",
    target: "db.internal app password=supersecret",
    expected_effect: "dump credential token=leaktoken",
    rationale: "collect proof",
    evidence_refs: ["evd_1"],
    ...overrides,
  };
}

function decisionCalls(calls: RecordedCall[]): RecordedCall[] {
  return calls.filter((c) => c.path === "/api/v1/approvals/apr_1/decision");
}

describe("ApprovalsPanel", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("requires confirmation + step-up re-auth and sends a single-use token for critical approval", async () => {
    let approval = makeApproval();
    let reauthCount = 0;
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/approvals") {
        return { body: { approvals: [approval] } };
      }
      if (call.method === "POST" && call.path === "/auth/reauth") {
        expect(call.body).toEqual({ password: "correct-password" });
        reauthCount += 1;
        return {
          body: {
            re_auth_token: `rea_once_${reauthCount}`,
            expires_at: "2026-01-01T00:15:00Z",
          },
        };
      }
      if (call.method === "POST" && call.path === "/api/v1/approvals/apr_1/decision") {
        approval = {
          ...approval,
          status: "DECIDED",
          decision: "approve",
          reason: String(call.body?.reason ?? ""),
          decided_by: "leader_1",
          decided_at: "2026-01-01T00:05:00Z",
          consumed_at: "2026-01-01T00:05:00Z",
        };
        return { body: { approval_status: "DECIDED", decision: "approve" } };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<ApprovalsPanel client={mock.client} missionId="mis_1" />);

    expect(await screen.findByText(/risk: critical/)).toBeInTheDocument();
    // Sensitive values are masked; full fingerprint and secrets are absent.
    expect(document.body.textContent).not.toContain("supersecret");
    expect(document.body.textContent).not.toContain("leaktoken");
    expect(document.body.textContent).not.toContain("0123456789abcdef");
    expect(screen.queryByRole("button", { name: /auto/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("approve-approval-apr_1"));
    expect(screen.getByRole("dialog", { name: "Approve approval" })).toBeInTheDocument();
    // Confirmation alone is not enough: no decision request yet, and password is required.
    expect(decisionCalls(mock.calls)).toHaveLength(0);
    const confirm = screen.getByRole("button", { name: "Konfirmasi Approve" });
    expect(confirm).toBeDisabled();
    expect(screen.queryByRole("button", { name: /auto/i })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Password Leader (step-up re-auth)"), {
      target: { value: "correct-password" },
    });
    fireEvent.change(screen.getByLabelText("Alasan (audit)"), {
      target: { value: "verified by leader" },
    });
    fireEvent.click(confirm);

    await waitFor(() => expect(decisionCalls(mock.calls)).toHaveLength(1));
    const decision = decisionCalls(mock.calls)[0]!;
    expect(decision.body).toMatchObject({
      decision: "approve",
      reason: "verified by leader",
      re_auth_token: "rea_once_1",
    });
    const reauthIndex = mock.calls.findIndex((c) => c.path === "/auth/reauth");
    const decisionIndex = mock.calls.findIndex(
      (c) => c.path === "/api/v1/approvals/apr_1/decision",
    );
    expect(reauthIndex).toBeGreaterThanOrEqual(0);
    expect(decisionIndex).toBeGreaterThan(reauthIndex);

    expect(await screen.findByTestId("approval-status-apr_1")).toHaveTextContent("DECIDED");
    expect(document.body.textContent).not.toContain("rea_once_1");
    expect(document.body.textContent).not.toContain("correct-password");
  });

  it("denies with confirmation without asking step-up for low-risk actions", async () => {
    let approval = makeApproval({ risk_class: "low", action_fingerprint: "fp-low" });
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/approvals") {
        return { body: { approvals: [approval] } };
      }
      if (call.method === "POST" && call.path === "/api/v1/approvals/apr_1/decision") {
        approval = {
          ...approval,
          status: "DECIDED",
          decision: "deny",
          reason: String(call.body?.reason ?? ""),
        };
        return { body: { approval_status: "DECIDED", decision: "deny" } };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<ApprovalsPanel client={mock.client} missionId="mis_1" />);
    await screen.findByText(/risk: low/);
    fireEvent.click(screen.getByTestId("deny-approval-apr_1"));
    expect(screen.getByRole("dialog", { name: "Deny approval" })).toBeInTheDocument();
    expect(screen.queryByLabelText(/Password Leader/)).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Alasan (audit)"), {
      target: { value: "out of RoE" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Konfirmasi Deny" }));

    await waitFor(() => expect(decisionCalls(mock.calls)).toHaveLength(1));
    const decision = decisionCalls(mock.calls)[0]!;
    expect(decision.body).toMatchObject({ decision: "deny", reason: "out of RoE" });
    expect(decision.body?.re_auth_token).toBeUndefined();
    expect(mock.calls.some((c) => c.path === "/auth/reauth")).toBe(false);
    expect(await screen.findByTestId("approval-status-apr_1")).toHaveTextContent("DECIDED");
  });

  it("shows rejection/expiry/invalidation reasons and no action buttons for terminal approvals", async () => {
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/approvals") {
        return {
          body: {
            approvals: [
              makeApproval({ approval_id: "apr_exp", status: "EXPIRED", reason: "expired at T0" }),
              makeApproval({
                approval_id: "apr_inv",
                status: "INVALIDATED",
                reason: "binding drift: state_version changed",
              }),
              makeApproval({
                approval_id: "apr_dec",
                status: "DECIDED",
                decision: "deny",
                reason: "dangerous action denied",
              }),
            ],
          },
        };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<ApprovalsPanel client={mock.client} missionId="mis_1" />);
    expect(await screen.findByText(/expired at T0/)).toBeInTheDocument();
    expect(screen.getByText(/binding drift: state_version changed/)).toBeInTheDocument();
    expect(screen.getByText(/dangerous action denied/)).toBeInTheDocument();
    expect(screen.queryByTestId("approve-approval-apr_exp")).not.toBeInTheDocument();
    expect(screen.queryByTestId("deny-approval-apr_exp")).not.toBeInTheDocument();
    expect(screen.queryByTestId("approve-approval-apr_inv")).not.toBeInTheDocument();
    expect(screen.queryByTestId("approve-approval-apr_dec")).not.toBeInTheDocument();
  });

  it("handles 403 STEP_UP_REQUIRED by surfacing a clear message and retrying with opt-in step-up", async () => {
    let approval = makeApproval({ risk_class: "high" });
    let token = 0;
    let attempts = 0;
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/approvals") {
        return { body: { approvals: [approval] } };
      }
      if (call.method === "POST" && call.path === "/auth/reauth") {
        token += 1;
        return { body: { re_auth_token: `rea_${token}`, expires_at: "2026-01-01T00:15:00Z" } };
      }
      if (call.method === "POST" && call.path === "/api/v1/approvals/apr_1/decision") {
        attempts += 1;
        if (attempts === 1) {
          return { status: 403, body: errorBody("STEP_UP_REQUIRED", "re_auth_token required") };
        }
        approval = { ...approval, status: "DECIDED", decision: "approve" };
        return { body: { approval_status: "DECIDED", decision: "approve" } };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<ApprovalsPanel client={mock.client} missionId="mis_1" />);
    await screen.findByText(/risk: high/);
    fireEvent.click(screen.getByTestId("approve-approval-apr_1"));
    fireEvent.click(screen.getByRole("button", { name: "Konfirmasi Approve" }));

    expect(await screen.findByTestId("decision-error")).toHaveTextContent(
      "Step-up re-auth diperlukan",
    );
    // First attempt sent no token; now the dialog exposes the password field.
    expect(decisionCalls(mock.calls)[0]?.body?.re_auth_token).toBeUndefined();
    expect(screen.getByRole("dialog", { name: "Approve approval" })).toBeInTheDocument();
    const password = screen.getByLabelText("Password Leader (step-up re-auth)");
    fireEvent.change(password, { target: { value: "correct-password" } });
    fireEvent.click(screen.getByRole("button", { name: "Konfirmasi Approve" }));

    await waitFor(() => expect(decisionCalls(mock.calls)).toHaveLength(2));
    expect(decisionCalls(mock.calls)[1]?.body?.re_auth_token).toBe("rea_1");
    expect(await screen.findByTestId("approval-status-apr_1")).toHaveTextContent("DECIDED");
  });

  it("on 409 refreshes the queue so the expired status and reason are shown", async () => {
    let approval = makeApproval({ risk_class: "low" });
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/approvals") {
        return { body: { approvals: [approval] } };
      }
      if (call.method === "POST" && call.path === "/api/v1/approvals/apr_1/decision") {
        approval = {
          ...approval,
          status: "EXPIRED",
          reason: "approval expired before decision",
        };
        return { status: 409, body: errorBody("STATE_CONFLICT", "approval expired") };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<ApprovalsPanel client={mock.client} missionId="mis_1" />);
    await screen.findByText(/risk: low/);
    fireEvent.click(screen.getByTestId("approve-approval-apr_1"));
    fireEvent.click(screen.getByRole("button", { name: "Konfirmasi Approve" }));

    expect(await screen.findByTestId("approvals-error")).toHaveTextContent("Konflik state (409)");
    expect(await screen.findByTestId("approval-status-apr_1")).toHaveTextContent("EXPIRED");
    expect(screen.getByText(/approval expired before decision/)).toBeInTheDocument();
    expect(screen.queryByTestId("approve-approval-apr_1")).not.toBeInTheDocument();
  });
});
