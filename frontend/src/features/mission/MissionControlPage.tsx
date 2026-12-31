/**
 * Mission Control screen (frontend.md §5.1, issue #30):
 *   - list/create → validate → start
 *   - header: status, budget, pause/abort with confirm modal
 *   - live event timeline from the normalized store (no reload)
 *   - stop-reason banner for STUCK / WAITING_APPROVAL / PAUSED
 *
 * All state comes from the store (REST snapshot or WS event) — no
 * optimistic mission decisions (frontend.md §3 "Truthful").
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";

import { createApiClient } from "@/shared/api/client";
import { useStore } from "@/shared/store/useStore";
import { createWsClient } from "@/shared/ws/client";
import { createNativeTransport } from "@/shared/ws/transport";
import type { EventFields, MissionStatus, MissionStatusChangedPayload } from "@/shared/contracts/generated";

import { MissionCreateForm } from "./MissionCreateForm";
import { EventTimeline } from "./EventTimeline";
import { StopReasonBanner } from "./StopReasonBanner";
import { PauseAbortModal } from "./PauseAbortModal";
import {
  abortMission,
  getMissionState,
  listMissions,
  pauseMission,
  startMission,
  validateMission,
} from "./api";

const client = createApiClient();

export function MissionControlPage() {
  const { missionId } = useParams();
  const store = useStore();
  const [snapshot, setSnapshot] = useState(() => store.getState());
  const [modal, setModal] = useState<"pause" | "abort" | null>(null);
  const [cleanupNote, setCleanupNote] = useState<string | null>(null);
  const wsRef = useRef<ReturnType<typeof createWsClient> | null>(null);

  useEffect(() => store.subscribe((s) => setSnapshot(s)), [store]);

  const missionIdRef = missionId;

  // REST snapshot on mount / when navigating to a mission
  useEffect(() => {
    if (!missionIdRef) return;
    getMissionState(client, missionIdRef)
      .then((snap) => {
        store.getState().applySnapshot(snap);
      })
      .catch(() => {
        // 404 on a created-but-unloaded mission; list will surface it
      });
    listMissions(client)
      .then((res) => res.items.forEach((m) => store.getState().upsertMission(m)))
      .catch(() => {
        // offline / not logged in — empty list is the truthful state
      });
  }, [missionIdRef, store]);

  const applyEvent = useCallback(
    (ev: EventFields) => {
      if (store.getState().needsSnapshot(ev)) {
        // gap: resync via snapshot, then resume (frontend.md §4)
        if (missionIdRef) {
          getMissionState(client, missionIdRef).then((snap) =>
            store.getState().applySnapshot(snap),
          );
        }
        return;
      }
      store.getState().applyEvent(ev);
      // kill_switch.activated → surface cleanup status in the modal
      if (ev.type === "kill_switch.activated") {
        setCleanupNote(`kill switch aktif (${(ev.payload as Record<string, unknown>).scope ?? "mission"}); cleanup selesai`);
      }
    },
    [store, missionIdRef],
  );

  // live WS stream for the current mission
  useEffect(() => {
    if (!missionIdRef) return;
    const transport = createNativeTransport(
      `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/v1/missions/${missionIdRef}`,
    );
    const ws = createWsClient(transport, {
      missionId: missionIdRef,
      sinceSeq: store.getState().lastSeq,
      onHello: () => store.getState().setConnectionStatus("live"),
      onEvent: applyEvent,
      onReconnect: (_code, lastSeq) => {
        store.getState().setConnectionStatus("connecting");
        // ponytail: immediate resubscribe; upgrade path = exponential
        // backoff if reconnect storms become an issue.
        void lastSeq;
      },
      onAuthError: () => store.getState().setConnectionStatus("offline"),
    });
    wsRef.current = ws;
    store.getState().setConnectionStatus("connecting");
    return () => {
      ws.dispose();
      wsRef.current = null;
    };
  }, [missionIdRef, applyEvent, store]);

  const summary = missionId ? snapshot.missions[missionId] : undefined;
  const status: MissionStatus = summary?.status ?? "DRAFT";

  const eventOrder = Object.values(snapshot.events)
    .filter((e) => !missionId || e.mission_id === missionId)
    .sort((a, b) => a.seq - b.seq)
    .map((e) => e.event_id);

  const lastStatusReason = Object.values(snapshot.events)
    .filter((e) => e.type === "mission.status_changed")
    .at(-1);
  const statusReason: string | null =
    lastStatusReason ? ((lastStatusReason.payload as unknown as MissionStatusChangedPayload).reason ?? null) : null;

  async function handleStart() {
    if (!missionIdRef) return;
    await validateMission(client, missionIdRef, { dry_run: true });
    await startMission(client, missionIdRef);
    const snap = await getMissionState(client, missionIdRef);
    store.getState().applySnapshot(snap);
  }

  async function handlePause() {
    if (!missionIdRef) return;
    await pauseMission(client, missionIdRef);
    setModal(null);
  }

  async function handleAbort() {
    if (!missionIdRef) return;
    await abortMission(client, missionIdRef);
    setModal(null);
    // cleanupNote is set by the kill_switch.activated event
  }

  return (
    <section
      aria-label="Mission Control"
      style={{ display: "flex", flexDirection: "column", gap: "1rem" }}
    >
      <header style={{ display: "flex", alignItems: "center", gap: "1rem" }}>
        <h1 style={{ color: "var(--sekira-light-1)" }}>
          {summary ? summary.name : missionId ?? "Missions"}
        </h1>
        <span
          role="status"
          aria-label={`Status: ${status}`}
          style={{
            color:
              status === "RUNNING"
                ? "var(--sekira-status-success)"
                : status === "ABORTING" || status === "ABORTED"
                  ? "var(--sekira-status-danger)"
                  : "var(--sekira-status-caution)",
            fontSize: "0.9rem",
          }}
        >
          {status}
        </span>
        {summary && (
          <span style={{ color: "var(--sekira-light-4)", fontSize: "0.85rem" }}>
            budget v{summary.state_version}
          </span>
        )}
        {(status === "RUNNING" || status === "PAUSED" || status === "STUCK") && (
          <div style={{ marginLeft: "auto", display: "flex", gap: "0.5rem" }}>
            <button
              type="button"
              onClick={() => setModal("pause")}
              style={{ background: "var(--sekira-status-caution)", color: "var(--sekira-dark-1)" }}
            >
              Pause
            </button>
            <button
              type="button"
              onClick={() => setModal("abort")}
              style={{ background: "var(--sekira-status-danger)", color: "white" }}
            >
              Abort
            </button>
          </div>
        )}
        {(status === "DRAFT" || status === "SCOPED") && (
          <button
            type="button"
            onClick={handleStart}
            style={{ marginLeft: "auto", background: "var(--sekira-status-success)", color: "var(--sekira-dark-1)" }}
          >
            Validate + Start
          </button>
        )}
      </header>

      <StopReasonBanner status={status} reason={statusReason} />

      {status === "DRAFT" && !missionId && (
        <MissionCreateForm client={client} onCreated={() => void 0} />
      )}

      <StopNote note={cleanupNote} />

      <h2 style={{ color: "var(--sekira-light-2)" }}>Event timeline</h2>
      <EventTimeline events={snapshot.events} order={eventOrder} />

      {modal === "pause" && (
        <PauseAbortModal
          action="pause"
          missionName={summary?.name ?? missionIdRef ?? ""}
          onPause={handlePause}
          onClose={() => setModal(null)}
        />
      )}
      {modal === "abort" && (
        <PauseAbortModal
          action="abort"
          missionName={summary?.name ?? missionIdRef ?? ""}
          onAbort={handleAbort}
          onClose={() => setModal(null)}
        >
          {cleanupNote && <p style={{ color: "var(--sekira-status-info)" }}>{cleanupNote}</p>}
        </PauseAbortModal>
      )}
    </section>
  );
}

function StopNote({ note }: { note: string | null }) {
  if (!note) return null;
  return (
    <p role="status" data-testid="cleanup-status" style={{ color: "var(--sekira-status-info)" }}>
      {note}
    </p>
  );
}
