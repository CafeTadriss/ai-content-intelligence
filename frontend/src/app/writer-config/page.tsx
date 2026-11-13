"use client";

import { Badge, Card, EmptyState, ErrorState, InlineAlert, LoadingBlock, PageHeader, SectionCard, StatCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { CHANNEL_LABELS, CATEGORY_LABELS, faNumber, labelOf } from "@/lib/format";
import type { PromptFile, WriterConfig, WriterConfigPage } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const PROMPT_LABELS: Record<string, string> = {
  telegram_ai: "تلگرام هوش مصنوعی",
  telegram_academic: "تلگرام آکادمیک",
  reels: "ریلز اینستاگرام",
  blog: "بلاگ",
  youtube: "یوتیوب",
};

export default function WriterConfigPage() {
  const config = useResource<WriterConfigPage>("writer-config", () => apiGet<WriterConfigPage>("/writer-config"));

  if (config.loading) return <LoadingBlock label="در حال خواندن پیکربندی نویسنده‌ها…" />;
  if (config.error) return <ErrorState message={config.error} retry={config.reload} />;
  if (!config.data) return <EmptyState title="پیکربندی پیدا نشد" />;

  const data = config.data;
  const promptFileCount =
    data.shared_prompt_files.length + data.writers.reduce((sum, writer) => sum + writer.prompt_files.length, 0);

  return (
    <>
      <PageHeader
        title="پیکربندی نویسنده‌ها"
        subtitle="پنج نویسنده مستقل با پرامپت‌های نسخه‌دار، اسکیمای خروجی و اعتبارسنج اختصاصی. این صفحه فقط‌خواندنی است."
        actions={<Badge tone="sky">نسخه پرامپت {faNumber(1)}</Badge>}
      />

      <InlineAlert tone="info" title="منبع پیکربندی">
        ارائه‌دهنده و مدل از متغیرهای محیطی <span className="mono">LLM_PROVIDER</span> و <span className="mono">LLM_MODEL</span> خوانده می‌شوند.
        برای تغییر پرامپت، فایل‌های <span className="mono">prompts/</span> را ویرایش و نسخه را به‌روزرسانی کنید؛ سپس سرویس را دوباره راه‌اندازی کنید.
      </InlineAlert>

      <div className="stat-grid stat-grid-4">
        <StatCard label="ارائه‌دهنده LLM" value={data.provider} tone="sky" hint="قابل تعویض و مستقل از کد" />
        <StatCard label="مدل" value={data.model} tone="violet" hint="خروجی ساختاریافته" />
        <StatCard label="نویسنده‌ها" value={data.writers.length} tone="green" hint="۴ کانال، ۵ نویسنده" />
        <StatCard label="فایل‌های پرامپت" value={promptFileCount} tone="amber" hint="شامل پرامپت‌های مشترک" />
      </div>

      <SectionCard title="پرامپت‌های مشترک" description="قواعد پایه فارسی، لحن، ساختار و ایمنی که همه نویسنده‌ها استفاده می‌کنند.">
        {data.shared_prompt_files.length === 0 ? (
          <EmptyState title="فایل مشترکی یافت نشد" description="پوشه base/prompts خالی است." />
        ) : (
          <PromptFileTable files={data.shared_prompt_files} />
        )}
      </SectionCard>

      <SectionCard title="نویسنده‌های کانال" description="هر کانال نویسنده، پرامپت، دما و سقف توکن مستقل دارد.">
        {data.writers.length === 0 ? (
          <EmptyState title="نویسنده‌ای ثبت نشده" />
        ) : (
          <div className="writer-grid">
            {data.writers.map((writer) => (
              <WriterCard key={writer.prompt_name} writer={writer} />
            ))}
          </div>
        )}
      </SectionCard>
    </>
  );
}

function WriterCard({ writer }: { writer: WriterConfig }) {
  return (
    <Card className="package-card">
      <div className="package-head">
        <div>
          <Badge tone={channelToneName(writer.channel)}>{labelOf(CHANNEL_LABELS, writer.channel)}</Badge>
          <h3>{PROMPT_LABELS[writer.prompt_name] ?? writer.prompt_name}</h3>
          <span className="mono tiny">{writer.prompt_name}</span>
        </div>
        <Badge tone="neutral">v{faNumber(writer.prompt_version)}</Badge>
      </div>

      <div className="key-grid key-grid-one">
        <div className="key-value">
          <span>دسته</span>
          <strong>{writer.category ? labelOf(CATEGORY_LABELS, writer.category) : "مشترک هر دو دسته"}</strong>
        </div>
        <div className="key-value">
          <span>دما</span>
          <strong className="mono">{faNumber(writer.temperature.toFixed(2))}</strong>
        </div>
        <div className="key-value">
          <span>سقف توکن خروجی</span>
          <strong className="mono">{faNumber(writer.max_output_tokens)}</strong>
        </div>
        <div className="key-value">
          <span>مدل</span>
          <strong className="mono">{writer.model}</strong>
        </div>
      </div>

      <div>
        <p className="field-label">فایل‌های پرامپت</p>
        <PromptFileTable files={writer.prompt_files} compact />
      </div>
    </Card>
  );
}

function PromptFileTable({ files, compact = false }: { files: PromptFile[]; compact?: boolean }) {
  return (
    <ul className="prompt-file-list">
      {files.map((file) => (
        <li key={file.path}>
          <span className="mono">{file.path}</span>
          <span className="inline-between">
            {!compact ? <span className="muted tiny">{faNumber(file.characters)} نویسه</span> : null}
            <span className="checksum" title={file.checksum}>{file.checksum.slice(0, 10)}…</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function channelToneName(channel: string): "sky" | "rose" | "amber" | "violet" | "neutral" {
  if (channel === "telegram") return "sky";
  if (channel === "instagram_reels") return "rose";
  if (channel === "blog") return "amber";
  if (channel === "youtube") return "violet";
  return "neutral";
}
