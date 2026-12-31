/**
 * Normalized zustand store — the single source of truth for client state.
 *
 * Per frontend.md §4: entities stored by ID, events applied in seq order,
 * duplicates ignored by event_id, gap → snapshot resync. No component may
 * hold mission-decision state locally (no optimistic mission decisions).
 */

import { createStore } from "zustand";
import type { StoreApi } from "zustand/vanilla";

import type {
  EventFields,
  MissionStateResponse,
  MissionSummary,
} from "@/shared/contracts/generated";
import type { ConnectionStatus } from "@/shared/ws/client";

export interface EventStoreState {
  /** Normalized mission summaries by mission_id. */
  missions: Record<string, MissionSummary>;
  /** Events by event_id (dedup key). */
  events: Record<string, EventFields>;
  /** Highest contiguous event seq applied. */
  lastSeq: number;
  /** Live connection status (drives TopBar indicator). */
  connectionStatus: ConnectionStatus;

  applyEvent: (ev: EventFields) => void;
  applySnapshot: (snap: MissionStateResponse) => void;
  upsertMission: (m: MissionSummary) => void;
  setConnectionStatus: (s: ConnectionStatus) => void;
  /** True if `ev.seq > lastSeq + 1` (gap — caller must snapshot-resync). */
  needsSnapshot: (ev: EventFields) => boolean;
  /** Clear everything (route unmount / mission switch). */
  reset: () => void;
}

/**
 * Factory so tests get isolated instances; the module-level `useStore()`
 * below returns a shared singleton for the app.
 *
 * ponytail: single flat store for all slices; upgrade path = per-feature
 * slices + shared connection slice when the store outgrows mission scope.
 */
export function createEventStore(): StoreApi<EventStoreState> {
  return createStore<EventStoreState>((set, get) => ({
    missions: {},
    events: {},
    lastSeq: 0,
    connectionStatus: "offline",
    applyEvent: (ev) =>
      set((s) => {
        // dedup safety net (primary dedup is in ws/client): a re-sent
        // event_id must not mutate state or regress lastSeq.
        if (ev.event_id in s.events) return {};
        return {
          events: { ...s.events, [ev.event_id]: ev },
          lastSeq: Math.max(s.lastSeq, ev.seq),
        };
      }),
    applySnapshot: (snap) => {
      // ponytail: derive a MissionSummary from the full Mission; upgrade
      // path = richer projection when list/detail fields diverge.
      const summary: MissionSummary = {
        mission_id: snap.mission.mission_id,
        name: snap.mission.name,
        objective_title: snap.mission.objective.title,
        status: snap.status,
        state_version: snap.state_version,
        scope_version: snap.scope_version,
        profile: snap.mission.profile,
        attack_version: snap.mission.attack_version,
        created_at: snap.mission.created_at,
        updated_at: snap.mission.updated_at,
        last_event_seq: snap.last_seq,
      };
      set((s) => ({
        events: {},
        lastSeq: snap.last_seq,
        missions: { ...s.missions, [snap.mission.mission_id]: summary },
      }));
    },
    upsertMission: (m) =>
      set((s) => ({ missions: { ...s.missions, [m.mission_id]: m } })),
    setConnectionStatus: (cs) => set({ connectionStatus: cs }),
    needsSnapshot: (ev) => ev.seq > get().lastSeq + 1,
    reset: () =>
      set({
        missions: {},
        events: {},
        lastSeq: 0,
        connectionStatus: "offline",
      }),
  }));
}

let singleton: StoreApi<EventStoreState> | undefined;

/** Module-level store instance shared across the app. */
export function useStore(): StoreApi<EventStoreState> {
  if (!singleton) singleton = createEventStore();
  return singleton;
}

/** Test helper: drop the singleton so the next `useStore()` is fresh. */
export function resetForTests(): void {
  singleton = undefined;
}
