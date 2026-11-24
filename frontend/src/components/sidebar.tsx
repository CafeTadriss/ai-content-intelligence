"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";

import { useAuth } from "@/components/auth-provider";
import { useShell } from "@/components/shell-provider";
import { Badge } from "@/components/ui";
import { roleLabel, roleTone } from "@/lib/auth";

interface NavLink {
  href: string;
  label: string;
  icon: string;
}

interface NavGroup {
  title: string;
  links: NavLink[];
}

const BASE_GROUPS: NavGroup[] = [
  {
    title: "نمای کلی",
    links: [{ href: "/", label: "داشبورد هفتگی", icon: "◈" }],
  },
  {
    title: "چرخه محتوا",
    links: [
      { href: "/cycles", label: "چرخه‌های محتوا", icon: "◷" },
      { href: "/inputs", label: "ورودی دستی", icon: "⤓" },
      { href: "/discovery", label: "کشف خودکار", icon: "≋" },
    ],
  },
  {
    title: "میز کار دسته‌ها",
    links: [{ href: "/manage", label: "دسته‌بندی‌های من", icon: "◫" }],
  },
  {
    title: "مدیریت داده",
    links: [
      { href: "/categories", label: "دسته‌بندی‌ها", icon: "▦" },
      { href: "/keywords", label: "کلیدواژه‌ها", icon: "⌘" },
      { href: "/courses", label: "کاتالوگ دوره‌ها", icon: "▤" },
    ],
  },
  {
    title: "تنظیمات",
    links: [{ href: "/writer-config", label: "تنظیمات", icon: "⚙" }],
  },
];

export function Sidebar() {
  const pathname = usePathname();
  const { user, authEnabled, logout } = useAuth();
  const { theme, toggleTheme, collapsed, toggleCollapsed, mobileOpen, closeMobile } = useShell();

  useEffect(() => {
    closeMobile();
  }, [pathname, closeMobile]);

  const groups: NavGroup[] = BASE_GROUPS.map((group) => ({
    ...group,
    links: [...group.links],
  }));

  const blogLinks: NavLink[] = [{ href: "/blog", label: "بلاگ عمومی", icon: "▣" }];
  if (!authEnabled || (user && ["admin", "editor", "reviewer"].includes(user.role))) {
    blogLinks.push({ href: "/blog/studio", label: "استودیو بلاگ", icon: "✒" });
  }
  groups.push({ title: "بلاگ", links: blogLinks });

  // Publishing is visible to every authenticated user; mutations stay admin-only
  // and the page renders a read-only view for content managers.
  groups.push({
    title: "انتشار",
    links: [{ href: "/publishing", label: "انتشار تلگرام", icon: "➤" }],
  });

  if (user?.is_admin) {
    groups.unshift({
      title: "مدیریت سیستم",
      links: [{ href: "/admin", label: "داشبورد مدیر ارشد", icon: "◆" }],
    });
  }

  return (
    <aside className={`sidebar${collapsed ? " is-collapsed" : ""}${mobileOpen ? " is-mobile-open" : ""}`}>
      <div className="sidebar-brand-row">
        <Link href="/" className="brand" onClick={closeMobile}>
          <span className="brand-mark">ک</span>
          <span className="brand-copy">
            <strong>کافه‌تدریس</strong>
            <small>کارخانه محتوای هوشمند</small>
          </span>
        </Link>
        <button
          type="button"
          className="icon-button sidebar-collapse"
          onClick={toggleCollapsed}
          aria-label={collapsed ? "باز کردن نوار کناری" : "جمع کردن نوار کناری"}
          title={collapsed ? "باز کردن نوار کناری" : "جمع کردن نوار کناری"}
        >
          <span aria-hidden="true">{collapsed ? "⇤" : "⇥"}</span>
        </button>
        <button
          type="button"
          className="icon-button sidebar-close"
          onClick={closeMobile}
          aria-label="بستن منو"
          title="بستن منو"
        >
          <span aria-hidden="true">×</span>
        </button>
      </div>

      <nav className="sidebar-nav" aria-label="ناوبری اصلی">
        {groups.map((group) => (
          <div className="nav-group" key={group.title}>
            <p className="nav-title">{group.title}</p>
            {group.links.map((link) => {
              const active =
                link.href === "/"
                  ? pathname === "/"
                  : pathname === link.href || pathname.startsWith(`${link.href}/`);
              return (
                <Link
                  key={link.href}
                  href={link.href}
                  className={active ? "nav-link is-active" : "nav-link"}
                  aria-current={active ? "page" : undefined}
                  title={collapsed ? link.label : undefined}
                  onClick={closeMobile}
                >
                  <span className="nav-icon" aria-hidden="true">
                    {link.icon}
                  </span>
                  <span className="nav-label">{link.label}</span>
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sidebar-foot">
        <div className="sidebar-foot-actions">
          <button
            type="button"
            className="icon-button theme-toggle"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "تغییر به حالت روشن" : "تغییر به حالت تیره"}
            title={theme === "dark" ? "حالت روشن" : "حالت تیره"}
          >
            <span aria-hidden="true">{theme === "dark" ? "☀" : "☾"}</span>
            <span className="theme-label">{theme === "dark" ? "حالت روشن" : "حالت تیره"}</span>
          </button>
        </div>
        {user ? (
          <div className="sidebar-user">
            <div className="sidebar-user-copy">
              <strong>{user.full_name || user.username}</strong>
              <span className="muted small" dir="ltr">@{user.username}</span>
            </div>
            <Badge tone={roleTone(user.role)}>{roleLabel(user.role)}</Badge>
            {user.category_ids && !user.is_admin ? (
              <p className="muted small sidebar-user-scope">
                {user.category_ids.length > 0
                  ? `${user.category_ids.length} دسته تحت مدیریت`
                  : "بدون دسته تخصیص‌یافته"}
              </p>
            ) : null}
            <button type="button" className="button button-ghost button-small sidebar-logout" onClick={logout}>
              <span aria-hidden="true">⎋</span>
              <span className="logout-label">خروج</span>
            </button>
          </div>
        ) : (
          <div className="sidebar-user">
            <span className="live-dot" />
            <span className="muted small">
              {authEnabled ? "نشست نامعتبر" : "حالت توسعه (بدون احراز هویت)"}
            </span>
          </div>
        )}
      </div>
    </aside>
  );
}
