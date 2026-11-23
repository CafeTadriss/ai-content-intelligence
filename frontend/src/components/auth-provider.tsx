"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { Sidebar } from "@/components/sidebar";
import { Field, InlineAlert, LoadingBlock } from "@/components/ui";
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
  login: (email: string, password: string) => Promise<AuthUser>;
  logout: () => void;
  refresh: () => Promise<void>;
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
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

  const login = useCallback(async (email: string, password: string) => {
    const result = await apiPost<LoginResponse>("/auth/login", { email, password });
    setStoredToken(result.access_token);
    const nextUser: AuthUser = {
      user_id: result.user_id,
      email: result.email,
      role: result.role,
      full_name: result.full_name,
      must_change_password: result.must_change_password,
      category_ids: result.category_ids ?? [],
      is_admin: result.role === "admin",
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

  const changePassword = useCallback(async (currentPassword: string, newPassword: string) => {
    await apiPost("/auth/change-password", {
      current_password: currentPassword,
      new_password: newPassword,
    });
    setUser((previous) => (previous ? { ...previous, must_change_password: false } : previous));
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ user, authEnabled, loading, sessionError, login, logout, refresh: loadSession, changePassword }),
    [user, authEnabled, loading, sessionError, login, logout, loadSession, changePassword],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function AuthGate({ children }: { children: ReactNode }) {
  const { user, authEnabled, loading, sessionError, refresh } = useAuth();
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
            <span className="brand-mark">ک</span>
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

  if (user?.must_change_password) {
    return <ForcedPasswordChange />;
  }

  return (
    <div className="app-frame">
      <Sidebar />
      <main className="app-main">
        <div className="app-content">{children}</div>
      </main>
    </div>
  );
}

function ForcedPasswordChange() {
  const { user, changePassword, logout } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError("تکرار رمز جدید با رمز جدید یکسان نیست.");
      return;
    }
    setBusy(true);
    try {
      await changePassword(currentPassword, newPassword);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-shell">
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-brand">
          <span className="brand-mark">ک</span>
          <div>
            <strong>تغییر رمز عبور الزامی است</strong>
            <p className="muted small">
              {user?.full_name || user?.email} — برای ادامه باید رمز عبور خود را تغییر دهید.
            </p>
          </div>
        </div>

        {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}

        <Field label="رمز عبور فعلی">
          <input
            type="password"
            value={currentPassword}
            onChange={(event) => setCurrentPassword(event.target.value)}
            autoComplete="current-password"
            required
            dir="ltr"
          />
        </Field>
        <Field label="رمز عبور جدید" hint="حداقل ۱۰ کاراکتر">
          <input
            type="password"
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
            autoComplete="new-password"
            required
            dir="ltr"
          />
        </Field>
        <Field label="تکرار رمز جدید">
          <input
            type="password"
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            autoComplete="new-password"
            required
            dir="ltr"
          />
        </Field>

        <div className="auth-actions">
          <button type="submit" className="button" disabled={busy}>
            {busy ? "در حال ذخیره…" : "تغییر رمز و ادامه"}
          </button>
          <button type="button" className="button button-ghost" onClick={logout}>
            خروج از حساب
          </button>
        </div>
      </form>
    </div>
  );
}
