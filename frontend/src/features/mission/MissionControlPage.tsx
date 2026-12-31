/**
 * Mission Control — header (status, budget, pause/abort) + live event
 * timeline + stop-reason banner (frontend.md §5.1, issue #30).
 *
 * ponytail: minimal shell wired to the store; the full create/validate/
 * start/live-events/pause/abort implementation lands in PR 2 (#30).
 */
import { useEffect, useState } from "react";

import { useStore } from "@/shared/store/useStore";

export default function MissionControlPage() {
  const store = useStore();
  const [snapshot, setSnapshot] = useState(() => store.getState());

  useEffect(() => store.subscribe((s) => setSnapshot(s)), [store]);

  return (
    <section aria-label="Mission Control" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <h1 style={{ color: "var(--sekira-light-1)" }}>Mission Control</h1>
      <p style={{ color: "var(--sekira-light-3)" }}>Connection: {snapshot.connectionStatus}</p>
      <p style={{ color: "var(--sekira-light-4)" }}>
        Layar lengkap (create/validate/start/live events/pause/abort) datang di PR berikutnya.
      </p>
    </section>
  );
}
