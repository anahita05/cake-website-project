const RAW_BASE_URL =
  (import.meta as unknown as { env?: Record<string, string | undefined> }).env
    ?.VITE_API_BASE_URL ?? "";

export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  payload: unknown;

  constructor(status: number, message: string, payload: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

async function parseBody(res: Response): Promise<unknown> {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

let refreshPromise: Promise<boolean> | null = null;

async function refreshAccessToken(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const url = `${API_BASE_URL}/api/auth/refresh/`;
        const res = await fetch(url, {
          method: "POST",
          credentials: "include",
        });
        return res.ok;
      } catch {
        return false;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

function shouldSkipRefresh(path: string): boolean {
  return (
    path.includes("/api/auth/login/") ||
    path.includes("/api/auth/register/") ||
    path.includes("/api/auth/refresh/") ||
    path.includes("/api/auth/logout/") ||
    path.includes("/api/auth/google/") ||
    path.includes("/api/auth/password-reset/")
  );
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  _retry = true,
): Promise<T> {
  const url = path.startsWith("http") ? path : `${API_BASE_URL}${path}`;

  const hasBody =
    init.body !== undefined &&
    init.body !== null &&
    !(init.method === undefined || init.method.toUpperCase() === "GET" || init.method.toUpperCase() === "HEAD");

  const res = await fetch(url, {
    ...init,
    credentials: "include",
    headers: {
      ...(hasBody ? { "Content-Type": "application/json" } : {}),
      ...(init.headers ?? {}),
    },
  });

  const body = await parseBody(res);

  if (res.status === 401 && _retry && !shouldSkipRefresh(path)) {
    const refreshed = await refreshAccessToken();
    if (refreshed) {
      return apiFetch<T>(path, init, false);
    }
  }

  if (!res.ok) {
    const message =
      (typeof body === "object" &&
        body !== null &&
        ("detail" in body || "error" in body) &&
        String(
          (body as Record<string, unknown>).detail ??
            (body as Record<string, unknown>).error,
        )) ||
      `Request failed with status ${res.status}`;
    throw new ApiError(res.status, message, body);
  }

  return body as T;
}
