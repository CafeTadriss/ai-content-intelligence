"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import {
  Activity,
  Compass,
  FileSearch,
  GraduationCap,
  Image as ImageIcon,
  LayoutDashboard,
  Library,
  PanelRightClose,
  PanelRightOpen,
  PenTool,
  RefreshCw,
  Rss,
  Send,
  ShieldCheck,
  Sparkles,
  Tags,
  Upload,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import { useShell } from "@/components/shell-provider";
import { Badge } from "@/components/ui";
import { roleLabel, roleTone } from "@/lib/auth";

interface NavLink {
  href: string;
  label: string;
  icon: LucideIcon;
  requires?: "editor" | "reviewer" | "admin";
}

interface NavGroup {
  title: string;
  links: NavLink[];
}

const GROUPS: NavGroup[] = [
  {
    title: "فضای کاری",
    links: [
      { href: "/", label: "داشبورد", icon: LayoutDashboard },
      { href: "/cycles", label: "چرخه‌های محتوا", icon: RefreshCw },
      { href: "/discovery", label: "کشف موضوعات", icon: Compass },
      { href: "/sources", label: "منابع ورودی", icon: Rss },
      { href: "/opportunities", label: "فرصت‌های محتوا", icon: Sparkles },
      { href: "/inputs", label: "ورودی دستی چندمنبعی", icon: Upload, requires: "editor" },
    ],
  },
  {
    title: "مدیریت محتوا",
    links: [
      { href: "/library", label: "کتابخانه محتوا", icon: Library },
      { href: "/research", label: "پژوهش‌ها", icon: FileSearch },
      { href: "/visual-studio", label: "استودیو تصاویر", icon: ImageIcon },
      { href: "/editorial-qc", label: "بازبینی و کنترل کیفیت", icon: ShieldCheck, requires: "reviewer" },
    ],
  },
  {
    title: "انتشار",
    links: [
      { href: "/publishing", label: "مدیریت انتشار", icon: Send },
      { href: "/blog/studio", label: "استودیو بلاگ", icon: PenTool, requires: "editor" },
      { href: "/blog", label: "بلاگ عمومی", icon: Rss },
    ],
  },
  {
    title: "تنظیمات",
    links: [
      { href: "/categories", label: "دسته‌ها و کلیدواژه‌ها", icon: Tags, requires: "editor" },
      { href: "/courses", label: "کاتالوگ دوره‌ها", icon: GraduationCap },
      { href: "/writer-config", label: "تنظیمات نویسندگان", icon: PenTool },
      { href: "/users", label: "مدیریت کاربران", icon: Users, requires: "admin" },
      { href: "/manage", label: "فضای کاری دسته‌ها", icon: Activity },
    ],
  },
];

const ADMIN_GROUP: NavGroup = {
  title: "مدیریت سیستم",
  links: [{ href: "/admin", label: "داشبورد مدیریت", icon: Activity }],
};

function isAllowed(link: NavLink, role: string, isAdmin: boolean): boolean {
  if (!link.requires) return true;
  if (isAdmin) return true;
  if (link.requires === "admin") return false;
  if (link.requires === "editor") return role === "editor" || role === "reviewer";
  return role === "reviewer" || role === "editor";
}

export function Sidebar() {
  const pathname = usePathname();
  const { user, authEnabled } = useAuth();
  const { collapsed, toggleCollapsed, mobileOpen, closeMobile } = useShell();

  useEffect(() => {
    closeMobile();
  }, [pathname, closeMobile]);

  const role = user?.role ?? "viewer";
  const isAdmin = Boolean(user?.is_admin);
  const groups = GROUPS.map((group) => ({
    ...group,
    links: group.links.filter((link) => isAllowed(link, role, isAdmin)),
  })).filter((group) => group.links.length > 0);
  if (isAdmin) groups.push(ADMIN_GROUP);

  return (
    <aside
      className={`sidebar${collapsed ? " is-collapsed" : ""}${mobileOpen ? " is-mobile-open" : ""}`}
      aria-label="ناوبری اصلی"
    >
      <div className="sidebar-brand-row">
        <Link href="/" className="brand" onClick={closeMobile}>
          <span className="brand-logo" aria-hidden="true">
            <img src="/brand/cafe-tadrees-logo.png" alt="" width={44} height={44} />
          </span>
          <span className="brand-copy">
            <strong>CaféTadris</strong>
            <small>هوش محتوا · Content Intelligence</small>
          </span>
        </Link>
        <button
          type="button"
          className="icon-button sidebar-collapse"
          onClick={toggleCollapsed}
          aria-label={collapsed ? "باز کردن نوار کناری" : "جمع کردن نوار کناری"}
          title={collapsed ? "باز کردن نوار کناری" : "جمع کردن نوار کناری"}
        >
          {collapsed ? <PanelRightOpen size={17} aria-hidden="true" /> : <PanelRightClose size={17} aria-hidden="true" />}
        </button>
        <button
          type="button"
          className="icon-button sidebar-close"
          onClick={closeMobile}
          aria-label="بستن منو"
          title="بستن منو"
        >
          <X size={18} aria-hidden="true" />
        </button>
      </div>

      <nav className="sidebar-nav" aria-label="ناوبری اصلی">
        {groups.map((group) => (
          <div className="nav-group" key={group.title}>
            <p className="nav-title">{group.title}</p>
            {group.links.map((link) => {
              const Icon = link.icon;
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
                    <Icon size={17} strokeWidth={1.9} />
                  </span>
                  <span className="nav-label">{link.label}</span>
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sidebar-foot">
        {user ? (
          <>
            <div className="sidebar-user">
              <div className="sidebar-user-copy">
                <strong>{user.full_name || user.username}</strong>
                <span className="muted small" dir="ltr">
                  @{user.username}
                </span>
              </div>
              <Badge tone={roleTone(user.role)}>{roleLabel(user.role)}</Badge>
              {user.category_ids && !user.is_admin ? (
                <p className="muted small sidebar-user-scope">
                  {user.category_ids.length > 0
                    ? `${user.category_ids.length} دسته تحت مدیریت`
                    : "بدون دسته تخصیص‌یافته"}
                </p>
              ) : null}
            </div>
            <div className="sidebar-connection">
              <span className="live-dot" aria-hidden="true" />
              <span>اتصال به سرور برقرار است</span>
            </div>
          </>
        ) : (
          <div className="sidebar-connection">
            <span className="live-dot" aria-hidden="true" />
            <span>{authEnabled ? "نشست نامعتبر" : "حالت توسعه (بدون احراز هویت)"}</span>
          </div>
        )}
      </div>
    </aside>
  );
}
