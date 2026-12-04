"use client";

import Link from "next/link";
import { use, useState } from "react";

import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
  KeyValue,
  LoadingBlock,
  PageHeader,
  ProgressBar,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import {
  CHANNEL_LABELS,
  DECISION_LABELS,
  FREQUENCY_LABELS,
  faDate,
  faNumber,
  labelOf,
  PUBLICATION_STATUS_LABELS,
  QUALITY_DIMENSION_LABELS,
  STATUS_LABELS,
  statusTone,
} from "@/lib/format";
import type {
  ApprovalStatus,
  Category,
  ContentItem,
  Cycle,
  DiscoverySettings,
  InputContract,
  Keyword,
  Opportunity,
  Page,
  QualitySummary,
  Topic,
} from "@/lib/types";
import { useResource } from "@/lib/use-api";

const TABS = [
  { key: "overview", label: "نمای کلی" },
  { key: "discovery", label: "کشف" },
  { key: "keywords", label: "کلیدواژه‌ها" },
  { key: "inputs", label: "ورودی‌ها" },
  { key: "topics", label: "موضوعات" },
  { key: "opportunities", label: "فرصت‌ها" },
  { key: "approvals", label: "تأییدها" },
  { key: "content", label: "محتوا" },
  { key: "quality", label: "کیفیت" },
  { key: "publishing", label: "انتشار" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

export default function ManageCategoryPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = use(params);
  const categories = useResource<Category[]>(`manage:category:${slug}`, () => apiGet<Category[]>("/categories"));
  const cycles = useResource<Page<Cycle>>("manage:category:cycles", () =>
    apiGet<Page<Cycle>>("/cycles", { limit: 1 }),
  );

  if (categories.loading) return <LoadingBlock label="در حال خواندن کارگاه دسته…" />;
  if (categories.error) return <ErrorState message={categories.error} retry={categories.reload} />;

  const category = (categories.data ?? []).find((item) => item.slug === slug);
  if (!category) {
    return (
      <>
        <PageHeader title="دسته پیدا نشد" subtitle={`دسته‌ای با نامک «${slug}» در محدوده دسترسی شما نیست.`} />
        <Card>
          <EmptyState
            title="دسترسی یا وجود ندارد"
            description="ممکن است نامک اشتباه باشد یا این دسته به حساب شما تخصیص نیافته باشد."
            action={
              <Link className="button" href="/manage">
                بازگشت به میزکار
              </Link>
            }
          />
        </Card>
      </>
    );
  }

  const cycle = cycles.data?.items[0] ?? null;
  return <Workspace category={category} cycle={cycle} />;
}

function Workspace({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const [tab, setTab] = useState<TabKey>("overview");

  return (
    <>
      <PageHeader
        eyebrow={`کارگاه ${category.slug}`}
        title={category.name}
        subtitle={category.description || "مدیریت یکپارچه کشف، تأیید و تولید محتوای این دسته"}
        actions={
          <div className="header-actions">
            <Badge tone={category.is_active ? "green" : "neutral"}>
              {category.is_active ? "فعال" : "غیرفعال"}
            </Badge>
            {cycle ? (
              <Link className="button button-ghost" href={`/cycles/${cycle.id}`}>
                چرخه جاری
              </Link>
            ) : null}
            <Link className="button button-ghost" href="/manage">
              همه دسته‌ها
            </Link>
          </div>
        }
      />

      <div className="cycle-tabs" role="tablist" aria-label="بخش‌های کارگاه دسته">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={tab === item.key}
            className={tab === item.key ? "cycle-tab is-active" : "cycle-tab"}
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "overview" ? <OverviewTab category={category} cycle={cycle} /> : null}
      {tab === "discovery" ? <DiscoveryTab category={category} cycle={cycle} /> : null}
      {tab === "keywords" ? <KeywordsTab category={category} /> : null}
      {tab === "inputs" ? <InputsTab category={category} /> : null}
      {tab === "topics" ? <TopicsTab category={category} cycle={cycle} /> : null}
      {tab === "opportunities" ? <OpportunitiesTab category={category} cycle={cycle} /> : null}
      {tab === "approvals" ? <ApprovalsTab category={category} cycle={cycle} /> : null}
      {tab === "content" ? <ContentTab category={category} cycle={cycle} /> : null}
      {tab === "quality" ? <QualityTab category={category} cycle={cycle} /> : null}
      {tab === "publishing" ? <PublishingTab category={category} cycle={cycle} /> : null}
    </>
  );
}

function CycleRequired({ cycle }: { cycle: Cycle | null }) {
  if (cycle) return null;
  return (
    <Card>
      <EmptyState
        title="هنوز چرخه‌ای ساخته نشده است"
        description="داده‌های موضوع، تأیید و محتوا در بستر یک چرخه تولید ثبت می‌شوند. برای شروع، مدیر ارشد باید چرخه بسازد."
        action={
          <Link className="button" href="/cycles">
            رفتن به چرخه‌ها
          </Link>
        }
      />
    </Card>
  );
}

function OverviewTab({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const keywords = useResource<Page<Keyword>>(`manage:${category.id}:keywords`, () =>
    apiGet<Page<Keyword>>("/keywords", { category_id: category.id, limit: 500 }),
  );
  const inputs = useResource<Page<InputContract>>(`manage:${category.id}:inputs`, () =>
    apiGet<Page<InputContract>>("/inputs", { category_id: category.id, limit: 100 }),
  );
  const topics = useResource<Page<Topic>>(`manage:${category.id}:topics:${cycle?.id ?? "none"}`, () =>
    cycle
      ? apiGet<Page<Topic>>(`/cycles/${cycle.id}/topics`, { category_id: category.id, limit: 200 })
      : Promise.resolve({ items: [], total: 0, limit: 0, offset: 0 }),
  );

  const keywordItems = keywords.data?.items ?? [];
  const inputItems = inputs.data?.items ?? [];
  const topicItems = topics.data?.items ?? [];
  const activeKeywords = keywordItems.filter((keyword) => keyword.is_active).length;
  const failedInputs = inputItems.filter((input) => input.processing_status === "failed").length;

  return (
    <>
      <div className="stat-grid stat-grid-4">
        <StatCard
          label="کلیدواژه‌ها"
          value={keywords.data?.total ?? 0}
          tone="violet"
          hint={`${faNumber(activeKeywords)} فعال`}
        />
        <StatCard
          label="ورودی‌های دسته"
          value={inputs.data?.total ?? 0}
          tone="sky"
          hint={failedInputs > 0 ? `${faNumber(failedInputs)} ناموفق` : "بدون خطای پردازش"}
        />
        <StatCard
          label="موضوعات چرخه"
          value={topics.data?.total ?? 0}
          tone="green"
          hint={cycle ? `چرخه ${cycle.id.slice(0, 8)}` : "بدون چرخه"}
        />
        <StatCard
          label="وضعیت دسته"
          value={category.is_active ? "فعال" : "غیرفعال"}
          tone={category.is_active ? "green" : "neutral"}
          hint={`ساخته‌شده در ${faDate(category.created_at)}`}
        />
      </div>

      <div className="grid-two">
        <SectionCard title="گام‌های کارگاه" description="مسیر پیشنهادی برای این دسته">
          <ol className="steps">
            <li>
              <span>۱</span>
              <div>
                <strong>کشف و منابع</strong>
                <p className="muted small">کلیدواژه‌ها و ورودی‌ها را کامل کنید؛ تنظیمات کشف را بازبینی کنید.</p>
              </div>
            </li>
            <li>
              <span>۲</span>
              <div>
                <strong>موضوع و فرصت</strong>
                <p className="muted small">موضوعات کشف‌شده و خوشه‌های فرصت را بررسی کنید.</p>
              </div>
            </li>
            <li>
              <span>۳</span>
              <div>
                <strong>تأیید و تولید</strong>
                <p className="muted small">تأیید موضوعات، سپس تولید محتوا و کنترل کیفیت را دنبال کنید.</p>
              </div>
            </li>
          </ol>
        </SectionCard>

        <SectionCard title="کلیدواژه‌های فعال" description="آخرین کلیدواژه‌های این دسته">
          {keywords.loading ? <LoadingBlock /> : null}
          {keywords.error ? <ErrorState message={keywords.error} retry={keywords.reload} /> : null}
          {keywordItems.length === 0 ? (
            <p className="muted small">کلیدواژه‌ای ثبت نشده است.</p>
          ) : (
            <div className="mini-table">
              {keywordItems.slice(0, 8).map((keyword) => (
                <div className="mini-row" key={keyword.id}>
                  <span>{keyword.keyword}</span>
                  <Badge tone={keyword.is_active ? "green" : "neutral"}>
                    {keyword.is_active ? "فعال" : "غیرفعال"}
                  </Badge>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>
    </>
  );
}

function DiscoveryTab({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const settings = useResource<DiscoverySettings>(`manage:${category.id}:discovery`, () =>
    apiGet<DiscoverySettings>(`/discovery/settings/${category.id}`),
  );
  const topics = useResource<Page<Topic>>(`manage:${category.id}:discovery-topics:${cycle?.id ?? "none"}`, () =>
    cycle
      ? apiGet<Page<Topic>>(`/cycles/${cycle.id}/topics`, { category_id: category.id, limit: 50 })
      : Promise.resolve({ items: [], total: 0, limit: 0, offset: 0 }),
  );

  return (
    <>
      <SectionCard
        title="تنظیمات کشف این دسته"
        description="پیکربندی فعال منابع، زبان‌ها و زمان‌بندی"
        action={
          <Link className="button button-ghost button-small" href="/discovery">
            ویرایش در صفحه کشف
          </Link>
        }
      >
        {settings.loading ? <LoadingBlock /> : null}
        {settings.error ? <ErrorState message={settings.error} retry={settings.reload} /> : null}
        {settings.data ? (
          <div className="key-grid">
            <KeyValue label="وضعیت" value={settings.data.enabled ? "فعال" : "غیرفعال"} />
            <KeyValue label="زبان‌ها" value={settings.data.languages.join("، ") || "—"} />
            <KeyValue
              label="تعداد نتیجه"
              value={faNumber(settings.data.max_results)}
            />
            <KeyValue label="بازه بازگشت" value={`${faNumber(settings.data.lookback_days)} روز`} />
            <KeyValue
              label="زمان‌بندی"
              value={`${labelOf(FREQUENCY_LABELS, settings.data.schedule.frequency)} · هر ${faNumber(settings.data.schedule.interval_hours)} ساعت`}
            />
            <KeyValue label="اجرای بعدی" value={faDate(settings.data.schedule.next_run_at)} />
            <KeyValue
              label="منابع فعال"
              value={
                Object.entries(settings.data.sources)
                  .filter(([, value]) => value.enabled)
                  .map(([key]) => key)
                  .join("، ") || "—"
              }
            />
            <KeyValue label="دامنه‌های مجاز" value={settings.data.domains.join("، ") || "بدون محدودیت"} />
          </div>
        ) : null}
      </SectionCard>

      <SectionCard title="موضوعات کشف‌شده در چرخه جاری" description="مرتب‌شده بر پایه امتیاز کلی">
        <CycleRequired cycle={cycle} />
        {cycle ? (
          <>
            {topics.loading ? <LoadingBlock /> : null}
            {topics.error ? <ErrorState message={topics.error} retry={topics.reload} /> : null}
            {topics.data && topics.data.items.length === 0 ? (
              <EmptyState title="موضوعی برای این دسته کشف نشده است." />
            ) : null}
            {topics.data && topics.data.items.length > 0 ? (
              <TopicTable topics={topics.data.items} />
            ) : null}
          </>
        ) : null}
      </SectionCard>
    </>
  );
}

function KeywordsTab({ category }: { category: Category }) {
  const keywords = useResource<Page<Keyword>>(`manage:${category.id}:keywords-tab`, () =>
    apiGet<Page<Keyword>>("/keywords", { category_id: category.id, limit: 500 }),
  );
  const [keyword, setKeyword] = useState("");
  const [language, setLanguage] = useState("en");
  const [targetSource, setTargetSource] = useState("duckduckgo");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPost<Keyword>("/keywords", {
        category_id: category.id,
        keyword: keyword.trim(),
        language,
        target_source: targetSource,
        is_active: true,
      });
      setKeyword("");
      setNotice("کلیدواژه اضافه شد.");
      keywords.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function toggle(item: Keyword) {
    setError(null);
    setNotice(null);
    try {
      await apiPatch<Keyword>(`/keywords/${item.id}`, { is_active: !item.is_active });
      keywords.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <>
      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <div className="grid-sidebar">
        <SectionCard title="کلیدواژه تازه" description="کلیدواژه‌ها مبنای کشف خودکار این دسته‌اند">
          <form className="stack" onSubmit={create}>
            <Field label="کلیدواژه">
              <input value={keyword} onChange={(event) => setKeyword(event.target.value)} required />
            </Field>
            <Field label="زبان">
              <select value={language} onChange={(event) => setLanguage(event.target.value)}>
                <option value="en">انگلیسی</option>
                <option value="fa">فارسی</option>
              </select>
            </Field>
            <Field label="منبع هدف">
              <select value={targetSource} onChange={(event) => setTargetSource(event.target.value)}>
                <option value="duckduckgo">جست‌وجوی وب</option>
                <option value="youtube">یوتیوب</option>
                <option value="rss">فید RSS</option>
              </select>
            </Field>
            <button type="submit" className="button" disabled={busy || !keyword.trim()}>
              {busy ? "در حال افزودن…" : "افزودن کلیدواژه"}
            </button>
          </form>
        </SectionCard>

        <SectionCard title="کلیدواژه‌های دسته" description={`${faNumber(keywords.data?.total ?? 0)} کلیدواژه`}>
          {keywords.loading ? <LoadingBlock /> : null}
          {keywords.error ? <ErrorState message={keywords.error} retry={keywords.reload} /> : null}
          {keywords.data && keywords.data.items.length === 0 ? (
            <EmptyState title="کلیدواژه‌ای ثبت نشده است." />
          ) : null}
          {keywords.data && keywords.data.items.length > 0 ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>کلیدواژه</th>
                    <th>زبان</th>
                    <th>منبع هدف</th>
                    <th>وضعیت</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {keywords.data.items.map((item) => (
                    <tr key={item.id}>
                      <td>{item.keyword}</td>
                      <td>{item.language === "fa" ? "فارسی" : "انگلیسی"}</td>
                      <td className="mono">{item.target_source}</td>
                      <td>
                        <Badge tone={item.is_active ? "green" : "neutral"}>
                          {item.is_active ? "فعال" : "غیرفعال"}
                        </Badge>
                      </td>
                      <td>
                        <button type="button" className="button button-ghost button-small" onClick={() => toggle(item)}>
                          {item.is_active ? "غیرفعال کن" : "فعال کن"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </SectionCard>
      </div>
    </>
  );
}

function InputsTab({ category }: { category: Category }) {
  const inputs = useResource<Page<InputContract>>(`manage:${category.id}:inputs-tab`, () =>
    apiGet<Page<InputContract>>("/inputs", { category_id: category.id, limit: 100 }),
  );

  return (
    <SectionCard
      title="ورودی‌های این دسته"
      description="منابع دستی و کشف‌شده‌ای که به این دسته تعلق دارند"
      action={
        <Link className="button button-ghost button-small" href="/inputs">
          مدیریت ورودی‌ها
        </Link>
      }
    >
      {inputs.loading ? <LoadingBlock /> : null}
      {inputs.error ? <ErrorState message={inputs.error} retry={inputs.reload} /> : null}
      {inputs.data && inputs.data.items.length === 0 ? (
        <EmptyState title="ورودی‌ای برای این دسته ثبت نشده است." />
      ) : null}
      {inputs.data && inputs.data.items.length > 0 ? (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>عنوان</th>
                <th>نوع</th>
                <th>روش</th>
                <th>وضعیت پردازش</th>
                <th>تاریخ</th>
              </tr>
            </thead>
            <tbody>
              {inputs.data.items.map((input) => (
                <tr key={input.source_id}>
                  <td>
                    {input.original_url ? (
                      <a className="table-link" href={input.original_url} target="_blank" rel="noreferrer">
                        {input.title || input.original_url}
                      </a>
                    ) : (
                      input.title || "بدون عنوان"
                    )}
                    <p className="muted tiny">{input.description || "—"}</p>
                  </td>
                  <td className="mono">{input.source_type}</td>
                  <td>{input.input_method === "manual" ? "دستی" : "خودکار"}</td>
                  <td>
                    <Badge
                      tone={
                        input.processing_status === "success"
                          ? "green"
                          : input.processing_status === "failed"
                            ? "red"
                            : "neutral"
                      }
                    >
                      {input.processing_status}
                    </Badge>
                  </td>
                  <td className="tiny">{faDate(input.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </SectionCard>
  );
}

function TopicsTab({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const topics = useResource<Page<Topic>>(`manage:${category.id}:topics-tab:${cycle?.id ?? "none"}`, () =>
    cycle
      ? apiGet<Page<Topic>>(`/cycles/${cycle.id}/topics`, { category_id: category.id, limit: 200 })
      : Promise.resolve({ items: [], total: 0, limit: 0, offset: 0 }),
  );

  return (
    <SectionCard
      title="موضوعات چرخه جاری"
      description="موضوعات کشف و امتیازدهی‌شده برای این دسته"
      action={
        cycle ? (
          <Link className="button button-ghost button-small" href={`/cycles/${cycle.id}/discovery`}>
            صفحه کشف چرخه
          </Link>
        ) : null
      }
    >
      <CycleRequired cycle={cycle} />
      {cycle ? (
        <>
          {topics.loading ? <LoadingBlock /> : null}
          {topics.error ? <ErrorState message={topics.error} retry={topics.reload} /> : null}
          {topics.data && topics.data.items.length === 0 ? (
            <EmptyState title="موضوعی برای این دسته ثبت نشده است." />
          ) : null}
          {topics.data && topics.data.items.length > 0 ? <TopicTable topics={topics.data.items} /> : null}
        </>
      ) : null}
    </SectionCard>
  );
}

function TopicTable({ topics }: { topics: Topic[] }) {
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>موضوع</th>
            <th>امتیاز</th>
            <th>تناسب بلند</th>
            <th>وضعیت</th>
            <th>منابع</th>
          </tr>
        </thead>
        <tbody>
          {topics.map((topic) => (
            <tr key={topic.id}>
              <td>
                <strong>{topic.title}</strong>
                {topic.content_angle ? <p className="muted tiny">{topic.content_angle}</p> : null}
              </td>
              <td>{faNumber(Math.round(topic.overall_score))}</td>
              <td className="mono tiny">{topic.long_form_suitability}</td>
              <td>
                <Badge tone={statusTone(topic.status)}>{labelOf(STATUS_LABELS, topic.status)}</Badge>
              </td>
              <td>{faNumber(topic.sources.length)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function OpportunitiesTab({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const opportunities = useResource<{ items: Opportunity[]; total: number }>(
    `manage:${category.id}:opportunities:${cycle?.id ?? "none"}`,
    () =>
      cycle
        ? apiGet<{ items: Opportunity[]; total: number }>(`/cycles/${cycle.id}/opportunities`, {
            category: category.slug,
            limit: 100,
          })
        : Promise.resolve({ items: [], total: 0 }),
  );

  return (
    <SectionCard title="فرصت‌های محتوایی" description="خوشه‌های موضوعی این دسته با امتیاز فرصت">
      <CycleRequired cycle={cycle} />
      {cycle ? (
        <>
          {opportunities.loading ? <LoadingBlock /> : null}
          {opportunities.error ? <ErrorState message={opportunities.error} retry={opportunities.reload} /> : null}
          {opportunities.data && opportunities.data.items.length === 0 ? (
            <EmptyState title="فرصتی برای این دسته ساخته نشده است." />
          ) : null}
          {opportunities.data && opportunities.data.items.length > 0 ? (
            <div className="stack">
              {opportunities.data.items.map((item) => (
                <Card key={item.id} className="source-card">
                  <div className="source-head">
                    <strong>{item.title}</strong>
                    <Badge tone="violet">امتیاز {faNumber(Math.round(item.opportunity_score))}</Badge>
                  </div>
                  {item.summary ? <p className="muted small">{item.summary}</p> : null}
                  <div className="inline-stats">
                    <span>{faNumber(item.member_count)} موضوع</span>
                    <span>وضعیت: {labelOf(STATUS_LABELS, item.status)}</span>
                  </div>
                </Card>
              ))}
            </div>
          ) : null}
        </>
      ) : null}
    </SectionCard>
  );
}

function ApprovalsTab({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const approvals = useResource<ApprovalStatus>(`manage:${category.id}:approvals:${cycle?.id ?? "none"}`, () =>
    cycle
      ? apiGet<ApprovalStatus>(`/cycles/${cycle.id}/approvals`)
      : Promise.resolve({
          cycle_id: "",
          required: {},
          approved: {},
          rejected: {},
          needs_review: {},
          pending: {},
          total_approved: 0,
          is_complete: false,
          approvals: [],
        }),
  );

  const slug = category.slug;
  const rows = (approvals.data?.approvals ?? []).filter((approval) => approval.category_slug === slug);
  const required = approvals.data?.required[slug] ?? 0;
  const approved = approvals.data?.approved[slug] ?? 0;

  return (
    <SectionCard
      title="تأیید موضوعات این دسته"
      description="تصمیم‌های ثبت‌شده و پیشرفت نسبت به سهمیه دسته"
      action={
        cycle ? (
          <Link className="button button-ghost button-small" href={`/cycles/${cycle.id}/approvals`}>
            ثبت تصمیم در صفحه تأیید
          </Link>
        ) : null
      }
    >
      <CycleRequired cycle={cycle} />
      {cycle ? (
        <>
          {approvals.loading ? <LoadingBlock /> : null}
          {approvals.error ? <ErrorState message={approvals.error} retry={approvals.reload} /> : null}
          {approvals.data ? (
            <>
              <div className="approval-counts">
                <div className="approval-count">
                  <span>سهمیه</span>
                  <strong>{faNumber(required)}</strong>
                </div>
                <div className={approved >= required && required > 0 ? "approval-count is-done" : "approval-count"}>
                  <span>تأییدشده</span>
                  <strong>{faNumber(approved)}</strong>
                </div>
                <div className="approval-count">
                  <span>در انتظار</span>
                  <strong>{faNumber(approvals.data.pending[slug] ?? 0)}</strong>
                </div>
                <div className="approval-count">
                  <span>ردشده</span>
                  <strong>{faNumber(approvals.data.rejected[slug] ?? 0)}</strong>
                </div>
              </div>
              {required > 0 ? (
                <ProgressBar current={approved} total={required} tone={approved >= required ? "green" : "amber"} />
              ) : (
                <span className="muted small">هدف تأیید این دسته در تنظیمات نویسنده ثبت نشده است.</span>
              )}
              {rows.length === 0 ? (
                <EmptyState title="تصمیمی برای این دسته ثبت نشده است." />
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>موضوع</th>
                        <th>تصمیم</th>
                        <th>بازبین</th>
                        <th>زمان</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((approval) => (
                        <tr key={`${approval.topic_id}-${approval.reviewed_at}`}>
                          <td>{approval.topic_title}</td>
                          <td>
                            <Badge tone={approval.decision === "approved" ? "green" : "amber"}>
                              {labelOf(DECISION_LABELS, approval.decision)}
                            </Badge>
                          </td>
                          <td>{approval.reviewer_id}</td>
                          <td className="tiny">{faDate(approval.reviewed_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : null}
        </>
      ) : null}
    </SectionCard>
  );
}

function ContentTab({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const content = useResource<Page<ContentItem>>(`manage:${category.id}:content:${cycle?.id ?? "none"}`, () =>
    cycle
      ? apiGet<Page<ContentItem>>(`/cycles/${cycle.id}/content/items`, {
          category: category.slug,
          limit: 200,
        })
      : Promise.resolve({ items: [], total: 0, limit: 0, offset: 0 }),
  );

  return (
    <SectionCard
      title="محتوای تولیدشده این دسته"
      description="همه کانال‌ها با وضعیت بازبینی و انتشار"
      action={
        cycle ? (
          <Link className="button button-ghost button-small" href={`/cycles/${cycle.id}/content`}>
            میز محتوا
          </Link>
        ) : null
      }
    >
      <CycleRequired cycle={cycle} />
      {cycle ? (
        <>
          {content.loading ? <LoadingBlock /> : null}
          {content.error ? <ErrorState message={content.error} retry={content.reload} /> : null}
          {content.data && content.data.items.length === 0 ? (
            <EmptyState title="محتوایی برای این دسته تولید نشده است." />
          ) : null}
          {content.data && content.data.items.length > 0 ? (
            <ContentTable items={content.data.items} cycleId={cycle.id} />
          ) : null}
        </>
      ) : null}
    </SectionCard>
  );
}

function ContentTable({ items, cycleId }: { items: ContentItem[]; cycleId: string }) {
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>عنوان</th>
            <th>کانال</th>
            <th>وضعیت</th>
            <th>انتشار</th>
            <th>کیفیت</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id}>
              <td>
                <strong>{item.title || item.topic_title}</strong>
                <p className="muted tiny">{item.topic_title}</p>
              </td>
              <td>{labelOf(CHANNEL_LABELS, item.channel)}</td>
              <td>
                <Badge tone={statusTone(item.status)}>{labelOf(STATUS_LABELS, item.status)}</Badge>
              </td>
              <td>
                <Badge tone={item.publication_status === "published" ? "green" : "neutral"}>
                  {labelOf(PUBLICATION_STATUS_LABELS, item.publication_status)}
                </Badge>
              </td>
              <td>
                {item.latest_quality ? (
                  <Badge tone={item.latest_quality.status === "passed" ? "green" : "red"}>
                    {item.latest_quality.status === "passed" ? "قبول" : "رد"}
                  </Badge>
                ) : (
                  <span className="muted tiny">بررسی نشده</span>
                )}
              </td>
              <td>
                <Link className="text-link" href={`/cycles/${cycleId}/content/${item.id}`}>
                  بازکردن
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function QualityTab({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const quality = useResource<QualitySummary>(`manage:${category.id}:quality:${cycle?.id ?? "none"}`, () =>
    cycle
      ? apiGet<QualitySummary>(`/cycles/${cycle.id}/quality`)
      : Promise.resolve({
          cycle_id: "",
          items: 0,
          checks: 0,
          passed: 0,
          failed: 0,
          not_checked: 0,
          dimension_failures: {},
        }),
  );
  const content = useResource<Page<ContentItem>>(`manage:${category.id}:quality-content:${cycle?.id ?? "none"}`, () =>
    cycle
      ? apiGet<Page<ContentItem>>(`/cycles/${cycle.id}/content/items`, {
          category: category.slug,
          limit: 200,
        })
      : Promise.resolve({ items: [], total: 0, limit: 0, offset: 0 }),
  );

  const items = content.data?.items ?? [];
  const checked = items.filter((item) => item.latest_quality);
  const failed = checked.filter((item) => item.latest_quality?.status !== "passed");

  return (
    <>
      <div className="stat-grid stat-grid-4">
        <StatCard label="آیتم‌های دسته" value={items.length} tone="sky" />
        <StatCard label="بررسی‌شده" value={checked.length} tone="violet" />
        <StatCard label="قبول" value={checked.length - failed.length} tone="green" />
        <StatCard label="نیازمند اصلاح" value={failed.length} tone={failed.length > 0 ? "red" : "neutral"} />
      </div>

      <SectionCard title="خلاصه کنترل کیفیت چرخه" description="آمار کل چرخه؛ برای جزئیات هر آیتم، میز محتوا را باز کنید">
        <CycleRequired cycle={cycle} />
        {cycle ? (
          <>
            {quality.loading ? <LoadingBlock /> : null}
            {quality.error ? <ErrorState message={quality.error} retry={quality.reload} /> : null}
            {quality.data ? (
              <div className="key-grid">
                <KeyValue label="کل آیتم‌ها" value={faNumber(quality.data.items)} />
                <KeyValue label="بررسی‌ها" value={faNumber(quality.data.checks)} />
                <KeyValue label="قبول" value={faNumber(quality.data.passed)} />
                <KeyValue label="رد" value={faNumber(quality.data.failed)} />
                <KeyValue label="بررسی‌نشده" value={faNumber(quality.data.not_checked)} />
                <KeyValue
                  label="بیشترین خطای ابعاد"
                  value={topFailure(quality.data.dimension_failures)}
                />
              </div>
            ) : null}
          </>
        ) : null}
      </SectionCard>

      {cycle ? (
        <SectionCard title="آیتم‌های نیازمند اصلاح این دسته">
          {content.loading ? <LoadingBlock /> : null}
          {content.error ? <ErrorState message={content.error} retry={content.reload} /> : null}
          {failed.length === 0 ? (
            <EmptyState title="همه آیتم‌های بررسی‌شده قبول شده‌اند." />
          ) : (
            <div className="stack">
              {failed.map((item) => (
                <Card key={item.id} className="source-card">
                  <div className="source-head">
                    <strong>{item.title || item.topic_title}</strong>
                    <Badge tone="red">{labelOf(CHANNEL_LABELS, item.channel)}</Badge>
                  </div>
                  {item.latest_quality?.explanation ? (
                    <p className="quality-explanation">{item.latest_quality.explanation}</p>
                  ) : null}
                  <Link className="text-link" href={`/cycles/${cycle.id}/content/${item.id}`}>
                    بررسی و اصلاح
                  </Link>
                </Card>
              ))}
            </div>
          )}
        </SectionCard>
      ) : null}
    </>
  );
}

function PublishingTab({ category, cycle }: { category: Category; cycle: Cycle | null }) {
  const content = useResource<Page<ContentItem>>(`manage:${category.id}:publishing:${cycle?.id ?? "none"}`, () =>
    cycle
      ? apiGet<Page<ContentItem>>(`/cycles/${cycle.id}/content/items`, {
          category: category.slug,
          limit: 200,
        })
      : Promise.resolve({ items: [], total: 0, limit: 0, offset: 0 }),
  );

  const items = content.data?.items ?? [];
  const approved = items.filter((item) => item.status === "approved");
  const published = items.filter((item) => item.publication_status === "published");

  return (
    <>
      <InlineAlert tone="info" title="انتشار خودکار در راه است">
        انتشار مستقیم بلاگ و تلگرام در فازهای بعدی اضافه می‌شود. تا آن زمان، این بخش وضعیت تأیید و
        ثبت دستی انتشار را از داده واقعی نشان می‌دهد؛ هیچ دکمه غیرفعال یا نمایشی وجود ندارد.
      </InlineAlert>

      <div className="stat-grid stat-grid-4">
        <StatCard label="کل آیتم‌ها" value={items.length} tone="sky" />
        <StatCard label="آماده انتشار" value={approved.length} tone="green" />
        <StatCard label="منتشرشده" value={published.length} tone="violet" />
        <StatCard
          label="در انتظار تأیید"
          value={items.filter((item) => item.status === "review").length}
          tone="amber"
        />
      </div>

      <SectionCard
        title="وضعیت انتشار این دسته"
        description="آخرین وضعیت ثبت‌شده برای هر آیتم محتوا"
        action={
          cycle ? (
            <Link className="button button-ghost button-small" href={`/cycles/${cycle.id}/content`}>
              میز محتوا
            </Link>
          ) : null
        }
      >
        <CycleRequired cycle={cycle} />
        {cycle ? (
          <>
            {content.loading ? <LoadingBlock /> : null}
            {content.error ? <ErrorState message={content.error} retry={content.reload} /> : null}
            {items.length === 0 ? (
              <EmptyState title="محتوایی برای انتشار وجود ندارد." />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>عنوان</th>
                      <th>کانال</th>
                      <th>وضعیت محتوا</th>
                      <th>وضعیت انتشار</th>
                      <th>مرجع انتشار</th>
                      <th>زمان انتشار</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <strong>{item.title || item.topic_title}</strong>
                        </td>
                        <td>{labelOf(CHANNEL_LABELS, item.channel)}</td>
                        <td>
                          <Badge tone={statusTone(item.status)}>{labelOf(STATUS_LABELS, item.status)}</Badge>
                        </td>
                        <td>
                          <Badge tone={item.publication_status === "published" ? "green" : "neutral"}>
                            {labelOf(PUBLICATION_STATUS_LABELS, item.publication_status)}
                          </Badge>
                        </td>
                        <td className="mono tiny">{item.publication_reference || "—"}</td>
                        <td className="tiny">{faDate(item.published_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        ) : null}
      </SectionCard>
    </>
  );
}

function topFailure(failures: Record<string, number>): string {
  const entries = Object.entries(failures).sort((a, b) => b[1] - a[1]);
  const top = entries[0];
  if (!top) return "بدون خطای تکرارشونده";
  const [dimension, count] = top;
  return `${labelOf(QUALITY_DIMENSION_LABELS, dimension)} (${faNumber(count)})`;
}
