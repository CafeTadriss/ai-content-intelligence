"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/components/auth-provider";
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
    title: "چرخه تولید",
    links: [{ href: "/cycles", label: "چرخه‌های محتوا", icon: "◷" }],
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
    title: "ورودی منابع",
    links: [
      { href: "/inputs", label: "منابع دستی", icon: "⤓" },
      { href: "/discovery", label: "کشف خودکار", icon: "≋" },
    ],
  },
  {
    title: "تنظیمات تولید",
    links: [{ href: "/writer-config", label: "پیکربندی نویسنده‌ها", icon: "✎" }],
  },
];

export function Sidebar() {
  const pathname = usePathname();
  const { user, authEnabled, logout } = useAuth();

  const groups: NavGroup[] = [...BASE_GROUPS];
  const blogLinks: NavLink[] = [{ href: "/blog", label: "بلاگ عمومی", icon: "▣" }];
  if (!authEnabled || (user && ["admin", "editor", "reviewer"].includes(user.role))) {
    blogLinks.push({ href: "/blog/studio", label: "استودیو بلاگ", icon: "✒" });
  }
  groups.splice(3, 0, { title: "بلاگ", links: blogLinks });
  if (!authEnabled || (user && ["admin", "editor", "reviewer"].includes(user.role))) {
    groups.splice(4, 0, {
      title: "انتشار",
      links: [{ href: "/publishing", label: "انتشار تلگرام", icon: "➤" }],
    });
  }
  if (user?.is_admin) {
    groups.unshift({
      title: "مدیریت سیستم",
      links: [{ href: "/admin", label: "داشبورد مدیر ارشد", icon: "◆" }],
    });
  }

  return (
    <aside className="sidebar">
      <Link href="/" className="brand">
        <span className="brand-mark">ک</span>
        <span className="brand-copy">
          <strong>کافه‌تدریس</strong>
          <small>کارخانه محتوای هوشمند</small>
        </span>
      </Link>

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
                >
                  <span className="nav-icon" aria-hidden="true">
                    {link.icon}
                  </span>
                  {link.label}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sidebar-foot">
        {user ? (
          <div className="sidebar-user">
            <div className="sidebar-user-copy">
              <strong>{user.full_name || user.email}</strong>
              <span className="muted small" dir="ltr">{user.email}</span>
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
              خروج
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
