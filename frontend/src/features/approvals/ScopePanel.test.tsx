import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type {
  Approval,
  ScopeProposal,
  ScopeResponse,
} from "@/shared/contracts/generated";
import { createMockApi, errorBody, type RecordedCall } from "@/test/mockApi";

import { ScopePanel } from "./ScopePanel";

function makeScope(scopeVersion: number): ScopeResponse {
  return {
    mission_id: "mis_1",
    scope_version: scopeVersion,
    rules: [
      {
        scope_id: "scp_1",
        kind: "allow",
        target_type: "domain",
        value: "corp.example",
        ports: [443],
        scope_version: scopeVersion,
      },
    ],
  };
}

function makeProposal(overrides: Partial<ScopeProposal> = {}): ScopeProposal {
  return {
    proposal_id: "prop_1",
    mission_id: "mis_1",
    base_scope_version: 2,
    diff: [
      {
        op: "add",
        rule: { kind: "allow", target_type: "domain", value: "api.corp.example" },
      },
    ],
    rationale: "approved RoE extension password=supersecret",
    requested_by: { kind: "leader", id: "ldr_1" },
    status: "PENDING",
    approval_id: "apr_1",
    decided_by: null,
    decided_at: null,
    expires_at: "2026-01-01T01:00:00Z",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeApproval(overrides: Partial<Approval> = {}): Approval {
  return {
    approval_id: "apr_1",
    mission_id: "mis_1",
    subject_type: "scope_proposal",
    subject_id: "prop_1",
    proposal_id: "prop_1",
    status: "PENDING",
    decision: null,
    action_fingerprint: "sha256:0123456789abcdef0123456789abcdef",
    risk_class: "high",
    state_version: 1,
    requested_by: { kind: "leader", id: "ldr_1" },
    requested_at: "2026-01-01T00:00:00Z",
    decided_by: null,
    decided_at: null,
    consumed_at: null,
    reason: null,
    expires_at: "2026-01-01T01:00:00Z",
    ...overrides,
  };
}

function approveCalls(calls: RecordedCall[]): RecordedCall[] {
  return calls.filter((c) =>
    c.path.startsWith("/api/v1/missions/mis_1/scope/proposals/prop_1/approve"),
  );
}

describe("ScopePanel", () => {
  it("shows active scope with scope_version and approves with re-auth token after confirmation", async () => {
    let scopeVersion = 2;
    let proposal = makeProposal();
    let approval = makeApproval();
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/scope") {
        return { body: makeScope(scopeVersion) };
      }
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/scope/proposals") {
        return { body: { proposals: [proposal] } };
      }
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/approvals") {
        return { body: { approvals: [approval] } };
      }
      if (call.method === "POST" && call.path === "/auth/reauth") {
        expect(call.body).toEqual({ password: "leader-pass" });
        return { body: { re_auth_token: "rea_once_xyz", expires_at: "2026-01-01T00:15:00Z" } };
      }
      if (
        call.method === "POST" &&
        call.path === "/api/v1/missions/mis_1/scope/proposals/prop_1/approve"
      ) {
        scopeVersion = 3;
        proposal = makeProposal({
          status: "APPROVED",
          decided_by: "ldr_1",
          decided_at: "2026-01-01T00:05:00Z",
        });
        approval = makeApproval({
          status: "DECIDED",
          decision: "approve",
          reason: String(call.body?.reason ?? ""),
          consumed_at: "2026-01-01T00:05:00Z",
        });
        return {
          body: {
            proposal_id: "prop_1",
            approval_id: "apr_1",
            status: "APPROVED",
            decision: "approve",
            approval_status: "DECIDED",
            decided_by: "ldr_1",
            decided_at: "2026-01-01T00:05:00Z",
            consumed_at: "2026-01-01T00:05:00Z",
            scope_version: 3,
          },
        };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<ScopePanel client={mock.client} missionId="mis_1" />);

    expect(await screen.findByTestId("scope-version")).toHaveTextContent("2");
    expect(screen.getAllByText(/corp\.example/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/api\.corp\.example/).length).toBeGreaterThan(0);
    // Sensitive content in rationale is masked.
    expect(document.body.textContent).not.toContain("supersecret");
    expect(screen.queryByRole("button", { name: /auto/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("approve-proposal-prop_1"));
    expect(screen.getByRole("dialog", { name: "Approve scope proposal" })).toBeInTheDocument();
    expect(approveCalls(mock.calls)).toHaveLength(0);
    const confirm = screen.getByRole("button", { name: "Konfirmasi Approve" });
    expect(confirm).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Password Leader (step-up re-auth)"), {
      target: { value: "leader-pass" },
    });
    fireEvent.change(screen.getByLabelText("Alasan (audit)"), {
      target: { value: "scope extension checked" },
    });
    fireEvent.click(confirm);

    await waitFor(() => expect(approveCalls(mock.calls)).toHaveLength(1));
    expect(approveCalls(mock.calls)[0]?.body).toMatchObject({
      reason: "scope extension checked",
      re_auth_token: "rea_once_xyz",
    });
    const reauthIndex = mock.calls.findIndex((c) => c.path === "/auth/reauth");
    const approveIndex = mock.calls.findIndex((c) =>
      c.path.endsWith("/scope/proposals/prop_1/approve"),
    );
    expect(approveIndex).toBeGreaterThan(reauthIndex);

    expect(await screen.findByTestId("scope-version")).toHaveTextContent("3");
    expect(await screen.findByTestId("proposal-status-prop_1")).toHaveTextContent("APPROVED");
    expect(document.body.textContent).not.toContain("rea_once_xyz");
    expect(document.body.textContent).not.toContain("leader-pass");
  });

  it("rejects after confirmation and shows expired/invalidation reasons after 409 refresh", async () => {
    let proposal = makeProposal();
    let approval = makeApproval();
    let rejectAttempts = 0;
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/scope") {
        return { body: makeScope(2) };
      }
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/scope/proposals") {
        return { body: { proposals: [proposal] } };
      }
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/approvals") {
        return { body: { approvals: [approval] } };
      }
      if (call.method === "POST" && call.path === "/auth/reauth") {
        return { body: { re_auth_token: "rea_once_1", expires_at: "2026-01-01T00:15:00Z" } };
      }
      if (
        call.method === "POST" &&
        call.path === "/api/v1/missions/mis_1/scope/proposals/prop_1/reject"
      ) {
        rejectAttempts += 1;
        proposal = makeProposal({ status: "EXPIRED" });
        approval = makeApproval({
          status: "EXPIRED",
          reason: "proposal expired: past expires_at",
        });
        return {
          status: 409,
          body: errorBody("STATE_CONFLICT", "proposal expired: scope_version drift or past expires_at"),
        };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<ScopePanel client={mock.client} missionId="mis_1" />);
    await screen.findByTestId("scope-version");

    fireEvent.click(screen.getByTestId("reject-proposal-prop_1"));
    fireEvent.change(screen.getByLabelText("Password Leader (step-up re-auth)"), {
      target: { value: "leader-pass" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Konfirmasi Reject" }));

    await waitFor(() => expect(rejectAttempts).toBe(1));
    expect(await screen.findByTestId("scope-error")).toHaveTextContent("Konflik state (409)");
    expect(await screen.findByTestId("proposal-status-prop_1")).toHaveTextContent("EXPIRED");
    expect(screen.getByTestId("proposal-reason-prop_1")).toHaveTextContent(
      "proposal expired: past expires_at",
    );
    expect(screen.queryByTestId("approve-proposal-prop_1")).not.toBeInTheDocument();
    expect(screen.queryByTestId("reject-proposal-prop_1")).not.toBeInTheDocument();
  });
});
