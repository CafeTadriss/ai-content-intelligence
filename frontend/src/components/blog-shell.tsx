import Link from "next/link";
import type { ReactNode } from "react";

/**
 * Public shell for the blog: no sidebar, no session requirement.
 * Used by ``/blog`` and ``/blog/[slug]`` (the studio keeps the app shell).
 */
export function BlogShell({ children }: { children: ReactNode }) {
  return (
    <div className="blog-shell">
      <header className="blog-topbar">
        <div className="blog-topbar-inner">
          <Link href="/blog" className="brand">
            <span className="brand-logo" aria-hidden="true">
              <img src="/brand/cafe-tadrees-logo.png" alt="" width={44} height={44} />
            </span>
            <span className="brand-copy">
              <strong>کافه‌تدریس</strong>
              <small>بلاگ آموزشی</small>
            </span>
          </Link>
          <nav className="blog-nav" aria-label="ناوبری بلاگ">
            <Link href="/blog">همه مقاله‌ها</Link>
            <Link href="/">داشبورد</Link>
            <Link className="button button-ghost button-small" href="/blog/studio">
              استودیو بلاگ
            </Link>
          </nav>
        </div>
      </header>
      <main className="blog-main">{children}</main>
      <footer className="blog-footer">
        <p className="muted small">
          کافه‌تدریس — محتوای آموزشی درباره هوش مصنوعی، روش مطالعه و مهارت‌های آکادمیک
        </p>
      </footer>
    </div>
  );
}
