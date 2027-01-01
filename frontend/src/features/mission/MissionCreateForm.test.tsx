import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createApiClient } from "@/shared/api/client";
import type {
  MissionCreateRequest,
  MissionStateResponse,
} from "@/shared/contracts/generated";

import { MissionCreateForm } from "./MissionCreateForm";

function setup(responses: Record<string, unknown>) {
  const calls: Array<{ method: string; path: string; body?: unknown }> = [];
  const fetchImpl = (async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({
      method,
      path,
      body: init?.body ? JSON.parse(init.body as string) : undefined,
    });
    const key = `${method} ${path}`;
    const res = responses[key];
    return new Response(JSON.stringify(res ?? {}), { status: res ? 200 : 404 });
  }) as unknown as typeof fetch;
  const client = createApiClient({ fetchImpl });
  return { client, calls };
}

describe("MissionCreateForm", () => {
  it("submits a full MissionCreateRequest and reports the new mission_id", async () => {
    const state: MissionStateResponse = {
      mission_id: "mis_new",
      status: "DRAFT",
      state_version: 1,
      scope_version: 1,
      last_seq: 0,
      mission: {
        type: "Mission",
        schema_version: 1,
        mission_id: "mis_new",
        name: "m1",
        description: null,
        labels: {},
        status: "DRAFT",
        state_version: 1,
        scope_version: 1,
        objective: {
          objective_id: "ob_1",
          title: "capture",
          description: null,
          exit_condition: { kind: "fact", predicate: "flag == true", args: [] },
          status: "ACTIVE",
          evidence_refs: [],
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
        scope: [],
        roe: {
          authorization_statement: "a",
          environment: "cyber_range",
          approval_classes: [],
          destructive_allowed: false,
          data_policy: { redaction: "standard", retention_days: 30 },
        },
        budget: {
          max_turns: 10,
          max_time_seconds: 3600,
          max_tokens: 1000,
          max_actions: 10,
          max_sandboxes: 1,
          max_parallel: 1,
        },
        profile: "stealth",
        seed: 1,
        attack_version: "v20",
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
        last_event_seq: 0,
      },
    };
    const { client, calls } = setup({ "POST /api/v1/missions": state });
    const onCreated = vi.fn();

    render(<MissionCreateForm client={client} onCreated={onCreated} />);

    fireEvent.change(screen.getByLabelText(/Mission name/i), { target: { value: "m1" } });
    fireEvent.change(screen.getByLabelText(/Objective title/i), { target: { value: "capture the flag" } });
    fireEvent.change(screen.getByLabelText(/^Predicate/i), { target: { value: "flag == true" } });
    fireEvent.change(screen.getByLabelText(/Target value/i), { target: { value: "example.corp" } });
    fireEvent.change(screen.getByLabelText(/Authorization/i), { target: { value: "authorized copy" } });
    fireEvent.change(screen.getByLabelText(/Max turns/i), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText(/Profile/i), { target: { value: "stealth" } });
    fireEvent.change(screen.getByLabelText(/ATT&CK version/i), { target: { value: "v20" } });

    fireEvent.click(screen.getByRole("button", { name: /Create mission/i }));

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith("mis_new"));
    const body = calls[0]?.body as MissionCreateRequest;
    expect(body.name).toBe("m1");
    expect((body.objective as { title?: string }).title).toBe("capture the flag");
    expect(body.profile).toBe("stealth");
    expect(body.attack_version).toBe("v20");
    expect(Array.isArray(body.scope)).toBe(true);
  });

  it("shows validation errors from a failed dry-run validate", async () => {
    const validate = {
      mission_id: "mis_1",
      valid: false,
      dry_run: true,
      errors: [{ code: "SCOPE_EMPTY", message: "minimal 1 scope rule" }],
      mission: { mission_id: "mis_1", status: "DRAFT" },
      state_version: 1,
    };
    const { client } = setup({ "POST /api/v1/missions/mis_1/validate": validate });
    const onValidate = vi.fn();

    render(<MissionCreateForm client={client} validateTargetId="mis_1" onValidate={onValidate} />);
    fireEvent.click(screen.getByRole("button", { name: /Validate/i }));

    await waitFor(() => expect(onValidate).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole("alert")).toHaveTextContent(/minimal 1 scope rule/i);
  });
});
