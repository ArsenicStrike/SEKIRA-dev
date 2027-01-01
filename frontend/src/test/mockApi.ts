import { createApiClient, type ApiClient } from "@/shared/api/client";

export interface RecordedCall {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: Record<string, unknown> | undefined;
}

export interface MockResult {
  status?: number;
  body: unknown;
}

export type MockHandler = (call: RecordedCall) => MockResult | Promise<MockResult>;

export interface MockApi {
  client: ApiClient;
  calls: RecordedCall[];
}

export function createMockApi(handler: MockHandler): MockApi {
  const calls: RecordedCall[] = [];
  const fetchImpl = async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const headers = (init?.headers as Record<string, string> | undefined) ?? {};
    const rawBody = typeof init?.body === "string" ? init.body : undefined;
    const call: RecordedCall = {
      method,
      path,
      headers,
      body: rawBody ? (JSON.parse(rawBody) as Record<string, unknown>) : undefined,
    };
    calls.push(call);
    const result = await handler(call);
    return new Response(JSON.stringify(result.body), {
      status: result.status ?? 200,
      headers: { "content-type": "application/json" },
    });
  };
  return { client: createApiClient({ fetchImpl }), calls };
}

export function errorBody(code: string, message: string, requestId = "req_test") {
  return {
    error: { code, message, request_id: requestId, retryable: false },
  };
}
