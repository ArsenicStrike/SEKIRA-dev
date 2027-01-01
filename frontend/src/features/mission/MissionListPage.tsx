/**
 * Mission List — loads summaries via REST, renders a table + "New Mission"
 * entry. No direct fetch in the component (AGENTS.md §2): uses the shared
 * api client + normalized store.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { createApiClient } from "@/shared/api/client";
import { useStore } from "@/shared/store/useStore";
import type { MissionSummary } from "@/shared/contracts/generated";

import { listMissions } from "./api";

const client = createApiClient();

export function MissionListPage() {
  const store = useStore();
  const [snapshot, setSnapshot] = useState(() => store.getState());
  const [loading, setLoading] = useState(true);

  useEffect(() => store.subscribe((s) => setSnapshot(s)), [store]);

  useEffect(() => {
    listMissions(client)
      .then((res) => res.items.forEach((m) => store.getState().upsertMission(m)))
      .finally(() => setLoading(false));
  }, [store]);

  const list: MissionSummary[] = Object.values(snapshot.missions).sort(
    (a, b) => b.last_event_seq - a.last_event_seq,
  );

  return (
    <section aria-label="Missions" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div style={{ display: "flex", alignItems: "center", gap: "1rem" }}>
        <h1 style={{ color: "var(--sekira-light-1)" }}>Missions</h1>
        <Link
          to="/missions/new"
          style={{ marginLeft: "auto", color: "var(--sekira-red-1)", textDecoration: "underline" }}
        >
          New Mission
        </Link>
      </div>

      {loading ? (
        <p role="status" style={{ color: "var(--sekira-light-4)" }}>
          Loading missions…
        </p>
      ) : list.length === 0 ? (
        <p style={{ color: "var(--sekira-light-3)" }}>
          Belum ada mission. Buat yang pertama lewat "New Mission".
        </p>
      ) : (
        <table
          style={{ width: "100%", borderCollapse: "collapse", color: "var(--sekira-light-2)" }}
        >
          <thead>
            <tr style={{ borderBottom: "1px solid var(--sekira-dark-3)", textAlign: "left" }}>
              <th style={{ padding: "0.4rem 0.6rem" }}>Nama</th>
              <th style={{ padding: "0.4rem 0.6rem" }}>Status</th>
              <th style={{ padding: "0.4rem 0.6rem" }}>Updated</th>
            </tr>
          </thead>
          <tbody>
            {list.map((m) => (
              <tr key={m.mission_id} style={{ borderBottom: "1px solid var(--sekira-dark-4)" }}>
                <td style={{ padding: "0.4rem 0.6rem" }}>
                  <Link to={`/missions/${m.mission_id}`} style={{ color: "var(--sekira-red-2)" }}>
                    {m.name}
                  </Link>
                </td>
                <td style={{ padding: "0.4rem 0.6rem" }}>{m.status}</td>
                <td style={{ padding: "0.4rem 0.6rem", color: "var(--sekira-light-4)" }}>
                  {new Date(m.updated_at).toLocaleString()}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
