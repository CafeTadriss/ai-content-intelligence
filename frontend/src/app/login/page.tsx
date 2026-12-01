"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { useShell } from "@/components/shell-provider";
import { useToast } from "@/components/toast";
import { Field, InlineAlert, LoadingBlock } from "@/components/ui";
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
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!loading && user) {
      router.replace(nextPath.startsWith("/") ? nextPath : "/");
    }
  }, [loading, user, router, nextPath]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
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

  return (
    <div className="auth-shell">
      <div className="auth-theme-toggle">
        <button
          type="button"
          className="icon-button"
          onClick={toggleTheme}
          aria-label={theme === "dark" ? "تغییر به حالت روشن" : "تغییر به حالت تیره"}
        >
          <span aria-hidden="true">{theme === "dark" ? "☀" : "☾"}</span>
          <span>{theme === "dark" ? "حالت روشن" : "حالت تیره"}</span>
        </button>
      </div>
      <div className="auth-layout">
        <aside className="auth-aside">
          <p className="eyebrow">CAFÉTADRIS · CONTENT INTELLIGENCE</p>
          <h1>کارخانه محتوای هوشمند</h1>
          <p className="auth-aside-lead">
            از ورودی چندمنبعی تا پژوهش، تولید، بازبینی انسانی و انتشار — یک جریان کاری یکپارچه روی داده واقعی.
          </p>
          <ul className="auth-points">
            <li>کشف موضوع از منابع وب، یوتیوب و PDF</li>
            <li>پژوهش آکادمیک و تولید چندکاناله</li>
            <li>کنترل کیفیت و تصمیم تحریریه مستند</li>
            <li>بلاگ عمومی با SEO و کاور منتشرشده</li>
          </ul>
        </aside>
        <form className="auth-card" onSubmit={submit}>
          <div className="auth-brand">
            <span className="brand-mark">ک</span>
            <div>
              <strong>کافه‌تدریس</strong>
              <p className="muted small">ورود به کارخانه محتوای هوشمند</p>
            </div>
          </div>

          {loading ? <LoadingBlock label="در حال بررسی نشست…" /> : null}

          {!loading && !authEnabled ? (
            <InlineAlert tone="info" title="حالت توسعه">
              احراز هویت روی سرور غیرفعال است و ورود لازم نیست.{" "}
              <Link className="text-link" href="/">رفتن به داشبورد</Link>
            </InlineAlert>
          ) : null}

          {error ? <InlineAlert tone="error" title="ورود ناموفق">{error}</InlineAlert> : null}

          <Field label="نام کاربری">
            <input
              type="text"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="username"
              placeholder="admin"
              required
              dir="ltr"
            />
          </Field>
          <Field label="رمز عبور">
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
              dir="ltr"
            />
          </Field>

          <button type="submit" className="button auth-submit" disabled={busy || loading || !authEnabled}>
            {busy ? "در حال ورود…" : "ورود"}
          </button>

          <p className="muted small auth-footnote">
            حساب کاربری و رمز عبور فقط توسط مدیر ارشد سیستم ساخته و مدیریت می‌شود.
          </p>
        </form>
      </div>
    </div>
  );
}
