const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export const TOKEN_KEY = "mact_access_token";

export const AUTH_TOKEN_CHANGED_EVENT = "mact:auth-token-changed";
export const AUTH_EXPIRED_EVENT = "mact:auth-expired";

function dispatchAuthEvent(name: string, detail?: unknown) {
  if (typeof window !== "undefined") {
    window.dispatchEvent(
      detail === undefined ? new Event(name) : new CustomEvent(name, { detail })
    );
  }
}

export interface AuthExpiredDetail {
  token: string | null;
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return sessionStorage.getItem(TOKEN_KEY) ?? localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string, rememberMe = true) {
  localStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(TOKEN_KEY);
  (rememberMe ? localStorage : sessionStorage).setItem(TOKEN_KEY, token);
  dispatchAuthEvent(AUTH_TOKEN_CHANGED_EVENT);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(TOKEN_KEY);
  dispatchAuthEvent(AUTH_TOKEN_CHANGED_EVENT);
}

/**
 * Thrown by apiFetch on any non-2xx response. `message` is always a
 * human-readable string (safe to render directly, e.g. via
 * `catch (e: any) { setError(e.message) }`), even when the backend's
 * `detail` was a structured object rather than a plain string (e.g.
 * self_conflict.py's 409 responses, which include an `eligible_approvers`
 * list) -- the full original `detail` value (string OR object) is also
 * kept on `.detail` for callers that want more than just the message.
 */
export class ApiError extends Error {
  detail: unknown;
  // True when fetch itself rejected, so there is no status or body to
  // inspect: the request may still have reached the server.
  transport: boolean;
  status?: number;
  constructor(message: string, detail?: unknown, transport = false, status?: number) {
    super(message);
    this.name = "ApiError";
    this.detail = detail;
    this.transport = transport;
    this.status = status;
  }
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = body.detail;
    let message: string;
    if (typeof detail === "string" && detail) {
      message = detail;
    } else if (detail && typeof detail === "object" && typeof (detail as any).message === "string") {
      // e.g. self_conflict.py's { error, message, eligible_approvers, ... }
      message = (detail as any).message;
    } else {
      message = `Request failed with status ${res.status}`;
    }
    throw new ApiError(message, detail, false, res.status);
  }
  if (res.status === 204) return undefined as unknown as T;
  return res.json();
}

/**
 * Shared fetch wrapper: attaches the Authorization header when a token is
 * present, sets Content-Type for JSON bodies, and never caches (all our
 * data is mutable and small-scale, so freshness matters more than speed).
 */
export async function apiFetch<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    searchParams?: Record<string, string | undefined>;
    headers?: Record<string, string>;
  } = {}
): Promise<T> {
  const url = new URL(`${API_URL}${path}`);
  if (options.searchParams) {
    for (const [key, value] of Object.entries(options.searchParams)) {
      if (value !== undefined) url.searchParams.set(key, value);
    }
  }

  const token = getToken();
  const headers: Record<string, string> = { ...options.headers };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(url.toString(), {
      method: options.method || "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      cache: "no-store",
    });
  } catch {
    // A rejected fetch (offline, TLS failure, or a serverless error response
    // that CORS never exposed) has no status or body to relay. The browser
    // text "Failed to fetch" tells an officer nothing and reads as if the
    // save definitely failed, so say what can actually be checked.
    throw new ApiError(
      "Could not reach the server. Check your connection and reload the page — if you were saving, reload before retrying so you do not create a duplicate.",
      undefined,
      true
    );
  }
  try {
    return await handle<T>(res);
  } catch (error) {
    if (
      res.status === 401 &&
      token &&
      error instanceof ApiError &&
      error.message === "Could not validate credentials"
    ) {
      dispatchAuthEvent(AUTH_EXPIRED_EVENT, { token } satisfies AuthExpiredDetail);
    }
    throw error;
  }
}

/**
 * Fetch a binary resource (e.g. a member profile photo, which the API only
 * serves to authenticated callers) and hand back an object URL for it.
 * Returns null for any failure -- missing photo, no permission, offline --
 * so every avatar can treat the picture as an enhancement and fall back to
 * its monogram without error handling at each call site. The caller owns
 * the returned URL and must revoke it when the image is unmounted.
 */
export async function apiFetchBlobUrl(path: string): Promise<string | null> {
  const token = getToken();
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  try {
    const res = await fetch(`${API_URL}${path}`, { headers, cache: "no-store" });
    if (!res.ok) return null;
    const blob = await res.blob();
    if (typeof URL.createObjectURL !== "function") return null;
    return URL.createObjectURL(blob);
  } catch {
    return null;
  }
}
