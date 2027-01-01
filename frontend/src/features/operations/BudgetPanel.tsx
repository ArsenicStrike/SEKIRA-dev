/**
 * Budget panel (frontend.md §5.9): limits vs used/remaining from the
 * server-side budget ledger (GET /missions/{id}/budget).
 */
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "@/shared/api/client";
import { formatApiError } from "@/shared/api/errors";
import type { BudgetLedger } from "@/shared/contracts/generated";

import { getBudget } from "./api";

interface Props {
  client: ApiClient;
  missionId: string;
  refreshKey?: number;
}

const ROWS = [
  { key: "turns", limit: "max_turns", label: "Turns" },
  { key: "time_seconds", limit: "max_time_seconds", label: "Waktu (detik)" },
  { key: "tokens", limit: "max_tokens", label: "Token" },
  { key: "actions", limit: "max_actions", label: "Aksi" },
  { key: "sandboxes", limit: "max_sandboxes", label: "Sandbox" },
] as const;

export function BudgetPanel({ client, missionId, refreshKey = 0 }: Props) {
  const [ledger, setLedger] = useState<BudgetLedger | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setLedger(await getBudget(client, missionId));
      setError(null);
    } catch (e) {
      setError(formatApiError(e));
    } finally {
      setLoading(false);
    }
  }, [client, missionId]);

  useEffect(() => {
    void Promise.resolve().then(() => load());
  }, [load, refreshKey]);

  return (
    <section aria-label="Budget" data-testid="budget-panel" style={{ display: "grid", gap: "0.4rem" }}>
      <h3 style={{ color: "var(--sekira-light-1)" }}>Budget</h3>
      {loading && !ledger && (
        <p role="status" style={{ color: "var(--sekira-light-4)" }}>
          Memuat budget…
        </p>
      )}
      {error && (
        <p role="alert" data-testid="budget-error" style={{ color: "var(--sekira-status-danger)" }}>
          {error}
        </p>
      )}
      {ledger && (
        <>
          <p
            data-testid="budget-exhausted"
            role={ledger.exhausted ? "alert" : "status"}
            style={{
              color: ledger.exhausted
                ? "var(--sekira-status-danger)"
                : "var(--sekira-status-success)",
            }}
          >
            {ledger.exhausted
              ? `Budget habis: ${ledger.exhausted_limits.join(", ")}`
              : "Budget tersedia"}
          </p>
          <table style={{ borderCollapse: "collapse", color: "var(--sekira-light-2)" }}>
            <thead>
              <tr style={{ textAlign: "left", borderBottom: "1px solid var(--sekira-dark-3)" }}>
                <th style={{ padding: "0.2rem 0.5rem" }}>Sumber daya</th>
                <th style={{ padding: "0.2rem 0.5rem" }}>Terpakai</th>
                <th style={{ padding: "0.2rem 0.5rem" }}>Batas</th>
                <th style={{ padding: "0.2rem 0.5rem" }}>Sisa</th>
              </tr>
            </thead>
            <tbody>
              {ROWS.map((row) => (
                <tr key={row.key} data-testid={`budget-row-${row.key}`}>
                  <td style={{ padding: "0.2rem 0.5rem" }}>{row.label}</td>
                  <td style={{ padding: "0.2rem 0.5rem" }}>{ledger.used[row.key]}</td>
                  <td style={{ padding: "0.2rem 0.5rem" }}>{ledger.limits[row.limit]}</td>
                  <td style={{ padding: "0.2rem 0.5rem" }}>{ledger.remaining[row.key]}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p style={{ color: "var(--sekira-light-4)", fontSize: "0.8rem" }}>
            max_parallel: {ledger.limits.max_parallel} · updated {ledger.updated_at}
          </p>
        </>
      )}
    </section>
  );
}
