import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, createApiClient } from "./client";
// RED: `./client` not implemented yet — this test is the reproducer.

type FetchFn = (url: string, init?: RequestInit) => Promise<Response>;
type MockFetch = import("vitest").Mock<FetchFn>;

function asMock(fetchMock: FetchFn): MockFetch {
  return fetchMock as unknown as MockFetch;
}

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

function headersOf(init?: RequestInit): Record<string, string> {
  return (init?.headers as Record<string, string>) ?? {};
}

describe("createApiClient", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("GET parses json and does not set Idempotency-Key", async () => {
    const fetchMock: FetchFn = vi.fn(async () => jsonResponse(200, { ok: true }));
    const client = createApiClient({ fetchImpl: fetchMock });
    const data = await client.get<{ ok: boolean }>("/missions");
    expect(data).toEqual({ ok: true });
    const [url, init] = asMock(fetchMock).mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/missions");
    expect(init.method).toBe("GET");
    expect(headersOf(init)["Idempotency-Key"]).toBeUndefined();
  });

  it("POST sets a uuidv4 Idempotency-Key", async () => {
    const fetchMock: FetchFn = vi.fn(async () => jsonResponse(201, { created: true }));
    const client = createApiClient({ fetchImpl: fetchMock });
    await client.post("/missions", { name: "m" });
    const [, init] = asMock(fetchMock).mock.calls[0] as [string, RequestInit];
    const key = headersOf(init)["Idempotency-Key"];
    expect(key).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i,
    );
    expect(init.method).toBe("POST");
  });

  it("PATCH and DELETE also carry Idempotency-Key", async () => {
    const fetchMock: FetchFn = vi.fn(async () => jsonResponse(200, {}));
    const client = createApiClient({ fetchImpl: fetchMock });
    await client.patch("/missions/x", {});
    await client.del("/missions/x");
    expect(headersOf((asMock(fetchMock).mock.calls[0] as [string, RequestInit])[1])["Idempotency-Key"]).toBeDefined();
    expect(headersOf((asMock(fetchMock).mock.calls[1] as [string, RequestInit])[1])["Idempotency-Key"]).toBeDefined();
  });

  it("throws ApiError carrying envelope fields on 4xx json error", async () => {
    const fetchMock: FetchFn = vi.fn(async () =>
      jsonResponse(403, {
        error: {
          code: "SCOPE_VIOLATION",
          message: "di luar scope",
          request_id: "req_1",
          retryable: false,
        },
      }),
    );
    const client = createApiClient({ fetchImpl: fetchMock });
    let caught: unknown;
    try {
      await client.post("/missions/x/abort", {});
    } catch (e) {
      caught = e;
    }
    expect(caught).toBeInstanceOf(ApiError);
    const err = caught as ApiError;
    expect(err.code).toBe("SCOPE_VIOLATION");
    expect(err.message).toBe("di luar scope");
    expect(err.requestId).toBe("req_1");
    expect(err.status).toBe(403);
  });

  it("throws ApiError INTERNAL_ERROR for non-json error bodies", async () => {
    const fetchMock: FetchFn = vi.fn(async () => new Response("boom", { status: 500 }));
    const client = createApiClient({ fetchImpl: fetchMock });
    let caught: unknown;
    try {
      await client.get("/missions");
    } catch (e) {
      caught = e;
    }
    expect(caught).toBeInstanceOf(ApiError);
    expect((caught as ApiError).code).toBe("INTERNAL_ERROR");
    expect((caught as ApiError).status).toBe(500);
  });

  it("falls back to global fetch when fetchImpl omitted", async () => {
    const globalMock = vi.fn(async () => jsonResponse(200, { n: 2 }));
    vi.stubGlobal("fetch", globalMock);
    const client = createApiClient();
    await client.get("/y");
    expect(globalMock).toHaveBeenCalled();
  });
});
