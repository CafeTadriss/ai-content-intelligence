/**
 * Client-side auth helpers: token storage and shared types.
 *
 * The backend issues opaque bearer tokens. Tokens live in ``localStorage`` so
 * every request can attach them from one place (``lib/api.ts``). Nothing here
 * touches the network; the React context in ``components/auth-provider.tsx``
 * owns session state.
 */

export const TOKEN_STORAGE_KEY = "cafetadris.auth.token";
export const AUTH_CHANGE_EVENT = "cafetadris:auth-change";

export interface AuthUser {
  user_id: string;
  username: string;
  email: string | null;
  role: string;
  full_name: string | null;
  must_change_password: boolean;
  /** ``null`` means unrestricted (admin); an array is the scoped category set. */
  category_ids: string[] | null;
  is_admin: boolean;
  /** Named capabilities resolved by the backend (see app/domain/permissions.py). */
  permissions: string[];
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user_id: string;
  username: string;
  email: string | null;
  role: string;
  full_name: string | null;
  must_change_password: boolean;
  category_ids: string[];
  is_admin: boolean;
  permissions: string[];
}

export interface MeResponse {
  authenticated: boolean;
  reason?: string;
  user_id?: string;
  username?: string;
  email?: string | null;
  role?: string;
  full_name?: string | null;
  must_change_password?: boolean;
  category_ids?: string[] | null;
  is_admin?: boolean;
  permissions?: string[];
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Storage can be unavailable (private mode); the in-memory session still works.
  }
  window.dispatchEvent(new Event(AUTH_CHANGE_EVENT));
}

export function clearStoredToken(): void {
  setStoredToken(null);
}

const ROLE_LABELS: Record<string, string> = {
  admin: "مدیر ارشد",
  editor: "مدیر محتوا",
  reviewer: "بازبین",
  viewer: "بیننده",
};

export function roleLabel(role: string | undefined | null): string {
  if (!role) return "بدون نقش";
  return ROLE_LABELS[role] ?? role;
}

export function roleTone(role: string | undefined | null): "violet" | "sky" | "green" | "neutral" {
  if (role === "admin") return "violet";
  if (role === "editor") return "sky";
  if (role === "reviewer") return "green";
  return "neutral";
}

export function meToUser(me: MeResponse): AuthUser {
  return {
    user_id: me.user_id ?? "",
    username: me.username ?? "",
    email: me.email ?? null,
    role: me.role ?? "viewer",
    full_name: me.full_name ?? null,
    must_change_password: me.must_change_password ?? false,
    category_ids: me.category_ids ?? null,
    is_admin: me.is_admin ?? false,
    permissions: me.permissions ?? [],
  };
}

/** Progressive-disclosure helper. Authorization is still enforced server-side. */
export function hasPermission(
  user: Pick<AuthUser, "is_admin" | "permissions"> | null | undefined,
  permission: string,
): boolean {
  if (!user) return false;
  if (user.is_admin) return true;
  return user.permissions.includes(permission);
}

export function displayName(user: Pick<AuthUser, "full_name" | "username"> | null | undefined): string {
  if (!user) return "";
  return user.full_name || user.username || "";
}
