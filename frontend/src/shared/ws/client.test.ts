import { describe, expect, it, vi } from "vitest";

import type {
  EventFields,
  WsClientCommand,
  WsServerMessage,
} from "@/shared/contracts/generated";
import { createWsClient } from "./client";
import type { WsTransport } from "./transport";

/** Minimal fake transport: records sends, dispatches canned messages. */
function makeFakeTransport() {
  const sent: WsClientCommand[] = [];
  const messageHandlers: Array<(msg: WsServerMessage) => void> = [];
  const openHandlers: Array<() => void> = [];
  const closeHandlers: Array<(code: number) => void> = [];
  const transport: WsTransport = {
    send: (cmd) => {
      sent.push(cmd);
    },
    close: vi.fn(),
    onMessage: (h) => {
      messageHandlers.push(h);
      return () => {
        const i = messageHandlers.indexOf(h);
        if (i >= 0) messageHandlers.splice(i, 1);
      };
    },
    onOpen: (h) => {
      openHandlers.push(h);
      return () => {
        const i = openHandlers.indexOf(h);
        if (i >= 0) openHandlers.splice(i, 1);
      };
    },
    onClose: (h) => {
      closeHandlers.push(h);
      return () => {
        const i = closeHandlers.indexOf(h);
        if (i >= 0) closeHandlers.splice(i, 1);
      };
    },
    onError: () => () => {},
  };
  return {
    transport,
    emit: (msg: WsServerMessage) => messageHandlers.forEach((h) => h(msg)),
    open: () => openHandlers.forEach((h) => h()),
    close: (code: number) => closeHandlers.forEach((h) => h(code)),
    sent,
  };
}

function event(seq: number, type: EventFields["type"] = "mission.status_changed", overrides: Partial<EventFields> = {}): EventFields {
  return {
    event_id: `evt_${seq}`,
    mission_id: "mis_1",
    seq,
    type,
    version: 1,
    occurred_at: "2026-01-01T00:00:00Z",
    actor: { kind: "leader", id: "ldr_1" },
    causation_id: null,
    correlation_id: "corr_1",
    state_version: seq,
    payload: {},
    prev_event_hash: null,
    event_hash: `sha256:${seq}`,
    ...overrides,
  };
}

describe("createWsClient", () => {
  it("on open sends subscribe with since_seq and surfaces hello", () => {
    const fake = makeFakeTransport();
    const helloSeen: import("@/shared/contracts/generated").WsHelloMessage[] = [];
    const client = createWsClient(fake.transport, {
      missionId: "mis_1",
      sinceSeq: 100,
      onHello: (h) => {
        helloSeen.push(h);
      },
      onEvent: vi.fn(),
    });
    fake.open();
    const sub = fake.sent.find((c) => c.type === "subscribe") as
      | import("@/shared/contracts/generated").SubscribeCommand
      | undefined;
    expect(sub).toBeDefined();
    expect(sub?.since_seq).toBe(100);
    expect(sub?.request_id).toBeTruthy();
    fake.emit({ kind: "hello", last_seq_available: 150, state_version: 150, stream_epoch: "e1" });
    expect(helloSeen.at(-1)?.last_seq_available).toBe(150);
    client.dispose();
  });

  it("applies events to onEvent and tracks lastSeq", () => {
    const fake = makeFakeTransport();
    const onEvent = vi.fn();
    const client = createWsClient(fake.transport, {
      missionId: "mis_1",
      sinceSeq: 0,
      onHello: vi.fn(),
      onEvent,
    });
    fake.open();
    fake.emit({ kind: "event", ...event(1, "mission.created") });
    fake.emit({ kind: "event", ...event(2, "mission.status_changed") });
    expect(onEvent).toHaveBeenCalledTimes(2);
    expect(client.lastSeq).toBe(2);
    client.dispose();
  });

  it("deduplicates by event_id (duplicate skipped, seq not double-counted)", () => {
    const fake = makeFakeTransport();
    const onEvent = vi.fn();
    const client = createWsClient(fake.transport, {
      missionId: "mis_1",
      sinceSeq: 0,
      onHello: vi.fn(),
      onEvent,
    });
    fake.open();
    fake.emit({ kind: "event", ...event(1, "mission.created") });
    fake.emit({ kind: "event", ...event(1, "mission.created") }); // dup event_id
    expect(onEvent).toHaveBeenCalledTimes(1);
    expect(client.lastSeq).toBe(1);
    client.dispose();
  });

  it("signals onGap when seq jumps past lastSeq+1; gapped event not applied", () => {
    const fake = makeFakeTransport();
    const onEvent = vi.fn();
    const onGap = vi.fn();
    const client = createWsClient(fake.transport, {
      missionId: "mis_1",
      sinceSeq: 0,
      onHello: vi.fn(),
      onEvent,
      onGap,
    });
    fake.open();
    fake.emit({ kind: "event", ...event(1) });
    fake.emit({ kind: "event", ...event(5) }); // expected 2, got 5
    expect(onGap).toHaveBeenCalledTimes(1);
    expect(onGap).toHaveBeenCalledWith(1, 5);
    expect(onEvent).toHaveBeenCalledTimes(1);
    client.dispose();
  });

  it("on close (non-auth) triggers onReconnect with close code + lastSeq", () => {
    const fake = makeFakeTransport();
    const onReconnect = vi.fn();
    const client = createWsClient(fake.transport, {
      missionId: "mis_1",
      sinceSeq: 0,
      onHello: vi.fn(),
      onEvent: vi.fn(),
      onReconnect,
    });
    fake.open();
    // contiguous: 1, 2, 3 (sinceSeq 0, threshold 1)
    fake.emit({ kind: "event", ...event(1) });
    fake.emit({ kind: "event", ...event(2) });
    fake.emit({ kind: "event", ...event(3) });
    fake.close(1006);
    // after applying contiguous 1..3, lastSeq=3
    expect(client.lastSeq).toBe(3);
    expect(onReconnect).toHaveBeenCalledWith(1006, 3);
    client.dispose();
  });

  it("4403 close reported as onAuthError, not a reconnect", () => {
    const fake = makeFakeTransport();
    const onAuthError = vi.fn();
    const onReconnect = vi.fn();
    const client = createWsClient(fake.transport, {
      missionId: "mis_1",
      sinceSeq: 0,
      onHello: vi.fn(),
      onEvent: vi.fn(),
      onReconnect,
      onAuthError,
    });
    fake.open();
    fake.close(4403);
    expect(onAuthError).toHaveBeenCalledWith(4403);
    expect(onReconnect).not.toHaveBeenCalled();
    client.dispose();
  });

  it("connectionStatus: connecting -> live -> offline", () => {
    const fake = makeFakeTransport();
    const client = createWsClient(fake.transport, {
      missionId: "mis_1",
      sinceSeq: 0,
      onHello: vi.fn(),
      onEvent: vi.fn(),
    });
    expect(client.connectionStatus).toBe("connecting");
    fake.open();
    expect(client.connectionStatus).toBe("live");
    client.dispose();
    expect(client.connectionStatus).toBe("offline");
  });
});
