"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { Badge, Card, EmptyState, ErrorState, InlineAlert, LoadingBlock, PageHeader, ProgressBar, SectionCard, StatCard } from "@/components/ui";
import { OriginBadge, originFromMetadata } from "@/components/origin-badge";
import { CancelWorkflowButton, isCancellable } from "@/components/workflow-cancel";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { CATEGORY_LABELS, faDate, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { ResearchBrief, ResearchCycleGaps, ResearchCyclePlan, ResearchProgress, WorkflowStartResponse } from "@/lib/types";
import { usePolling, useResource } from "@/lib/use-api";

const GAP_KIND_LABELS: Record<string, string> = {
  insufficient_extracted: "منابع استخراج‌شده کافی نیست",
  insufficient_domains: "دامنه‌های مستقل کافی نیست",
  insufficient_evidence: "شواهد کافی نیست",
};

const STAGE_LABELS: Record<string, string> = {
  gather: "جمع‌آوری نامزدها",
  cache_first: "استخراج کش-اول",
  select: "انتخاب شواهد",
  gap_analysis: "تحلیل شکاف",
  supplementary: "جست‌وجوی مکمل (شرطی)",
  brief: "تولید بریف",
  validate: "اعتبارسنجی استنادها",
};

const VALIDATION_LABELS: Record<string, { label: string; tone: "green" | "amber" | "neutral" }> = {
  validated: { label: "تأییدشده", tone: "green" },
  needs_review: { label: "نیازمند بازبینی", tone: "amber" },
  unvalidated: { label: "اعتبارسنجی نشده", tone: "neutral" },
};

function validationBadge(status: string | undefined) {
  if (!status) return null;
  const meta = VALIDATION_LABELS[status] ?? { label: "نامشخص", tone: "neutral" as const };
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

export default function ResearchPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const progress = useResource<ResearchProgress>(`research:${cycleId}`, () =>
    apiGet<ResearchProgress>(`/cycles/${cycleId}/research`),
  );
  const briefs = useResource<ResearchBrief[]>(`briefs:${cycleId}`, () =>
    apiGet<ResearchBrief[]>(`/cycles/${cycleId}/research/briefs`),
  );
  const plan = useResource<ResearchCyclePlan>(`research-plan:${cycleId}`, () =>
    apiGet<ResearchCyclePlan>(`/cycles/${cycleId}/research/plan`),
  );
  const [gaps, setGaps] = useState<ResearchCycleGaps | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  usePolling(isCancellable(progress.data?.workflow?.status), progress.reload, 4000);

  async function analyzeGaps() {
    setBusy(true);
    setError(null);
    try {
      const result = await apiPost<ResearchCycleGaps>(`/cycles/${cycleId}/research/gaps`);
      setGaps(result);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function start() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await apiPost<WorkflowStartResponse>(`/cycles/${cycleId}/research/start`);
      setNotice(`پژوهش آغاز شد (شناسه اجرا: ${result.workflow_id?.slice(0, 8) ?? "—"}).`);
      progress.reload();
      briefs.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="پژوهش و بریف‌های موضوعی"
        subtitle="برای هر موضوع تأییدشده یک بریف ساختاریافته با منابع قابل ردیابی ساخته می‌شود."
        actions={
          <div className="header-actions">
            <Badge tone={statusTone(progress.data?.workflow?.status ?? "pending")}>
              {labelOf(STATUS_LABELS, progress.data?.workflow?.status ?? "pending")}
            </Badge>
            <button type="button" className="button" onClick={start} disabled={busy}>
              {busy ? "در حال شروع…" : "شروع / تکمیل پژوهش"}
            </button>
          </div>
        }
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="شروع شد">{notice}</InlineAlert> : null}

      {progress.loading ? <LoadingBlock label="در حال خواندن وضعیت پژوهش…" /> : null}
      {progress.error ? <ErrorState message={progress.error} retry={progress.reload} /> : null}

      {progress.data ? (
        <>
          <div className="stat-grid stat-grid-4">
            <StatCard label="موضوعات تأییدشده" value={progress.data.total_approved} tone="sky" />
            <StatCard label="بریف کامل" value={progress.data.completed} tone="green" progress={{ current: progress.data.completed, total: progress.data.total_approved }} />
            <StatCard label="ناقص" value={progress.data.partial} tone="amber" />
            <StatCard label="ناموفق / در انتظار" value={progress.data.failed + progress.data.pending} tone={progress.data.failed > 0 ? "red" : "neutral"} />
          </div>

          <SectionCard
            title="برنامه پژوهش تدریجی"
            description="پیش‌نمایش فقط‌خواندنی از مراحل، سقف‌ها و وضعیت کش — بدون هیچ فراخوانی بیرونی"
          >
            {plan.loading ? <LoadingBlock label="در حال خواندن برنامه…" /> : null}
            {plan.error ? <ErrorState message={plan.error} retry={plan.reload} /> : null}
            {plan.data ? (
              <div className="stack">
                <div className="health-summary">
                  <span className="health-pill tone-sky">سقف منابع: {faNumber(plan.data.caps.sources_per_topic)}</span>
                  <span className="health-pill tone-sky">حداقل دامنه مستقل: {faNumber(plan.data.caps.min_independent_sources)}</span>
                  <span className="health-pill tone-sky">جست‌وجوی مکمل: {faNumber(plan.data.caps.max_supplementary_queries)}</span>
                  <span className="health-pill tone-sky">اعتبار جست‌وجو: {faNumber(plan.data.caps.search_max_credits_per_run)}</span>
                </div>
                <div className="mini-table">
                  {plan.data.stages.map((stage) => (
                    <div className="mini-row" key={stage.key}>
                      <span className="small">
                        <strong>{STAGE_LABELS[stage.key] ?? stage.label}</strong>{" "}
                        <span className="muted">{stage.detail}</span>
                      </span>
                    </div>
                  ))}
                </div>
                {plan.data.topics.length > 0 ? (
                  <p className="muted small">
                    کش آماده برای {faNumber(plan.data.topics.reduce((sum, topic) => sum + topic.cache.available_hits, 0))} نشانی از منابع موضوع‌ها
                    {plan.data.caps.max_supplementary_queries === 0 ? " — جست‌وجوی مکمل خاموش است" : ""}
                  </p>
                ) : (
                  <p className="muted small">موضوع تأییدشده‌ای برای برنامه‌ریزی وجود ندارد.</p>
                )}
              </div>
            ) : null}
          </SectionCard>

          <SectionCard
            title="تحلیل شکاف‌ها"
            description="بر اساس آخرین اجرای پژوهش هر موضوع؛ فراخوانی بیرونی ندارد"
            action={
              <button type="button" className="button button-small button-ghost" onClick={analyzeGaps} disabled={busy}>
                {busy ? "در حال تحلیل…" : "تحلیل شکاف‌ها"}
              </button>
            }
          >
            {gaps === null ? (
              <EmptyState title="هنوز تحلیل نشده" description="برای دیدن شکاف‌های شواهد، دکمه تحلیل را بزنید." />
            ) : (
              <div className="stack">
                {gaps.topics.length === 0 ? <p className="muted small">موضوع تأییدشده‌ای وجود ندارد.</p> : null}
                {gaps.topics.map((topic) => (
                  <div className="mini-table" key={topic.topic_id}>
                    <div className="mini-row">
                      <span>
                        <strong className="small">{topic.title}</strong>
                        {topic.has_run && topic.evidence ? (
                          <span className="muted small">
                            {" "}
                            · {faNumber(topic.evidence.extracted)} استخراج‌شده از {faNumber(topic.evidence.total_sources)} منبع ·{" "}
                            {faNumber(topic.evidence.distinct_domains)} دامنه
                          </span>
                        ) : (
                          <span className="muted small"> · اجرایی ثبت نشده</span>
                        )}
                      </span>
                      {topic.gaps.length === 0 ? <Badge tone="green">شکافی نیست</Badge> : <Badge tone="amber">{faNumber(topic.gaps.length)} شکاف</Badge>}
                    </div>
                    {topic.gaps.map((gap) => (
                      <div className="mini-row" key={`${topic.topic_id}-${gap.kind}`}>
                        <span className="small">
                          <Badge tone="amber">{GAP_KIND_LABELS[gap.kind] ?? gap.kind}</Badge> <span className="muted">{gap.reason}</span>
                        </span>
                        <span className="mono tiny muted" dir="ltr">{gap.detail}</span>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </SectionCard>

          <div className="grid-two">
            <SectionCard title="جریان پژوهش" description="آخرین اجرای ثبت‌شده">
              {progress.data.workflow ? (
                <div className="stack">
                  <div className="inline-between">
                    <span>وضعیت</span>
                    <Badge tone={statusTone(progress.data.workflow.status)}>{labelOf(STATUS_LABELS, progress.data.workflow.status)}</Badge>
                  </div>
                  <ProgressBar current={progress.data.workflow.progress} total={100} />
                  <div className="inline-between muted small">
                    <span>شروع: {faDate(progress.data.workflow.started_at)}</span>
                    <span>پایان: {faDate(progress.data.workflow.completed_at)}</span>
                  </div>
                  {progress.data.workflow.error_message ? <InlineAlert tone="error" title="خطای اجرا">{progress.data.workflow.error_message}</InlineAlert> : null}
                  {isCancellable(progress.data.workflow.status) ? (
                    <div className="button-row">
                      <CancelWorkflowButton
                        workflowId={progress.data.workflow.id}
                        onCancelled={() => {
                          setNotice("اجرای پژوهش لغو شد؛ بریف‌های ساخته‌شده حفظ می‌شوند.");
                          progress.reload();
                        }}
                      />
                    </div>
                  ) : null}
                </div>
              ) : (
                <EmptyState title="پژوهشی اجرا نشده" description="پس از تأیید موضوعات، پژوهش را شروع کنید." />
              )}
            </SectionCard>

            <SectionCard title="وضعیت موضوع‌ها" description="هر موضوع یک بریف مستقل دارد">
              <div className="research-topic-list">
                {progress.data.topics.length === 0 ? <p className="muted small">موضوع تأییدشده‌ای وجود ندارد.</p> : null}
                {progress.data.topics.map((topic) => (
                  <div className="research-topic-row" key={topic.topic_id}>
                    <div>
                      <strong>{topic.topic_title}</strong>
                      <span className="muted small">
                        {labelOf(CATEGORY_LABELS, topic.category_slug)} · {faNumber(topic.source_count)} منبع
                        {topic.brief_version ? ` · نسخه ${faNumber(topic.brief_version)}` : ""}
                      </span>
                      {topic.status === "failed" && topic.error_message ? (
                        <span className="tiny muted clamp-2" title={topic.error_message}>{topic.error_message}</span>
                      ) : null}
                    </div>
                    <Badge tone={statusTone(topic.status)}>{labelOf(STATUS_LABELS, topic.status)}</Badge>
                  </div>
                ))}
              </div>
            </SectionCard>
          </div>

          <SectionCard
            title="بریف‌های پژوهشی"
            description="خلاصه، ادعاها، شواهد، پرسش‌های مخاطب و منابع"
            action={<Link className="text-link" href={`/cycles/${cycleId}/content`}>گام بعدی: تولید محتوا</Link>}
          >
            {briefs.loading ? <LoadingBlock /> : null}
            {briefs.error ? <ErrorState message={briefs.error} retry={briefs.reload} /> : null}
            {briefs.data && briefs.data.length === 0 ? (
              <EmptyState title="بریفی ساخته نشده" description="پژوهش را شروع کنید یا منتظر تکمیل آن بمانید." />
            ) : null}
            <div className="brief-list">
              {(briefs.data ?? []).map((brief) => (
                <details className="brief-card" key={brief.id}>
                  <summary>
                    <span>
                      <strong>{brief.topic_title}</strong>
                      <span className="muted small">
                        نسخه {faNumber(brief.version)} · {labelOf(CATEGORY_LABELS, brief.category_slug)} · {faNumber(brief.sources.length)} منبع
                      </span>
                    </span>
                    <span className="header-actions">
                      {validationBadge(brief.validation_status)}
                      <Badge tone="sky">{brief.id.slice(0, 8)}</Badge>
                    </span>
                  </summary>
                  <div className="brief-body">
                    <p className="brief-summary">{brief.summary}</p>
                    {(() => {
                      const researchMeta = brief.structured_data?.research as
                        | { cached_sources?: number; fresh_sources?: number; supplementary_queries?: Array<{ query?: string }> }
                        | undefined;
                      if (!researchMeta) return null;
                      const supplementary = researchMeta.supplementary_queries ?? [];
                      return (
                        <div className="health-summary">
                          <span className="health-pill tone-green">از کش: {faNumber(researchMeta.cached_sources ?? 0)}</span>
                          <span className="health-pill tone-sky">دریافت تازه: {faNumber(researchMeta.fresh_sources ?? 0)}</span>
                          <span className="health-pill tone-sky">جست‌وجوی مکمل: {faNumber(supplementary.length)}</span>
                        </div>
                      );
                    })()}
                    {brief.limitations.length > 0 ? (
                      <InlineAlert tone="warning" title="محدودیت‌های این نسخه">
                        <ul>{brief.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
                      </InlineAlert>
                    ) : null}
                    {brief.content_angle ? (
                      <div className="brief-section">
                        <h4>زاویه پیشنهادی</h4>
                        <p>{brief.content_angle}</p>
                      </div>
                    ) : null}
                    <div className="brief-grid">
                      <BriefStatements title="نکات کلیدی" items={brief.key_facts.map((item) => item.statement)} />
                      <BriefStatements title="ادعاها" items={brief.claims.map((item) => item.statement)} />
                      <BriefStatements title="شواهد" items={brief.evidence.map((item) => item.statement)} />
                    </div>
                    {brief.audience_questions.length > 0 ? (
                      <div className="brief-section">
                        <h4>پرسش‌های مخاطب</h4>
                        <ul>{brief.audience_questions.map((question) => <li key={question}>{question}</li>)}</ul>
                      </div>
                    ) : null}
                    <div className="brief-section">
                      <h4>منابع</h4>
                      {brief.sources.length === 0 ? <p className="muted small">منبعی ثبت نشده است.</p> : null}
                      <ul className="source-links">
                        {brief.sources.map((source, index) => {
                          const url = typeof source.url === "string" ? source.url : "";
                          const title = typeof source.title === "string" ? source.title : url;
                          if (!url) return null;
                          return (
                            <li key={`${brief.id}-${index}`}>
                              <a href={url} target="_blank" rel="noreferrer noopener">{title}</a>
                              <span className="source-origin">
                                <OriginBadge provider={originFromMetadata(source)} />
                                <span className="mono tiny">{url}</span>
                              </span>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  </div>
                </details>
              ))}
            </div>
          </SectionCard>
        </>
      ) : null}
    </>
  );
}

function BriefStatements({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="brief-section">
      <h4>{title}</h4>
      {items.length === 0 ? <p className="muted small">—</p> : <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>}
    </div>
  );
}
