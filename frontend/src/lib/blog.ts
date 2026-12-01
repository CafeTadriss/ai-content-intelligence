/**
 * Server-side access to the public (unauthenticated) blog API.
 *
 * The browser uses ``apiGet``; server components run inside the frontend
 * container, where ``localhost`` is not the API. ``INTERNAL_API_URL`` is the
 * container-to-container address (set by docker-compose); it falls back to the
 * public URL for local development.
 */

const API_BASE = (
  process.env.INTERNAL_API_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000/api/v1"
).replace(/\/$/, "");

// Browser/OG-facing base. ``INTERNAL_API_URL`` points at the API container and
// is not reachable from the browser or crawlers, so assets always resolve
// against the public base.
const PUBLIC_API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "");

/**
 * Turn an API-relative asset path (``/api/v1/public/blog/<slug>/cover``) into an
 * absolute URL usable in ``<img src>`` and Open Graph metadata.
 */
export function publicAssetUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (/^https?:\/\//i.test(path)) return path;
  try {
    return new URL(path, new URL(PUBLIC_API_BASE).origin).toString();
  } catch {
    return path;
  }
}

export async function publicGet<T>(
  path: string,
  query?: Record<string, string | number | undefined>,
): Promise<T | null> {
  const url = new URL(`${API_BASE}${path.startsWith("/") ? path : `/${path}`}`);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== "") url.searchParams.set(key, String(value));
  }
  const response = await fetch(url, {
    cache: "no-store",
    headers: { Accept: "application/json" },
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error(`Public API request failed (${response.status})`);
  }
  return (await response.json()) as T;
}
