"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  Eye,
  EyeOff,
  Loader2,
  LockKeyhole,
  LogIn,
  ShieldCheck,
  UserRound,
} from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import { useShell } from "@/components/shell-provider";
import { useToast } from "@/components/toast";
import { InlineAlert, LoadingBlock } from "@/components/ui";
import { errorMessage } from "@/lib/api";

export default function LoginPage() {
  return (
    <Suspense fallback={<LoadingBlock label="در حال آماده‌سازی…" />}>
      <LoginScreen />
    </Suspense>
  );
}

function LoginScreen() {
  const { login, user, authEnabled, loading } = useAuth();
  const { theme, toggleTheme } = useShell();
  const { push } = useToast();
  const router = useRouter();
  const searchParams = useSearchParams();
  const requestedNext = searchParams.get("next") || "/";
  // Only allow same-site absolute paths; reject protocol-relative URLs.
  const nextPath = requestedNext.startsWith("/") && !requestedNext.startsWith("//") ? requestedNext : "/";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!loading && user) {
      router.replace(nextPath.startsWith("/") ? nextPath : "/");
    }
  }, [loading, user, router, nextPath]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      const nextUser = await login(username.trim(), password);
      push({
        title: "خوش آمدید",
        description: nextUser.full_name || `@${nextUser.username}`,
        tone: "success",
      });
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const canSubmit = Boolean(username.trim() && password) && !busy && !loading && authEnabled;

  return (
    <div className="auth-shell">
      <div className="auth-backdrop" aria-hidden="true">
        <span className="auth-orb auth-orb-one" />
        <span className="auth-orb auth-orb-two" />
        <span className="auth-grid" />
      </div>

      <div className="auth-theme-toggle">
        <button
          type="button"
          className="icon-button"
          onClick={toggleTheme}
          aria-label={theme === "dark" ? "تغییر به حالت روشن" : "تغییر به حالت تیره"}
          title={theme === "dark" ? "حالت روشن" : "حالت تیره"}
        >
          <span aria-hidden="true">{theme === "dark" ? "☀" : "☾"}</span>
          <span>{theme === "dark" ? "حالت روشن" : "حالت تیره"}</span>
        </button>
      </div>

      <div className="auth-layout">
        <form className="auth-card" onSubmit={submit} aria-busy={busy}>
          <div className="auth-brand">
            <span className="auth-logo" aria-hidden="true">
              <img src="/brand/cafe-tadrees-logo.png" alt="" width={54} height={54} />
            </span>
            <div className="auth-brand-copy">
              <strong>کافه‌تدریس</strong>
              <p className="muted small">CaféTadris · کارخانه محتوای هوشمند</p>
            </div>
            <span className="auth-secure-chip">
              <ShieldCheck size={13} aria-hidden="true" />
              امن
            </span>
          </div>

          <div className="auth-card-head">
            <h2>ورود به حساب</h2>
            <p className="muted small">
              برای ادامه، نام کاربری و رمز عبور خود را وارد کنید.
            </p>
          </div>

          {loading ? <LoadingBlock label="در حال بررسی نشست…" /> : null}

          {!loading && !authEnabled ? (
            <InlineAlert tone="info" title="حالت توسعه">
              احراز هویت روی سرور غیرفعال است و ورود لازم نیست.{" "}
              <Link className="text-link" href="/">رفتن به داشبورد</Link>
            </InlineAlert>
          ) : null}

          {error ? <InlineAlert tone="error" title="ورود ناموفق">{error}</InlineAlert> : null}

          <div className="auth-field">
            <label className="auth-field-label" htmlFor="login-username">نام کاربری</label>
            <div className="auth-input">
              <UserRound className="auth-input-icon" size={18} aria-hidden="true" />
              <input
                id="login-username"
                type="text"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                placeholder="نام کاربری خود را وارد کنید"
                required
                autoFocus
                dir="ltr"
              />
            </div>
          </div>

          <div className="auth-field">
            <label className="auth-field-label" htmlFor="login-password">رمز عبور</label>
            <div className="auth-input">
              <LockKeyhole className="auth-input-icon" size={18} aria-hidden="true" />
              <input
                id="login-password"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                onKeyDown={(event) => setCapsLock(event.getModifierState("CapsLock"))}
                onKeyUp={(event) => setCapsLock(event.getModifierState("CapsLock"))}
                onBlur={() => setCapsLock(false)}
                autoComplete="current-password"
                placeholder="رمز عبور خود را وارد کنید"
                required
                dir="ltr"
              />
              <button
                type="button"
                className="auth-reveal"
                onClick={() => setShowPassword((value) => !value)}
                aria-label={showPassword ? "پنهان کردن رمز عبور" : "نمایش رمز عبور"}
                title={showPassword ? "پنهان کردن رمز عبور" : "نمایش رمز عبور"}
              >
                {showPassword ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}
              </button>
            </div>
            {capsLock ? (
              <p className="auth-caps" role="status">Caps Lock روشن است.</p>
            ) : null}
          </div>

          <button type="submit" className="button auth-submit" disabled={!canSubmit}>
            {busy ? (
              <>
                <Loader2 size={17} className="spin" aria-hidden="true" />
                در حال ورود…
              </>
            ) : (
              <>
                <LogIn size={17} aria-hidden="true" />
                ورود به حساب
              </>
            )}
          </button>

          <div className="auth-divider" aria-hidden="true">
            <span>ورود امن</span>
          </div>

          <div className="auth-footnote">
            <ShieldCheck size={15} aria-hidden="true" />
            <span>دسترسی فقط برای اعضای مجاز تیم کافه‌تدریس</span>
          </div>
        </form>
      </div>
    </div>
  );
}
