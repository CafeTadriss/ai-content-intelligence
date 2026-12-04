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
  cancelled: "لغو‌شده",
  active: "فعال",
  merged: "ادغام‌شده",
  archived: "بایگانی‌شده",
};

export const CATEGORY_LABELS: Record<string, string> = {
  ai: "هوش مصنوعی",
  academic: "آکادمیک",
};

/** Persian labels for the research-brief validation state. */
export const VALIDATION_STATUS_LABELS: Record<string, string> = {
  validated: "تأییدشده",
  needs_review: "نیازمند بازبینی",
  unvalidated: "اعتبارسنجی‌نشده",
};

/** Persian labels for the image asset lifecycle. */
export const IMAGE_ASSET_STATUS_LABELS: Record<string, string> = {
  ready: "آماده",
  selected: "انتخاب‌شده",
  archived: "بایگانی‌شده",
};

/** Persian labels for persisted publication state. */
export const PUBLICATION_STATUS_LABELS: Record<string, string> = {
  unpublished: "منتشرنشده",
  export_ready: "آماده‌ی خروجی",
  published: "منتشرشده",
  publish_failed: "انتشار ناموفق",
};

/** Persian labels for deterministic QC dimensions. */
export const QUALITY_DIMENSION_LABELS: Record<string, string> = {
  language: "زبان فارسی",
  tone: "لحن و مخاطب",
  length: "طول محتوا",
  template: "قالب کانال",
  urls: "ردیابی نشانی‌ها",
  research: "وفاداری به پژوهش",
  duplicate: "محتوای تکراری",
  claims: "ادعاهای اغراق‌آمیز",
  academic_safety: "ایمنی آکادمیک",
  category: "دسته‌بندی",
  channel: "کانال",
};

export const LONG_FORM_LABELS: Record<string, string> = {
  high: "مناسب بلندمدت",
  medium: "تا حدی مناسب",
  low: "نامناسب بلندمدت",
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

export function faDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${faNumber(Math.max(0, Math.round(seconds)))} ثانیه`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return rest > 0 ? `${faNumber(minutes)} دقیقه و ${faNumber(rest)} ثانیه` : `${faNumber(minutes)} دقیقه`;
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

export const PROVIDER_LABELS: Record<string, string> = {
  duckduckgo: "وب · DuckDuckGo",
  web: "صفحه وب",
  web_search: "جست‌وجوی وب",
  youtube: "یوتیوب",
  youtube_latest: "یوتیوب · تازه‌ترین",
  youtube_popular: "یوتیوب · محبوب",
  rss: "فید RSS",
  manual: "ورودی دستی",
  input: "منبع ورودی",
  fake: "منبع آزمایشی",
  unknown: "نامشخص",
};

export function providerLabel(provider: string | null | undefined): string {
  if (!provider) return PROVIDER_LABELS.unknown ?? "نامشخص";
  return PROVIDER_LABELS[provider.toLowerCase()] ?? provider;
}

export function providerTone(provider: string | null | undefined): Tone {
  const key = (provider ?? "").toLowerCase();
  if (key === "youtube" || key.startsWith("youtube_")) return "rose";
  if (key === "rss") return "green";
  if (key === "manual") return "violet";
  if (key === "duckduckgo" || key === "web" || key === "web_search") return "sky";
  return "neutral";
}

export function sourceProvider(metadata: Record<string, unknown>): string | null {
  const value = metadata.provider;
  return typeof value === "string" && value.trim() ? value : null;
}

export const TOOL_HEALTH_LABELS: Record<string, string> = {
  ok: "سالم",
  degraded: "ناقص",
  unavailable: "در دسترس نیست",
  not_configured: "تنظیم‌نشده",
};

export function toolHealthTone(status: string): Tone {
  if (status === "ok") return "green";
  if (status === "degraded") return "amber";
  if (status === "not_configured") return "violet";
  if (status === "unavailable") return "red";
  return "neutral";
}

export const WORKFLOW_TYPE_LABELS: Record<string, string> = {
  discovery: "کشف موضوع",
  research: "پژوهش",
  content_generation: "تولید محتوا",
  quality_check: "کنترل کیفیت",
};

export function workflowTypeLabel(value: string | null | undefined): string {
  if (!value) return "—";
  return WORKFLOW_TYPE_LABELS[value] ?? value;
}

export const SUBMISSION_STATUS_LABELS: Record<string, string> = {
  empty: "بدون مورد",
  processing: "در حال پردازش",
  partial: "پردازش ناقص",
  failed: "ناموفق",
  completed: "تکمیل‌شده",
};

export function submissionStatusTone(value: string): Tone {
  switch (value) {
    case "completed":
      return "green";
    case "partial":
      return "amber";
    case "failed":
      return "red";
    case "processing":
      return "sky";
    default:
      return "neutral";
  }
}

export const SOURCE_TYPE_LABELS: Record<string, string> = {
  web: "صفحه وب",
  youtube: "یوتیوب",
  text: "متن آزاد",
  pdf: "فایل PDF",
  rss: "فید RSS",
};

export const INPUT_METHOD_LABELS: Record<string, string> = {
  manual: "ورود دستی",
  automated: "کشف خودکار",
};

export const PROCESSING_STATUS_LABELS: Record<string, string> = {
  pending: "در انتظار پردازش",
  processing: "در حال پردازش",
  success: "پردازش‌شده",
  partial_success: "پردازش ناقص",
  failed: "ناموفق",
  no_extractable_text: "بدون متن قابل استخراج",
  unavailable: "در دسترس نیست",
  duplicate: "تکراری",
};

export function sourceTypeTone(value: string): Tone {
  switch (value) {
    case "web":
      return "sky";
    case "youtube":
      return "rose";
    case "text":
      return "violet";
    case "pdf":
      return "amber";
    case "rss":
      return "green";
    default:
      return "neutral";
  }
}

export function inputMethodTone(value: string): Tone {
  switch (value) {
    case "manual":
      return "sky";
    case "automated":
      return "violet";
    default:
      return "neutral";
  }
}

export function processingStatusTone(value: string): Tone {
  switch (value) {
    case "success":
      return "green";
    case "partial_success":
    case "no_extractable_text":
      return "amber";
    case "failed":
    case "unavailable":
      return "red";
    case "processing":
      return "sky";
    case "duplicate":
      return "violet";
    case "pending":
    default:
      return "neutral";
  }
}

export const DISCOVERY_SOURCE_LABELS: Record<string, string> = {
  youtube_latest: "یوتیوب تازه‌ترین",
  youtube_popular: "یوتیوب محبوب",
  web_search: "جست‌وجوی وب",
  rss: "فید RSS",
};

export const DISCOVERY_SOURCE_ORDER = ["youtube_latest", "youtube_popular", "web_search", "rss"] as const;

export const TRIGGER_LABELS: Record<string, string> = {
  manual: "دستی",
  scheduled: "زمان‌بندی‌شده",
};

export const FREQUENCY_LABELS: Record<string, string> = {
  daily: "روزانه",
  weekly: "هفتگی",
  monthly: "ماهانه",
};

export const RSS_STATUS_LABELS: Record<string, string> = {
  ok: "سالم",
  not_modified: "بدون تغییر",
  error: "خطا",
};

export const SKIP_REASON_LABELS: Record<string, string> = {
  not_due: "سررسید نشده",
  disabled: "غیرفعال",
  active_run: "اجرای فعال",
  no_sources: "بدون منبع فعال",
};

export function rssStatusTone(value: string | null | undefined): Tone {
  switch (value) {
    case "ok":
      return "green";
    case "not_modified":
      return "neutral";
    case "error":
      return "red";
    default:
      return "neutral";
  }
}
