/**
 * Reactive hook over the vanilla zustand store's connectionStatus.
 * ponytail: single-field hook; upgrade path = generic selector hook
 * (`useStoreState(selector)`) when more fields become reactive.
 */
import { useSyncExternalStore } from "react";

import { useStore } from "./useStore";
import type { ConnectionStatus } from "@/shared/ws/client";

export function useConnectionStatus(): ConnectionStatus {
  const store = useStore();
  return useSyncExternalStore(
    store.subscribe,
    () => store.getState().connectionStatus,
    () => "offline" as const,
  );
}
