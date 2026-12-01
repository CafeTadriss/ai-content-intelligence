"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { Header } from "@/components/header";
import { Sidebar } from "@/components/sidebar";
import { useShell } from "@/components/shell-provider";
import { InlineAlert, LoadingBlock } from "@/components/ui";
import { ApiError, apiGet, apiPost, errorMessage } from "@/lib/api";

// Routes that need no session: the login page and the public blog
// (excluding the authenticated /blog/studio).
function isPublicPath(pathname: string): boolean {
  if (pathname === "/login") return true;
  if (pathname === "/blog") return true;
  return pathname.startsWith("/blog/") && !pathname.startsWith("/blog/studio");
}

import {
  type AuthUser,
  type LoginResponse,
  type MeResponse,
  clearStoredToken,
  meToUser,
  setStoredToken,
} from "@/lib/auth";

interface AuthContextValue {
  user: AuthUser | null;
  authEnabled: boolean;
  loading: boolean;
  sessionError: string | null;
  login: (username: string, password: string) => Promise<AuthUser>;
  logout: () => void;
  refresh: () => Promise<void>;
  can: (permission: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authEnabled, setAuthEnabled] = useState(false);
  const [loading, setLoading] = useState(true);
  const [sessionError, setSessionError] = useState<string | null>(null);

  const loadSession = useCallback(async () => {
    setSessionError(null);
    try {
      const me = await apiGet<MeResponse>("/auth/me");
      if (me.authenticated) {
        setAuthEnabled(true);
        setUser(meToUser(me));
      } else {
        // Auth is disabled on the backend (development mode).
        setAuthEnabled(false);
        setUser(null);
      }
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        // api.ts already cleared the token and redirected to /login.
        setAuthEnabled(true);
        setUser(null);
      } else {
        // The API is unreachable or failing: surface it instead of silently
        // pretending auth is disabled (which would show an open shell).
        setAuthEnabled(true);
        setUser(null);
        setSessionError(errorMessage(caught));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSession();
  }, [loadSession]);

  const login = useCallback(async (username: string, password: string) => {
    const result = await apiPost<LoginResponse>("/auth/login", { username, password });
    setStoredToken(result.access_token);
    const nextUser: AuthUser = {
      user_id: result.user_id,
      username: result.username,
      email: result.email,
      role: result.role,
      full_name: result.full_name,
      must_change_password: result.must_change_password,
      category_ids: result.category_ids ?? [],
      is_admin: result.is_admin ?? result.role === "admin",
      permissions: result.permissions ?? [],
    };
    setAuthEnabled(true);
    setUser(nextUser);
    return nextUser;
  }, []);

  const logout = useCallback(() => {
    clearStoredToken();
    setUser(null);
    router.push("/login");
  }, [router]);

  const can = useCallback(
    (permission: string) => {
      if (!user) return false;
      return user.is_admin || user.permissions.includes(permission);
    },
    [user],
  );

  const value = useMemo<AuthContextValue>(
    () => ({ user, authEnabled, loading, sessionError, login, logout, refresh: loadSession, can }),
    [user, authEnabled, loading, sessionError, login, logout, loadSession, can],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function AuthGate({ children }: { children: ReactNode }) {
  const { user, authEnabled, loading, sessionError, refresh } = useAuth();
  const { mobileOpen, openMobile, closeMobile } = useShell();
  const pathname = usePathname();

  if (isPublicPath(pathname)) {
    // The login page and the public blog own their own shells and need no session.
    return <>{children}</>;
  }

  if (loading) {
    return (
      <div className="auth-shell">
        <LoadingBlock label="در حال بررسی دسترسی…" />
      </div>
    );
  }

  if (sessionError) {
    return (
      <div className="auth-shell">
        <div className="auth-card">
          <div className="auth-brand">
            <span className="brand-logo" aria-hidden="true">
              <img src="/brand/cafe-tadrees-logo.png" alt="" width={44} height={44} />
            </span>
            <div>
              <strong>ارتباط با سرور برقرار نشد</strong>
              <p className="muted small">وضعیت نشست قابل بررسی نیست.</p>
            </div>
          </div>
          <InlineAlert tone="error" title="خطای اتصال">{sessionError}</InlineAlert>
          <button type="button" className="button" onClick={() => void refresh()}>
            تلاش دوباره
          </button>
        </div>
      </div>
    );
  }

  if (authEnabled && !user) {
    // The API layer already redirected; this is only a brief fallback.
    return (
      <div className="auth-shell">
        <p className="muted">برای ادامه وارد حساب کاربری شوید…</p>
      </div>
    );
  }

  return (
    <div className="app-frame">
      <button
        type="button"
        className="mobile-nav-toggle"
        onClick={openMobile}
        aria-label="باز کردن منو"
        aria-expanded={mobileOpen}
      >
        <span aria-hidden="true">☰</span>
      </button>
      {mobileOpen ? (
        <button type="button" className="sidebar-backdrop" onClick={closeMobile} aria-label="بستن منو" />
      ) : null}
      <Sidebar />
      <main className="app-main">
        <Header />
        <div className="app-content">{children}</div>
      </main>
    </div>
  );
}
