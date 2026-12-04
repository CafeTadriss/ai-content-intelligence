"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { BookOpen, Play, Search, ShieldAlert } from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { useToast } from "@/components/toast";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import {
  faDate,
  faNumber,
  labelOf,
  STATUS_LABELS,
  statusTone,
  VALIDATION_STATUS_LABELS,
} from "@/lib/format";
import type {
  Cycle,
  Page,
  ResearchBrief,
  ResearchCycleGaps,
  ResearchProgress,
} from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function ResearchPage() {
  const cycles = useResource<Page<Cycle>>("research:cycles", () =>
    apiGet<Page<Cycle>>("/cycles", { limit: 30 }),
  );

  if (cycles.loading) return <LoadingBlock />;
  if (cycles.error) return <ErrorState message={cycles.error} retry={cycles.reload} />;

  const cycle = cycles.data?.items[0];
  if (!cycle) {
    return (
      <>
        <PageHeader title="پژوهش‌ها" subtitle="بریف‌های پژوهشی مستند برای موضوعات تأییدشده." />
        <Card>
          <EmptyState
            title="چرخه‌ای وجود ندارد"
            description="پس از تأیید موضوعات یک چرخه، پژوهش‌ها اینجا ساخته می‌شوند."
            action={<Link className="button" href="/cycles">مدیریت چرخه‌ها</Link>}
          />
        </Card>
      </>
    );
  }

  return <ResearchWorkspace cycles={cycles.data?.items ?? []} cycle={cycle} />;
}

function ResearchWorkspace({ cycles, cycle }: { cycles: Cycle[]; cycle: Cycle }) {
  const { can } = useAuth();
  const { push } = useToast();
  const [cycleId, setCycleId] = useState(cycle.id);
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [force, setForce] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [gaps, setGaps] = useState<ResearchCycleGaps | null>(null);
  const [gapsBusy, setGapsBusy] = useState(false);

  const progress = useResource<ResearchProgress>(`research:progress:${cycleId}`, () =>
    apiGet<ResearchProgress>(`/cycles/${cycleId}/research`),
  );
  const briefs = useResource<ResearchBrief[]>(`research:briefs:${cycleId}`, () =>
    apiGet<ResearchBrief[]>(`/cycles/${cycleId}/research/briefs`),
  );

  const topics = useMemo(() => {
    const list = progress.data?.topics ?? [];
    const query = search.trim();
    return list.filter(
      (topic) =>
        (!category || topic.category_slug === category) &&
        (!query || topic.topic_title.includes(query)),
    );
  }, [progress.data, category, search]);

  const briefByTopic = useMemo(() => {
    const map = new Map<string, ResearchBrief>();
    for (const brief of briefs.data ?? []) map.set(brief.topic_id, brief);
    return map;
  }, [briefs.data]);

  async function start() {
    if (!can("content.manage")) return;
    setBusy(true);
    setActionError(null);
    try {
      await apiPost(`/cycles/${cycleId}/research/start${force ? "?force=true" : ""}`);
      push({ title: "پژوهش در صف اجرا قرار گرفت", tone: "success" });
      progress.reload();
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function analyzeGaps() {
    setGapsBusy(true);
    setActionError(null);
    try {
      const result = await apiPost<ResearchCycleGaps>(`/cycles/${cycleId}/research/gaps`);
      setGaps(result);
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setGapsBusy(false);
    }
  }

  const data = progress.data;
  const gapTopics = gaps?.topics.filter((item) => item.gaps.length > 0 || !item.has_run) ?? [];

  return (
    <>
      <PageHeader
        eyebrow="فضای پژوهش"
        title="پژوهش‌ها"
        subtitle="بریف‌های پژوهشی با منابع مستند، وضعیت اعتبارسنجی و تحلیل شکاف شواهد."
        actions={
          <div className="header-actions">
            <label className="cycle-select">
              <span className="tiny muted">چرخه</span>
              <select value={cycleId} onChange={(event) => setCycleId(event.target.value)} aria-label="انتخاب چرخه">
                {cycles.map((item) => (
                  <option key={item.id} value={item.id}>
                    {faDate(item.created_at)} · {labelOf(STATUS_LABELS, item.status)}
                  </option>
                ))}
              </select>
            </label>
            {can("content.manage") ? (
              <button type="button" className="button" onClick={start} disabled={busy}>
                <Play size={15} aria-hidden="true" />
                {busy ? "در حال شروع…" : "شروع پژوهش"}
              </button>
            ) : null}
          </div>
        }
      />

      {actionError ? (
        <InlineAlert tone="error" title="عملیات انجام نشد">
          {actionError}
        </InlineAlert>
      ) : null}

      <div className="stat-grid stat-grid-4">
        <StatCard label="موضوعات تأییدشده" value={faNumber(data?.total_approved ?? 0)} tone="sky" />
        <StatCard label="پژوهش تکمیل‌شده" value={faNumber(data?.completed ?? 0)} tone="green" hint="بریف معتبر" />
        <StatCard label="ناقص" value={faNumber(data?.partial ?? 0)} tone="amber" hint="شواهد ناکافی" />
        <StatCard label="ناموفق" value={faNumber(data?.failed ?? 0)} tone="red" hint="نیازمند تلاش دوباره" />
      </div>

      {data?.workflow ? (
        <InlineAlert tone="info" title="وضعیت جریان پژوهش">
          {labelOf(STATUS_LABELS, data.workflow.status)} · {faNumber(data.workflow.progress)}٪
        </InlineAlert>
      ) : null}

      <Card className="filter-card">
        <div className="filters">
          <label className="field">
            <span className="field-label">دسته</span>
            <select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="">همه</option>
              <option value="ai">هوش مصنوعی</option>
              <option value="academic">آکادمیک</option>
            </select>
          </label>
          <label className="field field-grow">
            <span className="field-label">جست‌وجو</span>
            <div className="input-with-button">
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="عنوان موضوع…"
              />
              <span className="icon-button" aria-hidden="true">
                <Search size={15} />
              </span>
            </div>
          </label>
          <label className="field">
            <span className="field-label">اجرای اجباری</span>
            <label className="check-row">
              <input type="checkbox" checked={force} onChange={(event) => setForce(event.target.checked)} />
              <span className="small">حتی اگر پژوهش موجود باشد</span>
            </label>
          </label>
          <button type="button" className="button button-ghost button-small" onClick={analyzeGaps} disabled={gapsBusy}>
            <ShieldAlert size={14} aria-hidden="true" />
            {gapsBusy ? "در حال تحلیل…" : "تحلیل شکاف شواهد"}
          </button>
        </div>
      </Card>

      {gaps ? (
        <SectionCard
          title="تحلیل شکاف شواهد"
          description="مقایسه منابع موجود با حداقل‌های مورد نیاز هر موضوع."
        >
          {gapTopics.length === 0 ? (
            <EmptyState title="شکاف مؤثری یافت نشد" description="همه موضوعات شواهد کافی دارند." />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>موضوع</th>
                    <th>اجرا</th>
                    <th>منابع</th>
                    <th>دامنه‌ها</th>
                    <th>شکاف‌ها</th>
                  </tr>
                </thead>
                <tbody>
                  {gapTopics.map((item) => (
                    <tr key={item.topic_id}>
                      <td>{item.title}</td>
                      <td>{item.has_run ? "دارد" : "ندارد"}</td>
                      <td className="mono">{item.evidence ? faNumber(item.evidence.total_sources) : "—"}</td>
                      <td className="mono">{item.evidence ? faNumber(item.evidence.distinct_domains) : "—"}</td>
                      <td className="small">
                        {item.gaps.map((gap) => gap.reason).join(" · ") || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>
      ) : null}

      <SectionCard title="موضوعات و بریف‌ها" description="برای دیدن جزئیات شواهد، هر موضوع را باز کنید.">
        {progress.loading ? <LoadingBlock label="در حال خواندن پژوهش‌ها…" /> : null}
        {progress.error ? <ErrorState message={progress.error} retry={progress.reload} /> : null}
        {!progress.loading && topics.length === 0 ? (
          <EmptyState
            title="موضوعی یافت نشد"
            description="فیلترها را تغییر دهید یا ابتدا موضوعات را در چرخه تأیید کنید."
          />
        ) : null}
        {topics.length > 0 ? (
          <div className="stack">
            {topics.map((topic) => {
              const brief = briefByTopic.get(topic.topic_id);
              return (
                <details key={topic.topic_id} className="brief-card">
                  <summary>
                    <span>
                      <strong>{topic.topic_title}</strong>
                      <span className="muted small">
                        {" "}
                        · {topic.category_slug === "ai" ? "هوش مصنوعی" : "آکادمیک"}
                      </span>
                    </span>
                    <span className="header-actions">
                      <Badge tone={statusTone(topic.status)}>{labelOf(STATUS_LABELS, topic.status)}</Badge>
                      <span className="mono small">نسخه {faNumber(topic.brief_version ?? 0)}</span>
                      <span className="mono small">{faNumber(topic.source_count)} منبع</span>
                    </span>
                  </summary>
                  <div className="brief-body">
                    {topic.error_message ? (
                      <InlineAlert tone="error" title="خطای پژوهش">
                        {topic.error_message}
                      </InlineAlert>
                    ) : null}
                    {brief ? (
                      <>
                        <div className="header-actions">
                          <Badge tone={brief.validation_status === "validated" ? "green" : "amber"}>
                            {labelOf(VALIDATION_STATUS_LABELS, brief.validation_status)}
                          </Badge>
                          <span className="muted small">{faDate(brief.created_at)}</span>
                        </div>
                        <div className="prose-block">
                          <h3>خلاصه</h3>
                          <p>{brief.summary}</p>
                          {brief.why_matters ? (
                            <>
                              <h3>چرا مهم است</h3>
                              <p>{brief.why_matters}</p>
                            </>
                          ) : null}
                        </div>
                        {brief.key_facts.length > 0 ? (
                          <div className="brief-section">
                            <h4>یافته‌های کلیدی</h4>
                            <ul>
                              {brief.key_facts.slice(0, 8).map((fact, index) => (
                                <li key={`${topic.topic_id}-fact-${index}`}>{fact.statement}</li>
                              ))}
                            </ul>
                          </div>
                        ) : null}
                        {brief.limitations.length > 0 ? (
                          <div className="brief-section">
                            <h4>محدودیت‌ها</h4>
                            <ul>
                              {brief.limitations.map((limitation) => (
                                <li key={limitation}>{limitation}</li>
                              ))}
                            </ul>
                          </div>
                        ) : null}
                        {brief.sources.length > 0 ? (
                          <div className="brief-section">
                            <h4>منابع</h4>
                            <ul className="source-links">
                              {brief.sources.slice(0, 10).map((source, index) => {
                                const url = typeof source.url === "string" ? source.url : null;
                                const title =
                                  typeof source.title === "string" ? source.title : url ?? `منبع ${index + 1}`;
                                return (
                                  <li key={`${topic.topic_id}-source-${index}`}>
                                    {url ? (
                                      <a href={url} target="_blank" rel="noreferrer noopener">
                                        {title}
                                      </a>
                                    ) : (
                                      title
                                    )}
                                  </li>
                                );
                              })}
                            </ul>
                          </div>
                        ) : null}
                      </>
                    ) : (
                      <div className="empty-state">
                        <BookOpen size={18} aria-hidden="true" />
                        <p className="muted small">بریفی برای این موضوع ذخیره نشده است.</p>
                      </div>
                    )}
                  </div>
                </details>
              );
            })}
          </div>
        ) : null}
      </SectionCard>
    </>
  );
}
