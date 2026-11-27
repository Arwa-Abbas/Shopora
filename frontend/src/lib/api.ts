/**
 * The one place the browser talks to the Shopora API.
 *
 * Holds the signed session (a bearer token the server issued at login), attaches it to every
 * request, and turns failures into an `ApiError` carrying the server's own message. A 401
 * on a request that carried a token means the session expired or was revoked, so it is cleared
 * everywhere at once rather than left to fail silently on the next click.
 */

export const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const SESSION_KEY = "shopora-session-v1";
const SESSION_EVENT = "shopora:session";

export type SessionUser = {
  id: string;
  email: string;
  display_name: string | null;
  first_name?: string | null;
  last_name?: string | null;
  created_at?: string | null;
};
type StoredSession = { token: string; user: SessionUser; expiresAt: number };

export class ApiError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function readSession(): StoredSession | null {
  if (typeof window === "undefined") return null;
  try {
    const stored = JSON.parse(window.localStorage.getItem(SESSION_KEY) ?? "null") as StoredSession | null;
    if (!stored?.token || !stored.user?.id) return null;
    if (Date.now() >= stored.expiresAt) {
      window.localStorage.removeItem(SESSION_KEY);
      return null;
    }
    return stored;
  } catch {
    return null;
  }
}

function announce() {
  window.dispatchEvent(new Event(SESSION_EVENT));
}

export function saveSession(token: string, user: SessionUser, expiresInSeconds: number) {
  const session: StoredSession = { token, user, expiresAt: Date.now() + expiresInSeconds * 1000 };
  window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  announce();
}

export function clearSession() {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(SESSION_KEY);
  announce();
}

/** Call `listener` whenever the signed-in user changes (this tab or another). */
export function subscribeSession(listener: () => void): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key === SESSION_KEY) listener();
  };
  window.addEventListener(SESSION_EVENT, listener);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(SESSION_EVENT, listener);
    window.removeEventListener("storage", onStorage);
  };
}

/** FastAPI sends `detail` as text, or as a list of validation problems. */
function messageFrom(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string } | undefined;
    if (first?.msg) return first.msg.replace(/^Value error, /, "");
  }
  return fallback;
}

export async function apiFetch<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const session = readSession();
  const headers = new Headers(init.headers);
  if (session) headers.set("Authorization", `Bearer ${session.token}`);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }

  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, { ...init, headers, body, cache: "no-store" });
  } catch {
    throw new ApiError(`Could not reach the Shopora service at ${apiBase}.`, 0);
  }

  if (!response.ok) {
    let parsed: unknown = null;
    try {
      parsed = await response.json();
    } catch {
      /* Non-JSON error body: fall back to the status text. */
    }
    if (response.status === 401 && session) {
      clearSession();
      throw new ApiError("Your session has expired. Sign in again.", 401);
    }
    throw new ApiError(messageFrom(parsed, `The service returned ${response.status}.`), response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
