const CONFIGURED_API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

function isLoopback(hostname: string): boolean {
  return hostname === "localhost" || hostname === "127.0.0.1" || hostname === "::1";
}

function apiUrl(): string {
  if (typeof window === "undefined") return CONFIGURED_API_URL;
  const configured = new URL(CONFIGURED_API_URL, window.location.origin);
  if (!isLoopback(window.location.hostname) && isLoopback(configured.hostname)) {
    return `${window.location.origin}/api/v1`;
  }
  return CONFIGURED_API_URL;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly requestId?: string,
    readonly status?: number,
  ) {
    super(message);
  }
}

function csrfToken(): string | undefined {
  if (typeof document === "undefined") return undefined;
  const value = document.cookie
    .split("; ")
    .find((item) => item.startsWith("stockhub_csrf="))
    ?.split("=")[1];
  return value ? decodeURIComponent(value) : undefined;
}

let refreshPromise: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = fetch(`${apiUrl()}/auth/refresh`, {
      method: "POST",
      credentials: "include",
      cache: "no-store",
    })
      .then((response) => response.ok)
      .catch(() => false)
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

export async function api<T>(
  path: string,
  init: RequestInit = {},
  retryAfterRefresh = true,
): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  const binaryBody =
    typeof FormData !== "undefined" &&
    (init.body instanceof FormData || init.body instanceof Blob);
  if (init.body && !binaryBody && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = csrfToken();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  const response = await fetch(`${apiUrl()}${path}`, {
    ...init,
    headers,
    credentials: "include",
    cache: "no-store",
  });
  if (
    response.status === 401 &&
    retryAfterRefresh &&
    !["/auth/login", "/auth/refresh", "/auth/logout"].includes(path)
  ) {
    const refreshed = await refreshSession();
    if (refreshed) return api<T>(path, init, false);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => undefined);
    throw new ApiError(
      payload?.error?.message ?? "The request could not be completed.",
      payload?.error?.code ?? "REQUEST_FAILED",
      payload?.error?.request_id,
      response.status,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function websocketUrl(): string {
  if (typeof window === "undefined") return "";
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  if (configured) {
    const configuredUrl = new URL(configured, window.location.origin);
    if (isLoopback(window.location.hostname) || !isLoopback(configuredUrl.hostname)) {
      return configured;
    }
  }
  const websocket = new URL(apiUrl(), window.location.origin);
  websocket.protocol = websocket.protocol === "https:" ? "wss:" : "ws:";
  websocket.pathname = `${websocket.pathname}/realtime/ws`;
  return websocket.toString();
}
