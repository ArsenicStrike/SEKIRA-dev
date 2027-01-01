/**
 * WebSocket client for the mission event stream.
 *
 * Mirrors the server `WsGateway` protocol (backend/sekira/app/ws.py,
 * api.md §3):
 *   connect -> subscribe {since_seq} -> replay -> live -> (gap -> snapshot)
 *
 * The client is stateless w.r.t. transport: it receives a `WsTransport`
 * (see `./transport`). The zustand store (Task 3) subscribes to
 * `onEvent`/`onGap`/`onReconnect` to keep entities + `lastSeq` normalized.
 *
 * No reconnect-with-backoff loop here — the client reports close events;
 * the caller (a hook in Task 3) owns re-instantiation. This keeps the
 * unit-testable core pure and makes backoff a UI concern.
 *
 * ponytail: gap threshold is a single int (`GAP_THRESHOLD`); upgrade path
 * = adaptive backoff / adaptive threshold if reconnect storms become an issue.
 */

import type {
  EventFields,
  WsClientCommand,
  WsServerMessage,
} from "@/shared/contracts/generated";
import type { WsTransport } from "./transport";

const GAP_THRESHOLD = 1; // seq must be exactly lastSeq+1; anything else = gap

export type ConnectionStatus = "offline" | "connecting" | "live";

export interface WsClientCallbacks {
  onHello?: (msg: import("@/shared/contracts/generated").WsHelloMessage) => void;
  onEvent?: (ev: EventFields) => void;
  /** Fired when an event arrives with seq > lastSeq + GAP_THRESHOLD. */
  onGap?: (lastSeq: number, receivedSeq: number) => void;
  /** Fired on transport close (non-auth). Code + lastSeq for resubscribe. */
  onReconnect?: (closeCode: number, lastSeq: number) => void;
  /** Fired on close code 4403 (mission/credential mismatch). */
  onAuthError?: (closeCode: number) => void;
}

export interface WsClientOptions extends WsClientCallbacks {
  missionId: string;
  /** Replay from this seq on (subscribe.since_seq). 0 = from start. */
  sinceSeq: number;
}

export interface WsClient {
  readonly connectionStatus: ConnectionStatus;
  /** Highest event seq applied (dedup-aware). */
  readonly lastSeq: number;
  /** Send a client command (ping, session.input, approval.decision...). */
  send(cmd: WsClientCommand): void;
  /** Close the socket and stop all handlers. */
  dispose(): void;
}

export function createWsClient(transport: WsTransport, opts: WsClientOptions): WsClient {
  let status: ConnectionStatus = "connecting";
  let lastSeq = opts.sinceSeq;
  const seenEventIds = new Set<string>();
  let disposed = false;

  const subUnsub = transport.onMessage((msg: WsServerMessage) => {
    if (disposed) return;
    switch (msg.kind) {
      case "hello":
        opts.onHello?.(msg);
        break;
      case "event":
        // dedup by event_id (frontend.md §4)
        if (seenEventIds.has(msg.event_id)) return;
        seenEventIds.add(msg.event_id);
        // gap detection: seq must be exactly lastSeq+1
        if (msg.seq > lastSeq + GAP_THRESHOLD) {
          opts.onGap?.(lastSeq, msg.seq);
          // do NOT apply gapped event; caller fetches snapshot
          return;
        }
        lastSeq = msg.seq;
        opts.onEvent?.(msg);
        break;
      case "error":
        // request-scoped error envelope; surface to caller via onEvent?
        // ponytail: treat as no-op here; upgrade path = onError callback.
        break;
    }
  });

  const openUnsub = transport.onOpen(() => {
    if (disposed) return;
    status = "live";
    transport.send({
      type: "subscribe",
      request_id: crypto.randomUUID(),
      since_seq: lastSeq,
    });
  });

  const closeUnsub = transport.onClose((code: number) => {
    if (disposed) return;
    status = "offline";
    if (code === 4403) {
      opts.onAuthError?.(code);
    } else {
      opts.onReconnect?.(code, lastSeq);
    }
  });

  return {
    get connectionStatus() {
      return status;
    },
    get lastSeq() {
      return lastSeq;
    },
    send: (cmd: WsClientCommand) => transport.send(cmd),
    dispose: () => {
      disposed = true;
      status = "offline";
      subUnsub();
      openUnsub();
      closeUnsub();
      transport.close();
    },
  };
}
