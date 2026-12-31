/**
 * WebSocket transport seam.
 *
 * Real transport wraps `globalThis.WebSocket`; tests inject a fake that
 * mirrors the server `WsGateway` protocol (backend/sekira/app/ws.py):
 *   connect -> hello {last_seq_available, state_version, stream_epoch}
 *   -> subscribe {since_seq} -> replay events -> live events
 *   -> close 4403 on mission/credential mismatch.
 *
 * ponytail: only a narrow send/close/event surface needed by the client;
 * upgrade path = full WS polyfill if we ever target non-browser runtimes.
 */

import type {
  WsClientCommand,
  WsServerMessage,
} from "@/shared/contracts/generated";

export interface WsTransport {
  /** Send a client command (JSON-serializable `WsClientCommand`). */
  send(cmd: WsClientCommand): void;
  /** Close the underlying socket. */
  close(): void;
  /** Subscribe to server messages. Returns an unsubscribe function. */
  onMessage(handler: (msg: WsServerMessage) => void): () => void;
  /** Subscribe to connection lifecycle. */
  onOpen(handler: () => void): () => void;
  onClose(handler: (code: number) => void): () => void;
  onError(handler: (err: unknown) => void): () => void;
}

export function createNativeTransport(url: string): WsTransport {
  const ws = new WebSocket(url);
  let textMessageHandler: ((msg: WsServerMessage) => void) | null = null;
  let openHandler: (() => void) | null = null;
  let closeHandler: ((code: number) => void) | null = null;
  let errorHandler: ((err: unknown) => void) | null = null;

  ws.onmessage = (ev: MessageEvent) => {
    if (!textMessageHandler) return;
    try {
      textMessageHandler(JSON.parse(ev.data as string) as WsServerMessage);
    } catch {
      // malformed frame; drop (server protocol guarantees JSON)
    }
  };
  ws.onopen = () => openHandler?.();
  ws.onclose = (ev: CloseEvent) => closeHandler?.(ev.code);
  ws.onerror = (ev: Event) => errorHandler?.(ev);

  return {
    send: (cmd: WsClientCommand) => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify(cmd));
      }
    },
    close: () => ws.close(),
    onMessage: (h) => {
      textMessageHandler = h;
      return () => {
        textMessageHandler = null;
      };
    },
    onOpen: (h) => {
      openHandler = h;
      return () => {
        openHandler = null;
      };
    },
    onClose: (h) => {
      closeHandler = h;
      return () => {
        closeHandler = null;
      };
    },
    onError: (h) => {
      errorHandler = h;
      return () => {
        errorHandler = null;
      };
    },
  };
}
