"use client";

import { useEffect, useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, InlineAlert, LoadingBlock, PageHeader, SectionCard, StatCard } from "@/components/ui";
import { apiGet, apiPost, apiPut, errorMessage } from "@/lib/api";
import { CHANNEL_LABELS, CATEGORY_LABELS, faNumber, labelOf } from "@/lib/format";
import type { ImageProviderConfig, PromptFile, RuntimeLimits, SearchConfig, WriterConfig, WriterConfigPage } from "@/lib/types";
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
        title="تنظیمات"
        subtitle="محدودیت‌های اجرا، تولید تصویر و پیکربندی نویسنده‌ها در یک جا. پیکربندی نویسنده‌ها فقط‌خواندنی است و از فایل‌های نسخه‌دار خوانده می‌شود."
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

      <SearchProviderSettings search={data.search} />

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

const LIMIT_LABELS: Record<string, { label: string; hint: string }> = {
  // کشف موضوع
  discovery_target_ai: { label: "هدف کشف هوش مصنوعی", hint: "تعداد کاندید موردنیاز در هر چرخه" },
  discovery_target_academic: { label: "هدف کشف آکادمیک", hint: "تعداد کاندید موردنیاز در هر چرخه" },
  discovery_target_default: { label: "هدف کشف دسته‌های تازه", hint: "برای هر دسته تازه افزوده‌شده" },
  discovery_results_per_keyword: { label: "نتیجه به‌ازای هر کلیدواژه", hint: "برای آزمون سریع‌تر کوچک کنید" },
  discovery_max_queries_per_category: { label: "حداکثر جست‌وجو در هر دسته", hint: "سقف کوئری‌های هر دسته" },
  // تأیید موضوع
  approval_target_ai: { label: "تأیید موردنیاز هوش مصنوعی", hint: "پیش‌فرض ۱۵" },
  approval_target_academic: { label: "تأیید موردنیاز آکادمیک", hint: "پیش‌فرض ۱۵" },
  approval_target_default: { label: "تأیید موردنیاز دسته‌های تازه", hint: "پیش‌فرض ۱۵" },
  // اهداف کانال‌ها
  reels_target_ai: { label: "انتخاب ریلز هوش مصنوعی", hint: "پیش‌فرض ۷" },
  reels_target_academic: { label: "انتخاب ریلز آکادمیک", hint: "پیش‌فرض ۷" },
  reels_target_default: { label: "انتخاب ریلز دسته‌های تازه", hint: "پیش‌فرض ۷" },
  long_form_target_ai: { label: "انتخاب بلندمدت هوش مصنوعی", hint: "پیش‌فرض ۷" },
  long_form_target_academic: { label: "انتخاب بلندمدت آکادمیک", hint: "پیش‌فرض ۷" },
  long_form_target_default: { label: "انتخاب بلندمدت دسته‌های تازه", hint: "پیش‌فرض ۷" },
  // پژوهش و جست‌وجو
  research_max_supplementary_queries: { label: "جست‌وجوی مکمل پژوهش", hint: "۰ = خاموش؛ برای پر کردن شکاف‌ها" },
  search_max_credits_per_run: { label: "اعتبار جست‌وجو در هر اجرا", hint: "۰ = جست‌وجوی پرداختی خاموش" },
  source_cache_ttl_days: { label: "ماندگاری کش منابع (روز)", hint: "اعتبار نتایج ذخیره‌شده" },
  // اجرای موازی
  discovery_processes: { label: "فرایندهای کشف", hint: "تعداد پردازش هم‌زمان (۱ تا ۸)" },
  content_processes: { label: "فرایندهای تولید محتوا", hint: "تعداد پردازش هم‌زمان (۱ تا ۸)" },
};

const LIMIT_GROUPS: Array<{ title: string; description: string; keys: string[] }> = [
  {
    title: "کشف موضوع",
    description: "تعداد کاندیدهایی که هر چرخه کشف می‌کند.",
    keys: [
      "discovery_target_ai",
      "discovery_target_academic",
      "discovery_target_default",
      "discovery_results_per_keyword",
      "discovery_max_queries_per_category",
    ],
  },
  {
    title: "تأیید موضوع",
    description: "سقف تأیید سردبیر در هر دسته؛ اهداف هدف‌اند نه گارد سخت.",
    keys: ["approval_target_ai", "approval_target_academic", "approval_target_default"],
  },
  {
    title: "انتخاب کانال‌ها",
    description: "اهداف ریلز و تولید بلند برای هر دسته.",
    keys: [
      "reels_target_ai",
      "reels_target_academic",
      "reels_target_default",
      "long_form_target_ai",
      "long_form_target_academic",
      "long_form_target_default",
    ],
  },
  {
    title: "پژوهش و جست‌وجو",
    description: "سقف‌های پژوهش پیش‌رونده، اعتبار جست‌وجو و کش منابع.",
    keys: ["research_max_supplementary_queries", "search_max_credits_per_run", "source_cache_ttl_days"],
  },
  {
    title: "اجرای موازی",
    description: "تعداد پردازش هم‌زمان کشف و تولید؛ ۱ یعنی ترتیبی.",
    keys: ["discovery_processes", "content_processes"],
  },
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

  const known = new Set(LIMIT_GROUPS.flatMap((group) => group.keys));
  // Keys the backend knows but this UI has not grouped yet — always rendered.
  const rest = Object.keys(limits.data?.values ?? {}).filter((key) => !known.has(key));

  return (
    <SectionCard
      title="محدودیت‌های اجرا"
      description="همه‌ی سقف‌های اجرا بدون تغییر کد تنظیم می‌شوند و بلافاصله در پایگاه‌داده ذخیره می‌شوند."
      action={
        <button type="button" className="button" onClick={save} disabled={busy}>
          ذخیره محدودیت‌ها
        </button>
      }
    >
      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="ذخیره شد">{notice}</InlineAlert> : null}
      {LIMIT_GROUPS.map((group) => (
        <div key={group.title} className="limit-group">
          <h3 className="limit-group-title">{group.title}</h3>
          <p className="muted tiny">{group.description}</p>
          <div className="form-grid">
            {group.keys.map((key) => {
              const meta = LIMIT_LABELS[key];
              const bounds = limits.data?.bounds[key];
              return (
                <Field
                  key={key}
                  label={meta?.label ?? key}
                  hint={
                    bounds && bounds.length === 2
                      ? `محدوده: ${faNumber(bounds[0] ?? 0)} تا ${faNumber(bounds[1] ?? 0)}`
                      : meta?.hint
                  }
                >
                  <input
                    type="number"
                    min={bounds?.[0] ?? 1}
                    max={bounds?.[1] ?? 500}
                    value={values[key] ?? 0}
                    onChange={(event) =>
                      setValues((current) => ({ ...current, [key]: Number(event.target.value) || 0 }))
                    }
                  />
                </Field>
              );
            })}
          </div>
        </div>
      ))}
      {rest.length > 0 ? (
        <div className="limit-group">
          <h3 className="limit-group-title">سایر</h3>
          <div className="form-grid">
            {rest.map((key) => {
              const bounds = limits.data?.bounds[key];
              return (
                <Field
                  key={key}
                  label={key}
                  hint={bounds && bounds.length === 2 ? `محدوده: ${faNumber(bounds[0] ?? 0)} تا ${faNumber(bounds[1] ?? 0)}` : undefined}
                >
                  <input
                    type="number"
                    min={bounds?.[0] ?? 0}
                    max={bounds?.[1] ?? 1000}
                    value={values[key] ?? 0}
                    onChange={(event) =>
                      setValues((current) => ({ ...current, [key]: Number(event.target.value) || 0 }))
                    }
                  />
                </Field>
              );
            })}
          </div>
        </div>
      ) : null}
    </SectionCard>
  );
}

const SEARCH_PROVIDER_LABELS: Record<string, string> = {
  tavily: "Tavily",
  duckduckgo: "DuckDuckGo",
  none: "بدون پشتیبان",
};

const SEARCH_STRATEGY_LABELS: Record<string, string> = {
  primary_then_fallback: "اصلی، سپس پشتیبان",
  primary_only: "فقط ارائه‌دهنده اصلی",
};

function SearchProviderSettings({ search }: { search: SearchConfig }) {
  return (
    <SectionCard
      title="جست‌وجوی وب"
      description="Tavily ارائه‌دهنده اصلی است و DuckDuckGo فقط در صورت خطا، پاسخ خالی یا اتمام سهمیه، جایگزین می‌شود."
    >
      <InlineAlert tone="info" title="پیکربندی از متغیرهای محیطی">
        کلید Tavily فقط از <span className="mono">TAVILY_API_KEY</span> خوانده می‌شود و هرگز نمایش، لاگ یا بازگردانده نمی‌شود.
        سایر تنظیمات: <span className="mono">SEARCH_PRIMARY_PROVIDER</span>،{" "}
        <span className="mono">SEARCH_FALLBACK_PROVIDER</span>،{" "}
        <span className="mono">SEARCH_PROVIDER_STRATEGY</span> و{" "}
        <span className="mono">SEARCH_MAX_CREDITS_PER_RUN</span>.
      </InlineAlert>
      <div className="table-wrap">
        <table className="data-table">
          <tbody>
            <tr>
              <th>ارائه‌دهنده اصلی (تنظیم‌شده)</th>
              <td>{labelOf(SEARCH_PROVIDER_LABELS, search.primary_provider)}</td>
            </tr>
            <tr>
              <th>ارائه‌دهنده اصلی (مؤثر)</th>
              <td>
                {labelOf(SEARCH_PROVIDER_LABELS, search.effective_primary_provider)}
                {!search.tavily_configured && search.primary_provider === "tavily" ? (
                  <span className="muted small"> — کلید Tavily تنظیم نشده؛ به DuckDuckGo کاهش یافته</span>
                ) : null}
              </td>
            </tr>
            <tr>
              <th>ارائه‌دهنده پشتیبان (مؤثر)</th>
              <td>
                {search.effective_fallback_provider
                  ? labelOf(SEARCH_PROVIDER_LABELS, search.effective_fallback_provider)
                  : "—"}
              </td>
            </tr>
            <tr>
              <th>راهبرد</th>
              <td>{labelOf(SEARCH_STRATEGY_LABELS, search.strategy)}</td>
            </tr>
            <tr>
              <th>سقف اعتبار Tavily در هر اجرا</th>
              <td className="mono">{faNumber(search.max_credits_per_run)}</td>
            </tr>
            <tr>
              <th>وضعیت کلید Tavily</th>
              <td>
                <Badge tone={search.tavily_configured ? "green" : "amber"}>
                  {search.tavily_configured ? "تنظیم شده" : "تنظیم نشده"}
                </Badge>
              </td>
            </tr>
            <tr>
              <th>عمق جست‌وجوی Tavily</th>
              <td className="mono">{search.tavily_search_depth}</td>
            </tr>
            <tr>
              <th>ناحیه DuckDuckGo</th>
              <td className="mono">{search.duckduckgo_region}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </SectionCard>
  );
}

const PROVIDER_TYPE_LABELS: Record<string, string> = {
  openai_images: "سازگار با OpenAI",
  openrouter_images: "OpenRouter",
  mock: "آزمایشی (Mock)",
};

const PROVIDER_DEFAULTS: Record<string, { baseUrl: string; modelName: string; envVar: string }> = {
  openai_images: {
    baseUrl: "https://api.openai.com/v1",
    modelName: "gpt-image-1",
    envVar: "IMAGE_API_KEY",
  },
  openrouter_images: {
    baseUrl: "https://openrouter.ai/api/v1",
    modelName: "google/gemini-2.5-flash-image",
    envVar: "OPENROUTER_API_KEY",
  },
  mock: { baseUrl: "unused", modelName: "unused", envVar: "" },
};

interface ImageProviderDraft {
  name: string;
  provider_type: string;
  base_url: string;
  model_name: string;
  api_key_env_var: string;
  referrer: string;
  title: string;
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
    referrer: "",
    title: "کافه‌تدریس",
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
    const extra_settings: Record<string, unknown> = {};
    if (draft.provider_type === "openrouter_images") {
      if (draft.referrer.trim()) extra_settings.referrer = draft.referrer.trim();
      if (draft.title.trim()) extra_settings.title = draft.title.trim();
    }
    const payload = {
      name: draft.name,
      provider_type: draft.provider_type,
      base_url: draft.base_url,
      model_name: draft.model_name,
      api_key_env_var: draft.api_key_env_var,
      extra_settings,
      is_active: draft.is_active,
    };
    void submit(
      () => apiPost<ImageProviderConfig>("/settings/image-providers", payload),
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
        <span className="mono">IMAGE_MODEL_NAME</span> را تنظیم و سرویس بک‌اند را دوباره بسازید. برای OpenRouter،
        <span className="mono">OPENROUTER_API_KEY</span> را تنظیم کنید و نوع ارائه‌دهنده را «OpenRouter» بگذارید؛ آدرس
        پایه و مدل پیش‌فرض (<span className="mono">google/gemini-2.5-flash-image</span>) به‌صورت خودکار اعمال می‌شوند. اگر پیکربندی را
        همین‌جا تعریف کنید، فقط «نامِ» متغیر محیطیِ کلید ذخیره می‌شود و مقدار واقعی هنگام فراخوانی از env خوانده می‌شود.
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
            onChange={(event) => {
              const providerType = event.target.value;
              const defaults = PROVIDER_DEFAULTS[providerType];
              setDraft((current) => ({
                ...current,
                provider_type: providerType,
                base_url: defaults?.baseUrl ?? current.base_url,
                model_name: defaults?.modelName ?? current.model_name,
                api_key_env_var: defaults?.envVar ?? current.api_key_env_var,
              }));
            }}
          >
            {Object.entries(PROVIDER_TYPE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="آدرس پایه" hint="برای OpenRouter می‌توانید خالی بگذارید تا پیش‌فرض اعمال شود">
          <input
            type="text"
            dir="ltr"
            value={draft.base_url}
            placeholder={PROVIDER_DEFAULTS[draft.provider_type]?.baseUrl}
            onChange={(event) => setDraft((current) => ({ ...current, base_url: event.target.value }))}
          />
        </Field>
        <Field label="مدل تصویر" hint="برای OpenRouter پیش‌فرض google/gemini-2.5-flash-image است">
          <input
            type="text"
            dir="ltr"
            value={draft.model_name}
            placeholder={PROVIDER_DEFAULTS[draft.provider_type]?.modelName}
            onChange={(event) => setDraft((current) => ({ ...current, model_name: event.target.value }))}
          />
        </Field>
        <Field label="متغیر محیطی کلید" hint="فقط نام متغیر؛ مثلاً OPENROUTER_API_KEY">
          <input
            type="text"
            dir="ltr"
            value={draft.api_key_env_var}
            onChange={(event) => setDraft((current) => ({ ...current, api_key_env_var: event.target.value }))}
          />
        </Field>
        {draft.provider_type === "openrouter_images" ? (
          <>
            <Field label="آدرس ارجاع‌دهنده" hint="هدر HTTP-Referer در OpenRouter (اختیاری)">
              <input
                type="url"
                dir="ltr"
                value={draft.referrer}
                placeholder="https://cafetadris.example"
                onChange={(event) => setDraft((current) => ({ ...current, referrer: event.target.value }))}
              />
            </Field>
            <Field label="عنوان برنامه" hint="هدر X-Title در OpenRouter (اختیاری)">
              <input
                type="text"
                value={draft.title}
                onChange={(event) => setDraft((current) => ({ ...current, title: event.target.value }))}
              />
            </Field>
          </>
        ) : null}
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
  const [referrer, setReferrer] = useState(String(config.extra_settings?.referrer ?? ""));
  const [title, setTitle] = useState(String(config.extra_settings?.title ?? ""));
  const isOpenRouter = config.provider_type === "openrouter_images";

  function save() {
    const extra_settings = isOpenRouter
      ? { ...config.extra_settings, referrer: referrer.trim(), title: title.trim() }
      : config.extra_settings;
    onSave({
      base_url: baseUrl,
      model_name: modelName,
      api_key_env_var: envVar,
      extra_settings,
    });
  }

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
            <input
              type="text"
              dir="ltr"
              value={baseUrl}
              onChange={(event) => setBaseUrl(event.target.value)}
            />
          </Field>
          <Field label="مدل تصویر">
            <input
              type="text"
              dir="ltr"
              value={modelName}
              onChange={(event) => setModelName(event.target.value)}
            />
          </Field>
          <Field label="متغیر محیطی کلید" hint="فقط نام متغیر؛ مقدار واقعی در env می‌ماند">
            <input
              type="text"
              dir="ltr"
              value={envVar}
              onChange={(event) => setEnvVar(event.target.value)}
            />
          </Field>
          {isOpenRouter ? (
            <>
              <Field label="آدرس ارجاع‌دهنده" hint="هدر HTTP-Referer در OpenRouter">
                <input
                  type="url"
                  dir="ltr"
                  value={referrer}
                  onChange={(event) => setReferrer(event.target.value)}
                />
              </Field>
              <Field label="عنوان برنامه" hint="هدر X-Title در OpenRouter">
                <input type="text" value={title} onChange={(event) => setTitle(event.target.value)} />
              </Field>
            </>
          ) : null}
          <Field label="ذخیره تغییرات">
            <button type="button" className="button" disabled={busy} onClick={save}>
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
