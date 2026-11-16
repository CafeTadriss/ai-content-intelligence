"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { suffix: "discovery", label: "کشف موضوع" },
  { suffix: "monitoring", label: "پایش" },
  { suffix: "topics", label: "موضوعات" },
  { suffix: "approvals", label: "تأیید موضوعات" },
  { suffix: "selections/reels", label: "انتخاب ریلز" },
  { suffix: "selections/long-form", label: "انتخاب بلندمدت" },
  { suffix: "research", label: "پژوهش" },
  { suffix: "content", label: "بسته‌های محتوا" },
  { suffix: "quality", label: "کنترل کیفیت" },
];

export function CycleTabs({ cycleId }: { cycleId: string }) {
  const pathname = usePathname();
  return (
    <nav className="cycle-tabs" aria-label="مراحل چرخه">
      {LINKS.map((link) => {
        const href = `/cycles/${cycleId}/${link.suffix}`;
        const active = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link key={link.suffix} href={href} className={active ? "cycle-tab is-active" : "cycle-tab"}>
            {link.label}
          </Link>
        );
      })}
    </nav>
  );
}
