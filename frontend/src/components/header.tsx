"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bell,
  ChevronLeft,
  Command,
  LogOut,
  Menu,
  Moon,
  Search,
  ShieldCheck,
  Sun,
  UserRound,
} from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import { useShell } from "@/components/shell-provider";
import { apiGet, errorMessage } from "@/lib/api";
import { roleLabel } from "@/lib/auth";
import { faNumber } from "@/lib/format";

interface AttentionItem {
  id: string;
  title: string;
  detail: string;
  href: string;
  tone: "warning" | "error";
  count: number;
}

const SECTION_LABELS: Array<[string, string]> = [
  ["/cycles", "چرخه‌های محتوا"],
  ["/discovery", "کشف موضوعات"],
  ["/sources", "منابع ورودی"],
  ["/opportunities", "فرصت‌های محتوا"],
  ["/inputs", "ورودی دستی چندمنبعی"],
  ["/library", "کتابخانه محتوا"],
  ["/research", "پژوهش‌ها"],
  ["/visual-studio", "استودیو تصاویر"],
  ["/editorial-qc", "بازبینی و کنترل کیفیت"],
  ["/publishing", "مدیریت انتشار"],
  ["/blog/studio", "استودیو بلاگ"],
  ["/blog", "بلاگ عمومی"],
  ["/categories", "دسته‌ها و کلیدواژه‌ها"],
  ["/keywords", "کلیدواژه‌ها"],
  ["/courses", "کاتالوگ دوره‌ها"],
  ["/writer-config", "تنظیمات نویسندگان"],
  ["/users", "مدیریت کاربران"],
  ["/manage", "فضای کاری دسته‌ها"],
  ["/admin", "داشبورد مدیریت"],
  ["/login", "ورود"],
];

const SEARCHABLE = [
  { href: "/", label: "داشبورد" },
  { href: "/cycles", label: "چرخه‌های محتوا" },
  { href: "/discovery", label: "کشف موضوعات" },
  { href: "/sources", label: "منابع ورودی" },
  { href: "/opportunities", label: "فرصت‌های محتوا" },
  { href: "/inputs", label: "ورودی دستی چندمنبعی" },
  { href: "/library", label: "کتابخانه محتوا" },
  { href: "/research", label: "پژوهش‌ها" },
  { href: "/visual-studio", label: "استودیو تصاویر" },
  { href: "/editorial-qc", label: "بازبینی و کنترل کیفیت" },
  { href: "/publishing", label: "مدیریت انتشار" },
  { href: "/blog/studio", label: "استودیو بلاگ" },
  { href: "/blog", label: "بلاگ عمومی" },
  { href: "/categories", label: "دسته‌ها و کلیدواژه‌ها" },
  { href: "/courses", label: "کاتالوگ دوره‌ها" },
  { href: "/writer-config", label: "تنظیمات نویسندگان" },
  { href: "/manage", label: "فضای کاری دسته‌ها" },
];

function currentSection(pathname: string): string {
  const match = SECTION_LABELS.find(([prefix]) =>
    prefix === "/" ? pathname === "/" : pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
  return match?.[1] ?? "داشبورد";
}

export function Header() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const { theme, toggleTheme, openMobile } = useShell();

  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [profileOpen, setProfileOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [attention, setAttention] = useState<AttentionItem[]>([]);
  const [attentionLoading, setAttentionLoading] = useState(false);
  const [attentionError, setAttentionError] = useState<string | null>(null);
  const searchInput = useRef<HTMLInputElement | null>(null);

  const section = currentSection(pathname);
  const searchResults = useMemo(() => {
    const value = query.trim();
    if (!value) return SEARCHABLE.slice(0, 7);
    return SEARCHABLE.filter((item) => item.label.includes(value));
  }, [query]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen(true);
      }
      if (event.key === "Escape") {
        setSearchOpen(false);
        setProfileOpen(false);
        setNotificationsOpen(false);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (searchOpen) {
      const timer = window.setTimeout(() => searchInput.current?.focus(), 20);
      return () => window.clearTimeout(timer);
    }
  }, [searchOpen]);

  const loadAttention = useCallback(async () => {
    setAttentionLoading(true);
    setAttentionError(null);
    const items: AttentionItem[] = [];
    try {
      const queue = await apiGet<{ failed: number; pending: number }>("/workflows/queue");
      if (queue.failed > 0) {
        items.push({
          id: "workflow-failed",
          title: "جریان‌های ناموفق",
          detail: "اجرای پس‌زمینه‌ای نیازمند بررسی و تلاش دوباره است.",
          href: "/admin",
          tone: "error",
          count: queue.failed,
        });
      }
      if (queue.pending > 0) {
        items.push({
          id: "workflow-pending",
          title: "جریان‌های در صف",
          detail: "کارهای در انتظار پردازش در صف پایدار قرار دارند.",
          href: "/cycles",
          tone: "warning",
          count: queue.pending,
        });
      }
      const jobs = await apiGet<{ items: unknown[]; total: number }>("/publishing/jobs", {
        status: "failed",
        limit: 5,
      });
      if (jobs.total > 0) {
        items.push({
          id: "publishing-failed",
          title: "انتشارهای ناموفق",
          detail: "ارسال‌های تلگرام یا بلاگ با خطا مواجه شده‌اند.",
          href: "/publishing",
          tone: "error",
          count: jobs.total,
        });
      }
      const failedInputs = await apiGet<{ total: number }>("/inputs", {
        processing_status: "failed",
        limit: 1,
      });
      if (failedInputs.total > 0) {
        items.push({
          id: "inputs-failed",
          title: "منابع پردازش‌نشده",
          detail: "برخی ورودی‌های دستی نیازمند تلاش دوباره هستند.",
          href: "/inputs",
          tone: "warning",
          count: failedInputs.total,
        });
      }
      setAttention(items);
    } catch (caught) {
      setAttentionError(errorMessage(caught));
    } finally {
      setAttentionLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!notificationsOpen) return;
    void loadAttention();
  }, [notificationsOpen, loadAttention]);

  const unread = attention.reduce((sum, item) => sum + item.count, 0);

  return (
    <header className="app-header">
      <div className="header-start">
        <button type="button" className="icon-button header-mobile-menu" onClick={openMobile} aria-label="باز کردن منو">
          <Menu size={18} aria-hidden="true" />
        </button>
        <nav aria-label="مسیر صفحه" className="breadcrumb">
          <span className="breadcrumb-logo" aria-hidden="true">
            <img src="/brand/cafe-tadrees-logo.png" alt="" width={22} height={22} />
          </span>
          <span className="breadcrumb-root">کافه‌تدریس</span>
          <ChevronLeft size={13} aria-hidden="true" />
          <strong>{section}</strong>
        </nav>
      </div>

      <div className="header-end">
        <button type="button" className="header-search" onClick={() => setSearchOpen(true)} aria-label="جستجو در صفحه‌ها">
          <Search size={15} aria-hidden="true" />
          <span>جستجو در بخش‌ها…</span>
          <kbd>
            <Command size={11} aria-hidden="true" />K
          </kbd>
        </button>

        <button
          type="button"
          className="icon-button"
          onClick={toggleTheme}
          aria-label={theme === "dark" ? "تغییر به حالت روشن" : "تغییر به حالت تیره"}
          title={theme === "dark" ? "حالت روشن" : "حالت تیره"}
        >
          {theme === "dark" ? <Sun size={17} aria-hidden="true" /> : <Moon size={17} aria-hidden="true" />}
        </button>

        <div className="header-popover-anchor">
          <button
            type="button"
            className="icon-button header-bell"
            onClick={() => setNotificationsOpen((open) => !open)}
            aria-expanded={notificationsOpen}
            aria-label="موارد نیازمند اقدام"
          >
            <Bell size={17} aria-hidden="true" />
            {unread > 0 ? <span className="header-badge">{faNumber(unread)}</span> : null}
          </button>
          {notificationsOpen ? (
            <div className="header-popover" role="dialog" aria-label="موارد نیازمند اقدام">
              <div className="header-popover-head">
                <strong>نیازمند اقدام</strong>
                <span className="muted small">داده‌های واقعی سرور</span>
              </div>
              {attentionLoading ? <p className="header-popover-empty">در حال بررسی…</p> : null}
              {attentionError ? <p className="header-popover-empty tone-error">{attentionError}</p> : null}
              {!attentionLoading && !attentionError && attention.length === 0 ? (
                <p className="header-popover-empty">موردی نیازمند اقدام نیست.</p>
              ) : null}
              {attention.map((item) => (
                <Link
                  key={item.id}
                  href={item.href}
                  className="header-attention-row"
                  onClick={() => setNotificationsOpen(false)}
                >
                  <span className={`header-attention-icon tone-${item.tone}`}>
                    <AlertTriangle size={15} aria-hidden="true" />
                  </span>
                  <span>
                    <strong>{item.title}</strong>
                    <small>{item.detail}</small>
                  </span>
                  <b>{faNumber(item.count)}</b>
                </Link>
              ))}
            </div>
          ) : null}
        </div>

        <div className="header-popover-anchor">
          <button
            type="button"
            className="header-profile"
            onClick={() => setProfileOpen((open) => !open)}
            aria-expanded={profileOpen}
            aria-label="حساب کاربری"
          >
            <span className="header-avatar" aria-hidden="true">
              <UserRound size={16} />
            </span>
            <span className="header-profile-copy">
              <strong>{user?.full_name || user?.username || "کاربر"}</strong>
              <small>{user ? roleLabel(user.role) : "بدون نشست"}</small>
            </span>
          </button>
          {profileOpen ? (
            <div className="header-popover header-profile-menu" role="menu">
              <div className="header-popover-head">
                <strong>{user?.full_name || user?.username || "کاربر"}</strong>
                <span className="muted small" dir="ltr">
                  @{user?.username}
                </span>
              </div>
              {user?.is_admin ? (
                <Link href="/admin" role="menuitem" onClick={() => setProfileOpen(false)}>
                  <ShieldCheck size={15} aria-hidden="true" /> داشبورد مدیریت
                </Link>
              ) : null}
              <Link href="/writer-config" role="menuitem" onClick={() => setProfileOpen(false)}>
                <Activity size={15} aria-hidden="true" /> تنظیمات
              </Link>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setProfileOpen(false);
                  logout();
                }}
              >
                <LogOut size={15} aria-hidden="true" /> خروج از حساب
              </button>
            </div>
          ) : null}
        </div>
      </div>

      {searchOpen ? (
        <div className="command-overlay" role="presentation" onMouseDown={() => setSearchOpen(false)}>
          <div
            className="command-panel"
            role="dialog"
            aria-modal="true"
            aria-label="جستجو در بخش‌ها"
            onMouseDown={(event) => event.stopPropagation()}
          >
            <div className="command-input-row">
              <Search size={17} aria-hidden="true" />
              <input
                ref={searchInput}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="نام بخش را بنویسید…"
                aria-label="جستجو در بخش‌ها"
                onKeyDown={(event) => {
                  if (event.key === "Enter" && searchResults[0]) {
                    setSearchOpen(false);
                    router.push(searchResults[0].href);
                  }
                }}
              />
              <kbd>ESC</kbd>
            </div>
            <div className="command-list">
              {searchResults.length === 0 ? <p className="command-empty">بخشی با این نام پیدا نشد.</p> : null}
              {searchResults.map((item) => (
                <button
                  key={item.href}
                  type="button"
                  className="command-item"
                  onClick={() => {
                    setSearchOpen(false);
                    router.push(item.href);
                  }}
                >
                  <span>{item.label}</span>
                  <small dir="ltr">{item.href}</small>
                </button>
              ))}
            </div>
          </div>
        </div>
      ) : null}
    </header>
  );
}
