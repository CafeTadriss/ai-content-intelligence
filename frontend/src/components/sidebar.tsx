"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV_GROUPS = [
  {
    title: "نمای کلی",
    links: [{ href: "/", label: "داشبورد هفتگی", icon: "◈" }],
  },
  {
    title: "چرخه تولید",
    links: [{ href: "/cycles", label: "چرخه‌های محتوا", icon: "◷" }],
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
        {NAV_GROUPS.map((group) => (
          <div className="nav-group" key={group.title}>
            <p className="nav-title">{group.title}</p>
            {group.links.map((link) => {
              const active = link.href === "/" ? pathname === "/" : pathname.startsWith(link.href);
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
        <span className="live-dot" />
        <span>چرخه تولید هفتگی</span>
      </div>
    </aside>
  );
}
