"use client";

import { useEffect, useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, InlineAlert, LoadingBlock, PageHeader, SectionCard, StatCard } from "@/components/ui";
import { apiGet, apiPost, apiPut, errorMessage } from "@/lib/api";
import { CHANNEL_LABELS, CATEGORY_LABELS, faNumber, labelOf } from "@/lib/format";
import type { ImageProviderConfig, PromptFile, RuntimeLimits, WriterConfig, WriterConfigPage } from "@/lib/types";
import { useResource } from "@/lib/use-api";
import type { ResourceState } from "@/lib/use-api";

const PROMPT_LABELS: Record<string, string> = {
  telegram_ai: "تلگرام هوش مصنوعی",
  telegram_academic: "تلگرام آکادمیک",
  reels: "ریلز اینستاگرام",
  blog: "بلاگ",
  youtube: "یوتیوب",
};

export default function WriterConfigPage() {
  const config = useResource<WriterConfigPage>("writer-config", () => apiGet<WriterConfigPage>("/writer-config"));
  const limits = useResource<RuntimeLimits>("writer-config:limits", () =>
    apiGet<RuntimeLimits>("/writer-config/limits"),
  );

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

      <LimitsEditor limits={limits} />

      <ImageProviderSettings />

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

const LIMIT_LABELS: Array<{ key: string; label: string; hint: string }> = [
  { key: "discovery_target_ai", label: "هدف کشف هوش مصنوعی", hint: "تعداد کاندید موردنیاز در هر چرخه" },
  { key: "discovery_target_academic", label: "هدف کشف آکادمیک", hint: "تعداد کاندید موردنیاز در هر چرخه" },
  { key: "discovery_results_per_keyword", label: "نتیجه به‌ازای هر کلیدواژه", hint: "برای آزمون سریع‌تر کوچک کنید" },
  { key: "discovery_max_queries_per_category", label: "حداکثر جست‌وجو در هر دسته", hint: "سقف کوئری‌های هر دسته" },
  { key: "approval_target_ai", label: "تأیید موردنیاز هوش مصنوعی", hint: "پیش‌فرض ۱۵" },
  { key: "approval_target_academic", label: "تأیید موردنیاز آکادمیک", hint: "پیش‌فرض ۱۵" },
  { key: "reels_target_ai", label: "انتخاب ریلز هوش مصنوعی", hint: "پیش‌فرض ۷" },
  { key: "reels_target_academic", label: "انتخاب ریلز آکادمیک", hint: "پیش‌فرض ۷" },
  { key: "long_form_target_ai", label: "انتخاب بلندمدت هوش مصنوعی", hint: "پیش‌فرض ۷" },
  { key: "long_form_target_academic", label: "انتخاب بلندمدت آکادمیک", hint: "پیش‌فرض ۷" },
  { key: "discovery_processes", label: "فرایندهای کشف", hint: "تعداد پردازش هم‌زمان (۱ تا ۸)" },
  { key: "content_processes", label: "فرایندهای تولید محتوا", hint: "تعداد پردازش هم‌زمان (۱ تا ۸)" },
];

function LimitsEditor({ limits }: { limits: ResourceState<RuntimeLimits> }) {
  const [values, setValues] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (limits.data) setValues(limits.data.values);
  }, [limits.data]);

  async function save() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiPut<RuntimeLimits>("/writer-config/limits", values);
      setValues(updated.values);
      setNotice("محدودیت‌ها ذخیره شد؛ از چرخه بعدی اعمال می‌شوند.");
      limits.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (limits.loading) return <LoadingBlock label="در حال خواندن محدودیت‌های اجرا…" />;
  if (limits.error) return <ErrorState message={limits.error} retry={limits.reload} />;

  return (
    <SectionCard
      title="محدودیت‌های اجرا (برای آزمون)"
      description="تعداد کشف، تأیید، انتخاب و پردازش‌های هم‌زمان را بدون تغییر کد تنظیم کنید."
      action={
        <button type="button" className="button" onClick={save} disabled={busy}>
          ذخیره محدودیت‌ها
        </button>
      }
    >
      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="ذخیره شد">{notice}</InlineAlert> : null}
      <div className="form-grid">
        {LIMIT_LABELS.map((item) => {
          const bounds = limits.data?.bounds[item.key];
          return (
            <Field key={item.key} label={item.label} hint={item.hint}>
              <input
                type="number"
                min={bounds?.[0] ?? 1}
                max={bounds?.[1] ?? 500}
                value={values[item.key] ?? 0}
                onChange={(event) =>
                  setValues((current) => ({ ...current, [item.key]: Number(event.target.value) || 0 }))
                }
              />
            </Field>
          );
        })}
      </div>
    </SectionCard>
  );
}

const PROVIDER_TYPE_LABELS: Record<string, string> = {
  openai_images: "سازگار با OpenAI",
  mock: "آزمایشی (Mock)",
};

interface ImageProviderDraft {
  name: string;
  provider_type: string;
  base_url: string;
  model_name: string;
  api_key_env_var: string;
  is_active: boolean;
}

function ImageProviderSettings() {
  const providers = useResource<ImageProviderConfig[]>("settings:image-providers", () =>
    apiGet<ImageProviderConfig[]>("/settings/image-providers"),
  );
  const [draft, setDraft] = useState<ImageProviderDraft>({
    name: "",
    provider_type: "openai_images",
    base_url: "https://api.openai.com/v1",
    model_name: "gpt-image-1",
    api_key_env_var: "IMAGE_API_KEY",
    is_active: true,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function submit(action: () => Promise<unknown>, successMessage: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(successMessage);
      providers.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function createProvider() {
    void submit(
      () => apiPost<ImageProviderConfig>("/settings/image-providers", draft),
      "پیکربندی تولید تصویر ذخیره شد.",
    );
  }

  function updateProvider(config: ImageProviderConfig, changes: Record<string, unknown>) {
    void submit(
      () => apiPut<ImageProviderConfig>(`/settings/image-providers/${config.id}`, changes),
      "پیکربندی به‌روزرسانی شد.",
    );
  }

  return (
    <SectionCard
      title="تنظیمات تولید تصویر"
      description="ارائه‌دهنده، آدرس پایه و مدل تولید تصویر را بدون تغییر کد مدیریت کنید. کلید API در پایگاه‌داده ذخیره نمی‌شود؛ فقط نام متغیر محیطی آن نگه‌داری می‌شود."
      action={
        <button type="button" className="button" onClick={createProvider} disabled={busy || !draft.name.trim()}>
          افزودن پیکربندی
        </button>
      }
    >
      <InlineAlert tone="info" title="کلید API فقط از env خوانده می‌شود">
        سریع‌ترین راه: در فایل <span className="mono">.env</span> مقدار <span className="mono">IMAGE_API_KEY</span> و
        در صورت نیاز <span className="mono">IMAGE_PROVIDER_BASE_URL</span> و{" "}
        <span className="mono">IMAGE_MODEL_NAME</span> را تنظیم و سرویس بک‌اند را دوباره بسازید. حتی بدون رکورد در
        پایگاه‌داده، تولید تصویر از همین متغیرها استفاده می‌کند. اگر پیکربندی را همین‌جا تعریف کنید، فقط «نامِ» متغیر
        محیطیِ کلید ذخیره می‌شود و مقدار واقعی هنگام فراخوانی از env خوانده می‌شود.
      </InlineAlert>
      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="ذخیره شد">{notice}</InlineAlert> : null}

      {providers.loading ? <LoadingBlock label="در حال خواندن پیکربندی‌های تصویر…" /> : null}
      {providers.error ? <ErrorState message={providers.error} retry={providers.reload} /> : null}
      {providers.data && providers.data.length === 0 ? (
        <EmptyState
          title="پیکربندی‌ای ثبت نشده"
          description="با متغیرهای IMAGE_* در .env یا با افزودن یک پیکربندی در همین بخش، تولید تصویر فعال می‌شود."
        />
      ) : null}
      {providers.data && providers.data.length > 0 ? (
        <div className="writer-grid">
          {providers.data.map((config) => (
            <ProviderRow
              key={config.id}
              config={config}
              busy={busy}
              onSave={(changes) => updateProvider(config, changes)}
            />
          ))}
        </div>
      ) : null}

      <div className="form-grid">
        <Field label="نام پیکربندی" hint="مثلاً avalai-images">
          <input
            type="text"
            value={draft.name}
            onChange={(event) => setDraft((current) => ({ ...current, name: event.target.value }))}
          />
        </Field>
        <Field label="نوع ارائه‌دهنده">
          <select
            value={draft.provider_type}
            onChange={(event) => setDraft((current) => ({ ...current, provider_type: event.target.value }))}
          >
            {Object.entries(PROVIDER_TYPE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="آدرس پایه" hint="مثلاً https://api.openai.com/v1">
          <input
            type="text"
            value={draft.base_url}
            onChange={(event) => setDraft((current) => ({ ...current, base_url: event.target.value }))}
          />
        </Field>
        <Field label="مدل تصویر" hint="مثلاً gpt-image-1">
          <input
            type="text"
            value={draft.model_name}
            onChange={(event) => setDraft((current) => ({ ...current, model_name: event.target.value }))}
          />
        </Field>
        <Field label="متغیر محیطی کلید" hint="فقط نام متغیر؛ مثلاً IMAGE_API_KEY">
          <input
            type="text"
            value={draft.api_key_env_var}
            onChange={(event) => setDraft((current) => ({ ...current, api_key_env_var: event.target.value }))}
          />
        </Field>
        <Field label="فعال" hint="فقط یک پیکربندی فعال می‌تواند باشد">
          <input
            type="checkbox"
            checked={draft.is_active}
            onChange={(event) => setDraft((current) => ({ ...current, is_active: event.target.checked }))}
          />
        </Field>
      </div>
    </SectionCard>
  );
}

function ProviderRow({
  config,
  busy,
  onSave,
}: {
  config: ImageProviderConfig;
  busy: boolean;
  onSave: (changes: Record<string, unknown>) => void;
}) {
  const [baseUrl, setBaseUrl] = useState(config.base_url);
  const [modelName, setModelName] = useState(config.model_name);
  const [envVar, setEnvVar] = useState(config.api_key_env_var);

  return (
    <Card className="package-card">
      <div className="package-head">
        <div>
          <Badge tone={config.is_active ? "green" : "neutral"}>{config.is_active ? "فعال" : "غیرفعال"}</Badge>
          <h3>{config.name}</h3>
          <span className="mono tiny">{PROVIDER_TYPE_LABELS[config.provider_type] ?? config.provider_type}</span>
        </div>
        {!config.is_active ? (
          <button
            type="button"
            className="button"
            disabled={busy}
            onClick={() => onSave({ is_active: true })}
          >
            فعال‌سازی
          </button>
        ) : null}
      </div>

      {config.provider_type !== "mock" ? (
        <div className="form-grid">
          <Field label="آدرس پایه">
            <input type="text" value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} />
          </Field>
          <Field label="مدل تصویر">
            <input type="text" value={modelName} onChange={(event) => setModelName(event.target.value)} />
          </Field>
          <Field label="متغیر محیطی کلید" hint="فقط نام متغیر؛ مقدار واقعی در env می‌ماند">
            <input type="text" value={envVar} onChange={(event) => setEnvVar(event.target.value)} />
          </Field>
          <Field label="ذخیره تغییرات">
            <button
              type="button"
              className="button"
              disabled={busy}
              onClick={() => onSave({ base_url: baseUrl, model_name: modelName, api_key_env_var: envVar })}
            >
              ذخیره
            </button>
          </Field>
        </div>
      ) : (
        <p className="muted tiny">پیکربندی آزمایشی: تصویر نمونه تولید می‌کند و به کلید نیازی ندارد.</p>
      )}
    </Card>
  );
}
