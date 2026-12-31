/**
 * Mission create + validate form (issue #30 AC: create → validate → start).
 *
 * All state is controlled; submit → createMission → onCreated(mission_id).
 * "Validate" → validateMission(dry_run) → errors rendered inline. No
 * optimistic decision state: the server response drives the next step.
 */
import { useState } from "react";

import type { ApiClient } from "@/shared/api/client";
import type { MissionCreateRequest } from "@/shared/contracts/generated";

import { createMission, validateMission } from "./api";

interface Props {
  client: ApiClient;
  /** Called with the new mission_id after a successful create. */
  onCreated?: (missionId: string) => void;
  /** When set, the form also offers a dry-run Validate button against this id. */
  validateTargetId?: string;
  onValidate?: () => void;
}

const DEFAULT: MissionCreateRequest = {
  name: "",
  objective: {
    title: "",
    exit_condition: { kind: "fact", predicate: "", args: [] },
  },
  scope: [],
  roe: {
    authorization_statement: "",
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
  attack_version: "v20",
};

export function MissionCreateForm({ client, onCreated, validateTargetId, onValidate }: Props) {
  const [form, setForm] = useState<MissionCreateRequest>(DEFAULT);
  const [errors, setErrors] = useState<{ code: string; message: string }[]>([]);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const mission = await createMission(client, form);
      onCreated?.(mission.mission_id);
    } finally {
      setBusy(false);
    }
  }

  async function handleValidate() {
    if (!validateTargetId) return;
    setBusy(true);
    try {
      const res = await validateMission(client, validateTargetId, { dry_run: true });
      setErrors(res.errors);
      onValidate?.();
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      style={{ display: "flex", flexDirection: "column", gap: "0.75rem", maxWidth: "36rem" }}
    >
      <div>
        <label htmlFor="m-name">Mission name</label>
        <input
          id="m-name"
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          style={{ width: "100%", marginTop: "0.25rem" }}
        />
      </div>

      <fieldset style={{ border: "1px solid var(--sekira-dark-3)" }}>
        <legend>Objective</legend>
        <label htmlFor="o-title">Objective title</label>
        <input
          id="o-title"
          value={form.objective.title}
          onChange={(e) =>
            setForm({ ...form, objective: { ...form.objective, title: e.target.value } })
          }
        />
        <label htmlFor="o-pred">
          Predicate
          <span style={{ color: "var(--sekira-light-4)" }}> (exit_condition.fact)</span>
        </label>
        <input
          id="o-pred"
          value={(form.objective.exit_condition as { predicate?: string }).predicate ?? ""}
          onChange={(e) =>
            setForm({
              ...form,
              objective: {
                ...form.objective,
                exit_condition: {
                  kind: "fact",
                  predicate: e.target.value,
                  args: [],
                },
              },
            })
          }
        />
      </fieldset>

      <fieldset style={{ border: "1px solid var(--sekira-dark-3)" }}>
        <legend>Scope</legend>
        <label htmlFor="s-val">Target value</label>
        <input
          id="s-val"
          placeholder="example.corp"
          onChange={(e) =>
            setForm({
              ...form,
              scope: [{ kind: "allow", target_type: "domain", value: e.target.value }],
            })
          }
        />
      </fieldset>

      <fieldset style={{ border: "1px solid var(--sekira-dark-3)" }}>
        <legend>Rules of Engagement</legend>
        <label htmlFor="r-auth">Authorization</label>
        <input
          id="r-auth"
          value={form.roe.authorization_statement}
          onChange={(e) => setForm({ ...form, roe: { ...form.roe, authorization_statement: e.target.value } })}
        />
      </fieldset>

      <fieldset style={{ border: "1px solid var(--sekira-dark-3)" }}>
        <legend>Budget</legend>
        <label htmlFor="b-turns">Max turns</label>
        <input
          id="b-turns"
          type="number"
          value={String(form.budget.max_turns)}
          onChange={(e) =>
            setForm({ ...form, budget: { ...form.budget, max_turns: Number(e.target.value) } })
          }
        />
      </fieldset>

      <div>
        <label htmlFor="f-profile">Profile</label>
        <select
          id="f-profile"
          value={form.profile}
          onChange={(e) =>
            setForm({
              ...form,
              profile: e.target.value as MissionCreateRequest["profile"],
            })
          }
        >
          <option value="stealth">stealth</option>
          <option value="coverage">coverage</option>
          <option value="speed">speed</option>
        </select>
      </div>

      <div>
        <label htmlFor="f-attack">ATT&CK version</label>
        <input
          id="f-attack"
          value={form.attack_version}
          onChange={(e) => setForm({ ...form, attack_version: e.target.value })}
        />
      </div>

      {errors.length > 0 && (
        <ul role="alert" style={{ color: "var(--sekira-status-danger)" }}>
          {errors.map((e) => (
            <li key={e.code}>
              {e.code}: {e.message}
            </li>
          ))}
        </ul>
      )}

      <div style={{ display: "flex", gap: "0.5rem" }}>
        <button type="submit" disabled={busy} style={{ background: "var(--sekira-red-1)" }}>
          Create mission
        </button>
        {validateTargetId && (
          <button
            type="button"
            onClick={handleValidate}
            disabled={busy}
            style={{ background: "var(--sekira-dark-3)" }}
          >
            Validate
          </button>
        )}
      </div>
    </form>
  );
}
