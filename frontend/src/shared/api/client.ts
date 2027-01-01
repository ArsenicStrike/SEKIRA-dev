/**
 * REST client shared by all features.
 *
 * - No feature/component may call `fetch` directly (AGENTS.md §2, frontend.md §3).
 * - Mutations (POST/PATCH/DELETE) carry a `Idempotency-Key` (api.md §1).
 * - Same-origin cookie auth: no token in URL (frontend.md §6).
 * - Non-2xx responses are parsed as the `ErrorEnvelope` (errors.py / api.md §5)
 *   and re-thrown as `ApiError`.
 */

import type { ErrorEnvelope } from "@/shared/contracts/generated";

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly requestId: string;
  readonly retryable: boolean;
  readonly details: Record<string, unknown> | undefined;

  constructor(opts: {
    code: string;
    status: number;
    message: string;
    requestId?: string;
    retryable?: boolean;
    details?: Record<string, unknown>;
  }) {
    super(opts.message);
    this.name = "ApiError";
    this.code = opts.code;
    this.status = opts.status;
    this.requestId = opts.requestId ?? "";
    this.retryable = opts.retryable ?? false;
    this.details = opts.details ?? undefined;
  }
}

export type FetchImpl = (url: string, init?: RequestInit) => Promise<Response>;

export interface ApiClientOptions {
  /** Injectable for tests; defaults to `globalThis.fetch`. */
  fetchImpl?: FetchImpl;
  /** Base URL prefix; default empty (same-origin, Vite proxy handles it). */
  baseUrl?: string;
  /** Extra headers merged into every request (e.g. `X-CSRF-Token`). */
  headers?: Record<string, string>;
}

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function uuidv4(): string {
  // ponytail: crypto.randomUUID covers all modern browsers + jsdom test env;
  // upgrade path = polyfill if we ever target legacy browsers.
  return crypto.randomUUID();
}

async function parseErrorEnvelope(res: Response): Promise<ApiError> {
  const text = await res.text();
  let err: ErrorEnvelope["error"] | undefined;
  try {
    err = (JSON.parse(text) as ErrorEnvelope).error;
  } catch {
    err = undefined;
  }
  return new ApiError({
    code: err ? err.code : "INTERNAL_ERROR",
    status: res.status,
    message: err ? err.message : text.slice(0, 200) || `HTTP ${res.status}`,
    requestId: err?.request_id ?? "",
    retryable: err?.retryable ?? false,
    ...(err?.details ? { details: err.details } : {}),
  });
}


export interface ApiClient {
  get<T>(path: string, init?: RequestInit): Promise<T>;
  post<T>(path: string, body?: unknown, init?: RequestInit): Promise<T>;
  patch<T>(path: string, body?: unknown, init?: RequestInit): Promise<T>;
  del<T>(path: string, init?: RequestInit): Promise<T>;
}

export function createApiClient(opts: ApiClientOptions = {}): ApiClient {
  const fetchImpl: FetchImpl = opts.fetchImpl ?? ((url, init) => fetch(url, init));
  const baseUrl = opts.baseUrl ?? "";

  async function request<T>(method: string, path: string, body?: unknown, init?: RequestInit): Promise<T> {
    const headers: Record<string, string> = {
      ...opts.headers,
      ...(init?.headers as Record<string, string> | undefined),
    };
    if (MUTATING_METHODS.has(method)) {
      headers["Idempotency-Key"] = uuidv4();
      // Cookie-authenticated mutations require the CSRF double-submit header
      // (api.md §1, security). Bearer automation calls may omit it; the server
      // only enforces it when a session cookie is present.
      if (!headers["X-CSRF-Token"] && typeof document !== "undefined") {
        const csrf = document.cookie
          .split(";")
          .map((part) => part.trim())
          .find((part) => part.startsWith("sekira_csrf="));
        if (csrf) headers["X-CSRF-Token"] = decodeURIComponent(csrf.slice("sekira_csrf=".length));
      }
    }
    const payload = body === undefined ? undefined : JSON.stringify(body);
    if (payload !== undefined && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const res = await fetchImpl(baseUrl + path, {
      ...init,
      method,
      headers,
      credentials: init?.credentials ?? "same-origin",
      ...(payload !== undefined ? { body: payload } : {}),
    });
    if (!res.ok) {
      throw await parseErrorEnvelope(res);
    }
    const text = await res.text();
    return (text ? (JSON.parse(text) as T) : (undefined as T));
  }

  return {
    get: <T>(path: string, init?: RequestInit) => request<T>("GET", path, undefined, init),
    post: <T>(path: string, body?: unknown, init?: RequestInit) => request<T>("POST", path, body, init),
    patch: <T>(path: string, body?: unknown, init?: RequestInit) => request<T>("PATCH", path, body, init),
    del: <T>(path: string, init?: RequestInit) => request<T>("DELETE", path, undefined, init),
  };
}
