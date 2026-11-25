"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

interface StageLink {
  suffix: string;
  label: string;
}

interface StageGroup {
  title: string;
  links: StageLink[];
}

// The routes are unchanged (bookmarks keep working); the grouping only makes
// the pipeline stages legible: input/discovery → curation → production → publish.
const GROUPS: StageGroup[] = [
  {
    title: "ورودی و کشف",
    links: [
      { suffix: "discovery", label: "کشف موضوع" },
      { suffix: "monitoring", label: "پایش" },
    ],
  },
  {
    title: "گزینش",
    links: [
      { suffix: "topics", label: "موضوعات" },
      { suffix: "approvals", label: "تأیید موضوعات" },
      { suffix: "selections/reels", label: "انتخاب ریلز" },
      { suffix: "selections/long-form", label: "انتخاب بلندمدت" },
    ],
  },
  {
    title: "تولید",
    links: [
      { suffix: "research", label: "پژوهش" },
      { suffix: "content", label: "بسته‌های محتوا" },
      { suffix: "quality", label: "کنترل کیفیت" },
    ],
  },
];

export function CycleTabs({ cycleId }: { cycleId: string }) {
  const pathname = usePathname();
  const isActive = (href: string) => pathname === href || pathname.startsWith(`${href}/`);

  return (
    <nav className="cycle-tabs" aria-label="مراحل چرخه">
      {GROUPS.map((group) => (
        <div className="cycle-tab-group" role="group" aria-label={group.title} key={group.title}>
          <span className="cycle-tab-group-label">{group.title}</span>
          {group.links.map((link) => {
            const href = `/cycles/${cycleId}/${link.suffix}`;
            const active = isActive(href);
            return (
              <Link
                key={link.suffix}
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
      <div className="cycle-tab-group" role="group" aria-label="انتشار">
        <span className="cycle-tab-group-label">انتشار</span>
        <Link href="/publishing" className="cycle-tab">
          وضعیت انتشار
        </Link>
      </div>
    </nav>
  );
}
