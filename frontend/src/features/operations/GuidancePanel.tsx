/**
 * Guidance panel (issue #35): shows recorded Leader guidance and submits
 * structured guidance. Guidance is context only and never bypasses verifier
 * or scope; the form waits for the server response.
 */
import { useCallback, useEffect, useState, type FormEvent } from "react";

import type { ApiClient } from "@/shared/api/client";
import { formatApiError, maskSensitive } from "@/shared/api/errors";
import type {
  Guidance,
  GuidanceContent,
  GuidanceCreateRequest,
} from "@/shared/contracts/generated";

import { listGuidance, recordGuidance } from "./api";

interface Props {
  client: ApiClient;
  missionId: string;
  refreshKey?: number;
  onUpdated?: () => void;
}

function lines(value: string): string[] {
  return value
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
}

function csv(value: string): string[] {
  return value
    .split(",")
    .map((part) => part.trim())
    .filter((part) => part.length > 0);
}

export function GuidancePanel({ client, missionId, refreshKey = 0, onUpdated }: Props) {
  const [items, setItems] = useState<Guidance[]>([]);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [summary, setSummary] = useState("");
  const [hints, setHints] = useState("");
  const [constraints, setConstraints] = useState("");
  const [appliesTo, setAppliesTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await listGuidance(client, missionId);
      setItems(res.guidance);
      setListError(null);
    } catch (e) {
      setListError(formatApiError(e));
    } finally {
      setLoading(false);
    }
  }, [client, missionId]);

  useEffect(() => {
    void Promise.resolve().then(() => load());
  }, [load, refreshKey]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!summary.trim()) {
      setFormError("Ringkasan guidance wajib diisi.");
      return;
    }
    setBusy(true);
    setFormError(null);
    try {
      const hintList = lines(hints);
      const constraintList = lines(constraints);
      const content = {
        summary: summary.trim(),
        ...(hintList.length > 0
          ? { hints: hintList as unknown as GuidanceContent["hints"] }
          : {}),
        ...(constraintList.length > 0
          ? { constraints: constraintList as unknown as GuidanceContent["constraints"] }
          : {}),
      } as GuidanceContent;
      const applies = csv(appliesTo);
      const body = {
        content,
        ...(applies.length > 0
          ? { applies_to: applies as unknown as GuidanceCreateRequest["applies_to"] }
          : {}),
      } as GuidanceCreateRequest;
      await recordGuidance(client, missionId, body);
      setSummary("");
      setHints("");
      setConstraints("");
      setAppliesTo("");
      await load();
      onUpdated?.();
    } catch (error) {
      setFormError(formatApiError(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-label="Guidance"
      data-testid="guidance-panel"
      style={{ display: "grid", gap: "0.5rem" }}
    >
      <h3 style={{ color: "var(--sekira-light-1)" }}>Guidance</h3>
      <p style={{ color: "var(--sekira-light-4)", fontSize: "0.85rem" }}>
        Guidance hanya konteks untuk Leader/planner — tidak melewati verifier atau scope.
      </p>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        aria-label="Record guidance"
        style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}
      >
        <label htmlFor="guidance-summary">Ringkasan guidance</label>
        <textarea
          id="guidance-summary"
          value={summary}
          onChange={(e) => setSummary(e.target.value)}
          rows={2}
          maxLength={2000}
          disabled={busy}
        />
        <label htmlFor="guidance-hints">Hints (satu per baris)</label>
        <textarea
          id="guidance-hints"
          value={hints}
          onChange={(e) => setHints(e.target.value)}
          rows={2}
          disabled={busy}
        />
        <label htmlFor="guidance-constraints">Constraints (satu per baris)</label>
        <textarea
          id="guidance-constraints"
          value={constraints}
          onChange={(e) => setConstraints(e.target.value)}
          rows={2}
          disabled={busy}
        />
        <label htmlFor="guidance-applies">Applies to (pisahkan koma, opsional)</label>
        <input
          id="guidance-applies"
          value={appliesTo}
          onChange={(e) => setAppliesTo(e.target.value)}
          placeholder="objective:ob_1"
          disabled={busy}
        />
        {formError && (
          <p
            role="alert"
            data-testid="guidance-form-error"
            style={{ color: "var(--sekira-status-danger)" }}
          >
            {formError}
          </p>
        )}
        <button
          type="submit"
          disabled={busy || !summary.trim()}
          style={{ background: "var(--sekira-red-1)", color: "var(--sekira-light-1)" }}
        >
          {busy ? "Menunggu server…" : "Kirim guidance"}
        </button>
      </form>

      <h4 style={{ color: "var(--sekira-light-2)" }}>Riwayat guidance</h4>
      {loading && items.length === 0 && (
        <p role="status" style={{ color: "var(--sekira-light-4)" }}>
          Memuat guidance…
        </p>
      )}
      {listError && (
        <p
          role="alert"
          data-testid="guidance-list-error"
          style={{ color: "var(--sekira-status-danger)" }}
        >
          {listError}
        </p>
      )}
      {!loading && items.length === 0 && !listError && (
        <p style={{ color: "var(--sekira-light-4)" }}>Belum ada guidance.</p>
      )}
      <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: "0.35rem" }}>
        {items.map((item) => (
          <li
            key={item.guidance_id}
            data-testid={`guidance-${item.guidance_id}`}
            style={{
              border: "1px solid var(--sekira-dark-3)",
              padding: "0.5rem",
              color: "var(--sekira-light-2)",
              fontSize: "0.9rem",
            }}
          >
            <div>
              <strong>{maskSensitive(item.content.summary)}</strong>{" "}
              <span style={{ color: "var(--sekira-light-4)" }}>
                · {item.actor.kind}/{maskSensitive(item.actor.id)} · {item.created_at}
              </span>
            </div>
            {item.content.hints?.length ? (
              <div>Hints: {item.content.hints.map((h) => maskSensitive(h)).join("; ")}</div>
            ) : null}
            {item.content.constraints?.length ? (
              <div>
                Constraints: {item.content.constraints.map((c) => maskSensitive(c)).join("; ")}
              </div>
            ) : null}
            {item.applies_to.length > 0 && (
              <div style={{ color: "var(--sekira-light-4)" }}>
                Applies to: {item.applies_to.join(", ")}
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
