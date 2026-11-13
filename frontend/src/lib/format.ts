import type { Channel } from "./types";

const FA_DIGITS = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

export function faNumber(value: number | string): string {
  return String(value).replace(/\d/g, (digit) => FA_DIGITS[Number(digit)] ?? digit);
}

export function faPercent(value: number, total: number): string {
  if (total <= 0) return "۰٪";
  return `${faNumber(Math.round((value / total) * 100))}٪`;
}

export function faDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("fa-IR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export const CHANNEL_LABELS: Record<string, string> = {
  telegram: "تلگرام",
  instagram_reels: "ریلز اینستاگرام",
  blog: "بلاگ",
  youtube: "یوتیوب",
};

export const CHANNEL_ORDER: Channel[] = ["telegram", "instagram_reels", "blog", "youtube"];

export const STATUS_LABELS: Record<string, string> = {
  pending: "در انتظار",
  running: "در حال اجرا",
  completed: "تکمیل‌شده",
  partial: "ناقص",
  failed: "ناموفق",
  discovered: "کشف‌شده",
  scored: "امتیازدهی‌شده",
  pending_approval: "در انتظار تأیید",
  approved: "تأییدشده",
  rejected: "ردشده",
  needs_review: "نیازمند بازبینی",
  generating: "در حال تولید",
  generated: "تولیدشده",
  review: "در حال بازبینی",
  changes_requested: "نیازمند اصلاح",
  passed: "قبول",
  skipped: "ردشده/رد شده",
  draft: "پیش‌نویس",
  submitted: "ثبت‌شده",
};

export const CATEGORY_LABELS: Record<string, string> = {
  ai: "هوش مصنوعی",
  academic: "آکادمیک",
};

export const DECISION_LABELS: Record<string, string> = {
  approved: "تأیید",
  rejected: "رد",
  needs_review: "نیازمند بازبینی",
  changes_requested: "درخواست اصلاح",
};

export function labelOf(map: Record<string, string>, value: string | null | undefined): string {
  if (!value) return "—";
  return map[value] ?? value;
}

export function truncate(value: string, max = 140): string {
  if (value.length <= max) return value;
  return `${value.slice(0, max - 1).trimEnd()}…`;
}

export type Tone = "neutral" | "green" | "amber" | "red" | "sky" | "rose" | "violet";

export function channelTone(channel: string): Tone {
  switch (channel) {
    case "telegram":
      return "sky";
    case "instagram_reels":
      return "rose";
    case "blog":
      return "amber";
    case "youtube":
      return "violet";
    default:
      return "neutral";
  }
}

export function statusTone(status: string): Tone {
  if (["approved", "completed", "passed", "submitted", "generated"].includes(status)) return "green";
  if (["failed", "rejected"].includes(status)) return "red";
  if (["running", "generating", "review"].includes(status)) return "amber";
  if (["partial", "needs_review", "changes_requested"].includes(status)) return "amber";
  return "neutral";
}
