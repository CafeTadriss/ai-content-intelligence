"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bell,
  ChevronLeft,
  LogOut,
  Menu,
  Moon,
  ShieldCheck,
  Sun,
  UserRound,
} from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import { useShell } from "@/components/shell-provider";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { roleLabel } from "@/lib/auth";
import { faDate, faNumber } from "@/lib/format";
import type { Notification, NotificationList, ReadAllResult, UnreadCount } from "@/lib/types";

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

function currentSection(pathname: string): string {
  const match = SECTION_LABELS.find(([prefix]) =>
    prefix === "/" ? pathname === "/" : pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
  return match?.[1] ?? "داشبورد";
}

export function Header() {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const { theme, toggleTheme, openMobile } = useShell();

  const [profileOpen, setProfileOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [attention, setAttention] = useState<AttentionItem[]>([]);
  const [attentionLoading, setAttentionLoading] = useState(false);
  const [attentionError, setAttentionError] = useState<string | null>(null);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [notificationUnread, setNotificationUnread] = useState(0);
  const [markingAll, setMarkingAll] = useState(false);

  const section = currentSection(pathname);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setProfileOpen(false);
        setNotificationsOpen(false);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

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

  const loadNotifications = useCallback(async () => {
    try {
      const [list, count] = await Promise.all([
        apiGet<NotificationList>("/notifications", { limit: 12 }),
        apiGet<UnreadCount>("/notifications/unread-count"),
      ]);
      setNotifications(list.items);
      setNotificationUnread(count.unread);
    } catch {
      // Notifications are best-effort: an API hiccup must not break the shell.
      setNotifications([]);
      setNotificationUnread(0);
    }
  }, []);

  useEffect(() => {
    void loadNotifications();
    const timer = window.setInterval(() => void loadNotifications(), 60_000);
    return () => window.clearInterval(timer);
  }, [loadNotifications]);

  useEffect(() => {
    if (!notificationsOpen) return;
    void loadAttention();
    void loadNotifications();
  }, [notificationsOpen, loadAttention, loadNotifications]);

  async function markAllRead() {
    if (markingAll || notificationUnread === 0) return;
    setMarkingAll(true);
    try {
      const result = await apiPost<ReadAllResult>("/notifications/read-all");
      setNotificationUnread(result.unread);
      setNotifications((current) =>
        current.map((item) =>
          item.read_at ? item : { ...item, read_at: new Date().toISOString() },
        ),
      );
    } catch {
      // Leave state untouched; the next poll will reconcile.
    } finally {
      setMarkingAll(false);
    }
  }

  async function markRead(notification: Notification) {
    if (notification.read_at) return;
    setNotifications((current) =>
      current.map((item) =>
        item.id === notification.id ? { ...item, read_at: new Date().toISOString() } : item,
      ),
    );
    setNotificationUnread((current) => Math.max(0, current - 1));
    try {
      await apiPost(`/notifications/${notification.id}/read`);
    } catch {
      // Reconciliation happens on the next poll.
    }
  }

  const unread = notificationUnread;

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
            <div className="header-popover" role="dialog" aria-label="اعلان‌ها و موارد نیازمند اقدام">
              <div className="header-popover-head header-popover-head-row">
                <strong>اعلان‌ها</strong>
                {notificationUnread > 0 ? (
                  <button
                    type="button"
                    className="link-button small"
                    onClick={markAllRead}
                    disabled={markingAll}
                  >
                    {markingAll ? "در حال ثبت…" : "خواندن همه"}
                  </button>
                ) : (
                  <span className="muted small">همه خوانده شده</span>
                )}
              </div>
              {notifications.length === 0 ? (
                <p className="header-popover-empty">اعلان تازه‌ای ندارید.</p>
              ) : null}
              {notifications.map((item) => {
                const content = (
                  <>
                    <span className={`header-attention-icon tone-${item.read_at ? "neutral" : "warning"}`}>
                      <Bell size={15} aria-hidden="true" />
                    </span>
                    <span>
                      <strong>{item.title}</strong>
                      {item.body ? <small>{item.body}</small> : null}
                      <small className="muted">{faDate(item.created_at)}</small>
                    </span>
                    {!item.read_at ? <span className="notification-dot" aria-label="خوانده‌نشده" /> : null}
                  </>
                );
                return item.link ? (
                  <Link
                    key={item.id}
                    href={item.link}
                    className={item.read_at ? "header-attention-row" : "header-attention-row is-unread"}
                    onClick={() => {
                      void markRead(item);
                      setNotificationsOpen(false);
                    }}
                  >
                    {content}
                  </Link>
                ) : (
                  <button
                    key={item.id}
                    type="button"
                    className={item.read_at ? "header-attention-row" : "header-attention-row is-unread"}
                    onClick={() => void markRead(item)}
                  >
                    {content}
                  </button>
                );
              })}

              <div className="header-popover-head header-popover-subhead">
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
    </header>
  );
}
