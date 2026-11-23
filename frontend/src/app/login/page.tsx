"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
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
  const router = useRouter();
  const searchParams = useSearchParams();
  const requestedNext = searchParams.get("next") || "/";
  // Only allow same-site absolute paths; reject protocol-relative URLs.
  const nextPath = requestedNext.startsWith("/") && !requestedNext.startsWith("//") ? requestedNext : "/";

  const [email, setEmail] = useState("");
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
      await login(email.trim(), password);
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

        <Field label="ایمیل">
          <input
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="username"
            placeholder="name@example.com"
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
          حساب کاربری توسط مدیر ارشد سیستم ساخته می‌شود. در اولین ورود، تغییر رمز عبور الزامی است.
        </p>
      </form>
    </div>
  );
}
