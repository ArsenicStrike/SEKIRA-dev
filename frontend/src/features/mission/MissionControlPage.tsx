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

import { createApiClient, ApiError, type ApiClient } from "@/shared/api/client";
import { formatApiError } from "@/shared/api/errors";
import { requestReauth } from "@/features/approvals/api";
import { useStore } from "@/shared/store/useStore";
import { createWsClient } from "@/shared/ws/client";
import { createNativeTransport } from "@/shared/ws/transport";
import type { EventFields, MissionStatus, MissionStatusChangedPayload } from "@/shared/contracts/generated";

import { MissionCreateForm } from "./MissionCreateForm";
import { EventTimeline } from "./EventTimeline";
import { StopReasonBanner } from "./StopReasonBanner";
import { PauseAbortModal } from "./PauseAbortModal";
import { OperationsPanel } from "@/features/operations/OperationsPanel";
import {
  abortMission,
  getMissionState,
  listMissions,
  pauseMission,
  startMission,
  validateMission,
} from "./api";

const defaultClient = createApiClient();

export function MissionControlPage({ client: injectedClient }: { client?: ApiClient } = {}) {
  const client = injectedClient ?? defaultClient;
  const { missionId } = useParams();
  const store = useStore();
  const [snapshot, setSnapshot] = useState(() => store.getState());
  const [modal, setModal] = useState<"pause" | "abort" | null>(null);
  const [cleanupNote, setCleanupNote] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [abortError, setAbortError] = useState<string | null>(null);
  const [aborting, setAborting] = useState(false);
  const wsRef = useRef<ReturnType<typeof createWsClient> | null>(null);

  useEffect(() => store.subscribe((s) => setSnapshot(s)), [store]);

  const missionIdRef = missionId;

  // REST snapshot on mount / when navigating to a mission
  useEffect(() => {
    if (!missionIdRef) return;
    getMissionState(client, missionIdRef)
      .then((snap) => store.getState().applySnapshot(snap))
      .catch(() => {
        // 404 on a created-but-unloaded mission; list will surface it
      });
    listMissions(client)
      .then((res) => res.items.forEach((m) => store.getState().upsertMission(m)))
      .catch(() => {
        // offline / not logged in — empty list is the truthful state
      });
  }, [missionIdRef, store, client]);

  const applyEvent = useCallback(
    (ev: EventFields) => {
      store.getState().applyEvent(ev);
      // kill_switch.activated → surface cleanup status
      if (ev.type === "kill_switch.activated") {
        const scope = (ev.payload as { scope?: unknown }).scope;
        setCleanupNote(`kill switch aktif (${scope ?? "mission"}); cleanup selesai`);
      }
    },
    [store],
  );

  // gap → snapshot resync (frontend.md §4). The ws client SKIPS onEvent for
  // gapped frames and fires onGap instead, so resync lives here, not in
  // applyEvent.
  const resyncFromSnapshot = useCallback(() => {
    if (!missionIdRef) return;
    getMissionState(client, missionIdRef)
      .then((snap) => store.getState().applySnapshot(snap))
      .catch(() => {
        // snapshot unavailable — next resync attempt will retry
      });
  }, [missionIdRef, store, client]);

  // live WS stream for the current mission. On reconnect we re-instantiate
  // transport + client from the CURRENT lastSeq (replay since_seq, §3.4).
  // `reconnectRef` breaks the recursion without a lint-disable: it is
  // assigned during render (ref write is a documented exception) and read
  // only inside the socket close event.
  const reconnect = useCallback(() => {
    if (!missionIdRef) return;
    wsRef.current?.dispose();
    const transport = createNativeTransport(
      `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/v1/missions/${missionIdRef}`,
    );
    const ws = createWsClient(transport, {
      missionId: missionIdRef,
      sinceSeq: store.getState().lastSeq,
      onHello: () => store.getState().setConnectionStatus("live"),
      onEvent: applyEvent,
      onGap: resyncFromSnapshot,
      onReconnect: () => {
        store.getState().setConnectionStatus("connecting");
        // ponytail: immediate resubscribe from current store lastSeq;
        // upgrade path = exponential backoff if reconnect storms matter.
        reconnectRef.current();
      },
      onAuthError: () => store.getState().setConnectionStatus("offline"),
    });
    wsRef.current = ws;
    store.getState().setConnectionStatus("connecting");
  }, [missionIdRef, applyEvent, resyncFromSnapshot, store]);

  const reconnectRef = useRef<() => void>(reconnect);
  // ponytail: ref-escape for recursive reconnect; upgrade path = backoff hook.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/immutability -- ref-escape, ponytail
    reconnectRef.current = reconnect;
    reconnect();
    return () => {
      wsRef.current?.dispose();
      wsRef.current = null;
      store.getState().setConnectionStatus("offline");
    };
  }, [reconnect, store]);

  const summary = missionId ? snapshot.missions[missionId] : undefined;
  const status: MissionStatus = summary?.status ?? "DRAFT";

  const eventOrder = Object.values(snapshot.events)
    .filter((e) => !missionId || e.mission_id === missionId)
    .sort((a, b) => a.seq - b.seq)
    .map((e) => e.event_id);

  // stop-reason scoped to THIS mission, highest seq wins (not insertion order)
  const lastStatusReason = Object.values(snapshot.events)
    .filter((e) => e.type === "mission.status_changed" && (!missionId || e.mission_id === missionId))
    .sort((a, b) => b.seq - a.seq)[0];
  const statusReason: string | null = lastStatusReason
    ? ((lastStatusReason.payload as unknown as MissionStatusChangedPayload).reason ?? null)
    : null;

  function showError(e: unknown) {
    if (e instanceof ApiError) {
      setActionError(`${e.code}: ${e.message}${e.requestId ? ` (request ${e.requestId})` : ""}`);
    } else {
      setActionError("Aksi gagal. Coba lagi.");
    }
  }

  async function handleStart() {
    if (!missionIdRef) return;
    setActionError(null);
    try {
      if (status === "DRAFT") {
        // committing validate: DRAFT → SCOPED + commit event (api.md §2)
        const vres = await validateMission(client, missionIdRef, {});
        if (!vres.valid) {
          setActionError(
            vres.errors.map((e) => `${e.code}: ${e.message}`).join("; ") ||
              "Validasi gagal tanpa detail",
          );
          return;
        }
      }
      await startMission(client, missionIdRef);
      const snap = await getMissionState(client, missionIdRef);
      store.getState().applySnapshot(snap);
    } catch (e) {
      showError(e);
    }
  }

  async function handlePause() {
    if (!missionIdRef) return;
    setActionError(null);
    try {
      await pauseMission(client, missionIdRef);
      setModal(null);
    } catch (e) {
      showError(e);
    }
  }

  async function handleAbort(password?: string) {
    if (!missionIdRef) return;
    setActionError(null);
    setAbortError(null);
    if (!password || password.trim().length === 0) {
      setAbortError("Password Leader diperlukan untuk step-up re-auth.");
      return;
    }
    setAborting(true);
    try {
      const reauth = await requestReauth(client, password);
      await abortMission(client, missionIdRef, "leader abort", reauth.re_auth_token);
      const snap = await getMissionState(client, missionIdRef);
      store.getState().applySnapshot(snap);
      setModal(null);
      // cleanup status also arrives live via kill_switch.activated event
    } catch (e) {
      const message = formatApiError(e);
      setAbortError(message);
      setActionError(message);
    } finally {
      setAborting(false);
    }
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
              onClick={() => {
                setAbortError(null);
                setModal("abort");
              }}
              style={{ background: "var(--sekira-status-danger)", color: "var(--sekira-light-1)" }}
            >
              Abort
            </button>
          </div>
        )}
        {(status === "DRAFT" || status === "SCOPED") && (
          <button
            type="button"
            onClick={handleStart}
            style={{
              marginLeft: "auto",
              background: "var(--sekira-status-success)",
              color: "var(--sekira-dark-1)",
            }}
          >
            {status === "DRAFT" ? "Validate + Start" : "Start"}
          </button>
        )}
      </header>

      <StopReasonBanner status={status} reason={statusReason} />

      {missionId && (
        <OperationsPanel
          client={client}
          missionId={missionId}
          missionName={summary?.name}
          status={status}
          cleanupStatus={cleanupNote}
          onUpdated={resyncFromSnapshot}
        />
      )}

      {actionError && (
        <p role="alert" data-testid="action-error" style={{ color: "var(--sekira-status-danger)" }}>
          {actionError}
        </p>
      )}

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
          onAbort={(password) => void handleAbort(password)}
          onClose={() => {
            if (aborting) return;
            setAbortError(null);
            setModal(null);
          }}
          busy={aborting}
          error={abortError}
        >
          {cleanupNote && (
            <p style={{ color: "var(--sekira-status-info)" }}>{cleanupNote}</p>
          )}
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
