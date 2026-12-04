"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

interface StageLink {
  suffix: string;
  label: string;
}

interface StageGroup {
  title: string;
  /** When set, the whole group points at a global route instead of a cycle tab. */
  external?: string;
  links: StageLink[];
}

// Six legible work areas. Every existing cycle route is preserved so old
// bookmarks keep working; only the grouping/order changed.
const GROUPS: StageGroup[] = [
  {
    title: "نمای کلی",
    links: [{ suffix: "", label: "نمای کلی" }],
  },
  {
    title: "مدیریت موضوعات",
    links: [
      { suffix: "discovery", label: "کشف خودکار" },
      { suffix: "opportunities", label: "فرصت‌ها" },
      { suffix: "topics", label: "موضوعات" },
      { suffix: "approvals", label: "تأیید موضوعات" },
      { suffix: "selections/reels", label: "انتخاب ریلز" },
      { suffix: "selections/long-form", label: "انتخاب بلندمدت" },
    ],
  },
  {
    title: "ورودی دستی",
    links: [{ suffix: "inputs", label: "ورود منابع" }],
  },
  {
    title: "پایش",
    links: [{ suffix: "monitoring", label: "پایش فرآیند" }],
  },
  {
    title: "انتشار",
    external: "/publishing",
    links: [],
  },
  {
    title: "خروجی نهایی",
    links: [
      { suffix: "research", label: "پژوهش" },
      { suffix: "content", label: "بسته‌های محتوا" },
      { suffix: "quality", label: "کنترل کیفیت" },
    ],
  },
];

export function CycleTabs({ cycleId }: { cycleId: string }) {
  const pathname = usePathname();
  const base = `/cycles/${cycleId}`;
  const isActive = (href: string) =>
    href === base ? pathname === base : pathname === href || pathname.startsWith(`${href}/`);

  return (
    <nav className="cycle-tabs" aria-label="مراحل چرخه">
      {GROUPS.map((group) => (
        <div className="cycle-tab-group" role="group" aria-label={group.title} key={group.title}>
          <span className="cycle-tab-group-label">{group.title}</span>
          {group.external ? (
            <Link
              href={group.external}
              className={pathname.startsWith("/publishing") ? "cycle-tab is-active" : "cycle-tab"}
              aria-current={pathname.startsWith("/publishing") ? "page" : undefined}
            >
              وضعیت انتشار
            </Link>
          ) : null}
          {group.links.map((link) => {
            const href = link.suffix ? `${base}/${link.suffix}` : base;
            const active = isActive(href);
            return (
              <Link
                key={link.suffix || "overview"}
                href={href}
                className={active ? "cycle-tab is-active" : "cycle-tab"}
                aria-current={active ? "page" : undefined}
              >
                {link.label}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
