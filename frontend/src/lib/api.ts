import { clearStoredToken, getStoredToken } from "./auth";
import type { ApiErrorBody } from "./types";

const API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "");

// Endpoints where a 401 is a form-validation outcome, not an expired session:
// redirecting on those would throw the user out of a valid session.
const AUTH_EXEMPT_401 = new Set(["/auth/login", "/auth/change-password"]);

function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  if (window.location.pathname === "/login") return;
  const next = `${window.location.pathname}${window.location.search}`;
  window.location.assign(`/login?next=${encodeURIComponent(next)}`);
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(message: string, status: number, code = "request_failed", details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function apiUrl(path: string, query?: Record<string, string | number | boolean | undefined | null>): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  const url = new URL(`${API_BASE}${normalized}`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return url.toString();
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // Multipart bodies (FormData) must keep the browser-generated boundary,
  // so only string (JSON) bodies get the JSON content type.
  const hasJsonBody = typeof init?.body === "string";
  const token = getStoredToken();
  const response = await fetch(apiUrl(path), {
    ...init,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(hasJsonBody ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    let message = `Request failed with status ${response.status}`;
    let code = "request_failed";
    let details: unknown;
    if (body && typeof body === "object") {
      const payload = body as { error?: Partial<ApiErrorBody["error"]>; detail?: unknown };
      if (payload.error && typeof payload.error === "object") {
        message = payload.error.message ?? message;
        code = payload.error.code ?? code;
        details = payload.error.details;
      } else if (typeof payload.detail === "string") {
        message = payload.detail;
      }
    }
    if (response.status === 401 && !AUTH_EXEMPT_401.has(path.split("?")[0] ?? "")) {
      // The session is gone (expired/invalid token): drop it and re-authenticate.
      clearStoredToken();
      redirectToLogin();
    }
    throw new ApiError(message, response.status, code, details);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function apiGet<T>(path: string, query?: Record<string, string | number | boolean | undefined | null>): Promise<T> {
  return request<T>(`${path}${query ? `?${new URLSearchParams(queryEntries(query)).toString()}` : ""}`);
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function apiPut<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "PUT",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function apiPatch<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "PATCH",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function apiPostForm<T>(path: string, form: FormData): Promise<T> {
  return request<T>(path, { method: "POST", body: form });
}

export function apiDelete<T = void>(path: string): Promise<T> {
  return request<T>(path, { method: "DELETE" });
}

function queryEntries(
  query: Record<string, string | number | boolean | undefined | null>,
): Array<[string, string]> {
  return Object.entries(query)
    .filter(([, value]) => value !== undefined && value !== null && value !== "")
    .map(([key, value]) => [key, String(value)]);
}

export function downloadUrl(
  path: string,
  query?: Record<string, string | number | boolean | undefined | null>,
): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return apiUrl(normalized, query);
}

/**
 * Download a file with the session's bearer token attached.
 *
 * Plain ``<a href>`` downloads cannot carry an Authorization header, so
 * protected exports are fetched as a blob and saved locally instead.
 */
export async function apiDownload(
  path: string,
  filename: string,
  query?: Record<string, string | number | boolean | undefined | null>,
): Promise<void> {
  const token = getStoredToken();
  const url = apiUrl(path, query);
  const response = await fetch(url, {
    cache: "no-store",
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) {
    throw new ApiError(`Download failed with status ${response.status}`, response.status);
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const details = error.details;
    if (details && typeof details === "object" && "errors" in details) {
      const errors = (details as { errors?: unknown }).errors;
      if (Array.isArray(errors) && errors.length > 0) {
        return `${error.message}: ${errors.map(String).join("؛ ")}`;
      }
    }
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "خطای ناشناخته رخ داد.";
}
