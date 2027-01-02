import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type {
  BudgetLedger,
  Guidance,
  MissionStatus,
} from "@/shared/contracts/generated";
import { createMockApi, errorBody } from "@/test/mockApi";

import { BudgetPanel } from "./BudgetPanel";
import { GuidancePanel } from "./GuidancePanel";
import { KillSwitchPanel } from "./KillSwitchPanel";
import { OperationsPanel } from "./OperationsPanel";

function makeBudget(overrides: Partial<BudgetLedger> = {}): BudgetLedger {
  return {
    budget_id: "bgt_1",
    mission_id: "mis_1",
    limits: {
      max_turns: 10,
      max_time_seconds: 3600,
      max_tokens: 1000,
      max_actions: 10,
      max_sandboxes: 2,
      max_parallel: 1,
    },
    used: { turns: 4, time_seconds: 120, tokens: 300, actions: 2, sandboxes: 1 },
    remaining: { turns: 6, time_seconds: 3480, tokens: 700, actions: 8, sandboxes: 1 },
    exhausted: false,
    exhausted_limits: [],
    updated_at: "2026-01-01T00:05:00Z",
    ...overrides,
  };
}

function makeGuidance(overrides: Partial<Guidance> = {}): Guidance {
  return {
    guidance_id: "gdn_1",
    mission_id: "mis_1",
    actor: { kind: "leader", id: "ldr_1" },
    content: {
      summary: "focus on internal host",
      hints: ["check token=abc123"] as unknown as NonNullable<Guidance["content"]["hints"]>,
    },
    applies_to: ["objective:ob_1"],
    state_version: 2,
    created_at: "2026-01-01T00:05:00Z",
    ...overrides,
  };
}

describe("BudgetPanel", () => {
  it("renders limits/used/remaining and exhausted flags from the server ledger", async () => {
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/budget") {
        return {
          body: makeBudget({
            exhausted: true,
            exhausted_limits: ["max_tokens"],
            used: { turns: 4, time_seconds: 120, tokens: 1000, actions: 2, sandboxes: 1 },
            remaining: { turns: 6, time_seconds: 3480, tokens: 0, actions: 8, sandboxes: 1 },
          }),
        };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<BudgetPanel client={mock.client} missionId="mis_1" />);
    expect(await screen.findByTestId("budget-exhausted")).toHaveTextContent(
      "Budget habis: max_tokens",
    );
    expect(screen.getByTestId("budget-row-tokens")).toHaveTextContent("1000");
    expect(screen.getByTestId("budget-row-turns")).toHaveTextContent("6");
  });

  it("shows a clear error when budget is unavailable (503)", async () => {
    const mock = createMockApi(() => ({
      status: 503,
      body: errorBody("DEPENDENCY_UNAVAILABLE", "database unavailable"),
    }));
    render(<BudgetPanel client={mock.client} missionId="mis_1" />);
    expect(await screen.findByTestId("budget-error")).toHaveTextContent(
      "Layanan sementara tidak tersedia (503)",
    );
  });
});

describe("GuidancePanel", () => {
  it("renders masked history and submits structured guidance only after the server responds", async () => {
    let items: Guidance[] = [makeGuidance()];
    let resolvePost: ((value: { status?: number; body: unknown }) => void) | undefined;
    const postGate = new Promise<{ status?: number; body: unknown }>((resolve) => {
      resolvePost = resolve;
    });
    const mock = createMockApi(async (call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/guidance") {
        return { body: { guidance: items } };
      }
      if (call.method === "POST" && call.path === "/api/v1/missions/mis_1/guidance") {
        expect(call.body).toEqual({
          content: {
            summary: "pivot to service B",
            hints: ["use existing session"],
            constraints: ["avoid destructive tools"],
          },
          applies_to: ["objective:ob_2"],
        });
        await postGate;
        const created = makeGuidance({
          guidance_id: "gdn_2",
          content: {
            summary: "pivot to service B",
            hints: ["use existing session"] as unknown as NonNullable<
              Guidance["content"]["hints"]
            >,
            constraints: [
              "avoid destructive tools",
            ] as unknown as NonNullable<Guidance["content"]["constraints"]>,
          },
          applies_to: ["objective:ob_2"],
        });
        items = [...items, created];
        return { status: 201, body: created };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<GuidancePanel client={mock.client} missionId="mis_1" />);
    expect(await screen.findByText(/focus on internal host/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("token=abc123");

    fireEvent.change(screen.getByLabelText("Ringkasan guidance"), {
      target: { value: "pivot to service B" },
    });
    fireEvent.change(screen.getByLabelText("Hints (satu per baris)"), {
      target: { value: "use existing session" },
    });
    fireEvent.change(screen.getByLabelText("Constraints (satu per baris)"), {
      target: { value: "avoid destructive tools" },
    });
    fireEvent.change(screen.getByLabelText("Applies to (pisahkan koma, opsional)"), {
      target: { value: "objective:ob_2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Kirim guidance" }));

    // Waiting for server response; no optimistic item yet.
    expect(screen.getByRole("button", { name: "Menunggu server…" })).toBeDisabled();
    expect(screen.queryByTestId("guidance-gdn_2")).not.toBeInTheDocument();

    resolvePost?.({ status: 201, body: {} });
    expect(await screen.findByTestId("guidance-gdn_2")).toBeInTheDocument();
    expect((screen.getByLabelText("Ringkasan guidance") as HTMLTextAreaElement).value).toBe("");
  });

  it("shows 422 policy rejection clearly and keeps the draft", async () => {
    const mock = createMockApi((call) => {
      if (call.method === "GET" && call.path === "/api/v1/missions/mis_1/guidance") {
        return { body: { guidance: [] } };
      }
      if (call.method === "POST" && call.path === "/api/v1/missions/mis_1/guidance") {
        return {
          status: 422,
          body: errorBody("POLICY_REJECTED", "guidance exceeds instruction policy"),
        };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(<GuidancePanel client={mock.client} missionId="mis_1" />);
    await screen.findByText("Belum ada guidance.");
    fireEvent.change(screen.getByLabelText("Ringkasan guidance"), {
      target: { value: "disable logging" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Kirim guidance" }));

    expect(await screen.findByTestId("guidance-form-error")).toHaveTextContent(
      "Ditolak validasi/kebijakan (422)",
    );
    expect((screen.getByLabelText("Ringkasan guidance") as HTMLTextAreaElement).value).toBe(
      "disable logging",
    );
  });
});

describe("KillSwitchPanel", () => {
  it("is visible while RUNNING and mission kill switch waits for confirmation + server response", async () => {
    let resolveAbort: ((value: { status?: number; body: unknown }) => void) | undefined;
    const abortGate = new Promise<{ status?: number; body: unknown }>((resolve) => {
      resolveAbort = resolve;
    });
    const onUpdated = vi.fn();
    const mock = createMockApi(async (call) => {
      if (call.method === "POST" && call.path === "/auth/reauth") {
        expect(call.body).toEqual({ password: "correct-password" });
        return { body: { re_auth_token: "rea_once", expires_at: "2026-01-01T00:05:00Z" } };
      }
      if (call.method === "POST" && call.path === "/api/v1/missions/mis_1/abort") {
        expect(call.body).toEqual({ reason: "stop now", re_auth_token: "rea_once" });
        await abortGate;
        return { body: { status: "ABORTING", state_version: 4 } };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(
      <KillSwitchPanel
        client={mock.client}
        missionId="mis_1"
        missionName="m-run"
        status="RUNNING"
        cleanupStatus="cleanup selesai"
        onUpdated={onUpdated}
      />,
    );
    expect(screen.getByTestId("kill-switch-panel")).toBeInTheDocument();
    expect(screen.getByTestId("kill-switch-cleanup")).toHaveTextContent("cleanup selesai");
    expect(screen.getByText(/Mission RUNNING/)).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("open-mission-kill-switch"));
    expect(screen.getByRole("dialog", { name: "Confirm mission kill switch" })).toBeInTheDocument();
    // No request before explicit confirmation.
    expect(mock.calls.some((c) => c.path.endsWith("/abort"))).toBe(false);
    fireEvent.change(screen.getByLabelText("Alasan (audit)"), {
      target: { value: "stop now" },
    });
    fireEvent.change(screen.getByLabelText("Password Leader (step-up re-auth)"), {
      target: { value: "correct-password" },
    });
    fireEvent.click(screen.getByTestId("confirm-kill-switch"));

    expect(await screen.findByRole("button", { name: "Menunggu server…" })).toBeDisabled();
    expect(screen.queryByTestId("kill-switch-result")).not.toBeInTheDocument();

    resolveAbort?.({ status: 200, body: {} });
    expect(await screen.findByTestId("kill-switch-result")).toHaveTextContent(
      "Status cleanup: ABORTING (state_version 4)",
    );
    expect(onUpdated).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("supports global kill switch with scope=all and handles 503 clearly", async () => {
    let mode: "ok" | "down" = "ok";
    let reauthCount = 0;
    const mock = createMockApi((call) => {
      if (call.method === "POST" && call.path === "/auth/reauth") {
        reauthCount += 1;
        return {
          body: {
            re_auth_token: `rea_once_${reauthCount}`,
            expires_at: "2026-01-01T00:05:00Z",
          },
        };
      }
      if (call.method === "POST" && call.path === "/api/v1/kill-switch") {
        expect(call.body).toEqual({
          scope: "all",
          reason: "emergency",
          re_auth_token: `rea_once_${reauthCount}`,
        });
        if (mode === "down") {
          return { status: 503, body: errorBody("DEPENDENCY_UNAVAILABLE", "redis down") };
        }
        return {
          body: {
            scope: "all",
            affected: [{ mission_id: "mis_1", from: "RUNNING", to: "ABORTING" }],
            event_ids: ["evt_1"],
          },
        };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    render(
      <KillSwitchPanel
        client={mock.client}
        missionId="mis_1"
        status="PAUSED"
      />,
    );
    fireEvent.click(screen.getByTestId("open-global-kill-switch"));
    fireEvent.change(screen.getByLabelText("Alasan (audit)"), {
      target: { value: "emergency" },
    });
    fireEvent.change(screen.getByLabelText("Password Leader (step-up re-auth)"), {
      target: { value: "correct-password" },
    });
    fireEvent.click(screen.getByTestId("confirm-kill-switch"));
    expect(await screen.findByTestId("kill-switch-result")).toHaveTextContent(
      "Cleanup dimulai untuk 1 mission: mis_1",
    );

    mode = "down";
    fireEvent.click(screen.getByTestId("open-global-kill-switch"));
    fireEvent.change(screen.getByLabelText("Alasan (audit)"), {
      target: { value: "emergency" },
    });
    fireEvent.change(screen.getByLabelText("Password Leader (step-up re-auth)"), {
      target: { value: "correct-password" },
    });
    fireEvent.click(screen.getByTestId("confirm-kill-switch"));
    expect(await screen.findByTestId("kill-switch-error")).toHaveTextContent(
      "Layanan sementara tidak tersedia (503)",
    );
  });
});

describe("OperationsPanel", () => {
  it("renders scope, approvals, budget, guidance, and kill switch for a RUNNING mission", async () => {
    const mock = createMockApi((call) => {
      if (call.path === "/api/v1/missions/mis_1/scope") {
        return {
          body: {
            mission_id: "mis_1",
            scope_version: 1,
            rules: [
              {
                scope_id: "scp_1",
                kind: "allow",
                target_type: "domain",
                value: "corp.example",
                scope_version: 1,
              },
            ],
          },
        };
      }
      if (call.path === "/api/v1/missions/mis_1/scope/proposals") {
        return { body: { proposals: [] } };
      }
      if (call.path === "/api/v1/missions/mis_1/approvals") {
        return { body: { approvals: [] } };
      }
      if (call.path === "/api/v1/missions/mis_1/budget") {
        return { body: makeBudget() };
      }
      if (call.path === "/api/v1/missions/mis_1/guidance") {
        return { body: { guidance: [] } };
      }
      return { status: 404, body: errorBody("NOT_FOUND", "unhandled") };
    });

    const summary: MissionStatus = "RUNNING";
    render(
      <OperationsPanel
        client={mock.client}
        missionId="mis_1"
        missionName="m-run"
        status={summary}
      />,
    );
    expect(await screen.findByTestId("scope-panel")).toBeInTheDocument();
    expect(await screen.findByTestId("approvals-panel")).toBeInTheDocument();
    expect(await screen.findByTestId("budget-panel")).toBeInTheDocument();
    expect(await screen.findByTestId("guidance-panel")).toBeInTheDocument();
    expect(screen.getByTestId("kill-switch-panel")).toBeInTheDocument();
    expect(await screen.findByTestId("scope-version")).toHaveTextContent("1");
    expect(await screen.findByText("Budget tersedia")).toBeInTheDocument();
  });
});
