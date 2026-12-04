"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  Clock,
  Compass,
  Layers,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  type LucideIcon,
} from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  ProgressBar,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiGet } from "@/lib/api";
import {
  CHANNEL_LABELS,
  CHANNEL_ORDER,
  faDate,
  faNumber,
  faPercent,
  labelOf,
  STATUS_LABELS,
  statusTone,
  workflowTypeLabel,
} from "@/lib/format";
import type {
  AuditPage,
  ContentPackage,
  Cycle,
  Dashboard,
  InputSourceStats,
  Page,
  PublishingOverview,
  ResearchProgress,
  Topic,
} from "@/lib/types";
import { useResource } from "@/lib/use-api";

interface CategoryMeta {
  discovered: number;
  target: number;
}

interface AttentionRow {
  id: string;
  title: string;
  detail: string;
  href: string;
  tone: "warning" | "error";
  count: number;
}

const STAGE_LINKS = {
  discovery: "discovery",
  approvals: "approvals",
  research: "research",
  content: "content",
  quality: "quality",
} as const;

export default function DashboardPage() {
  const { user } = useAuth();
  const [selectedCycleId, setSelectedCycleId] = useState<string | null>(null);
  const cycles = useResource<Page<Cycle>>("dashboard-cycles", () =>
    apiGet<Page<Cycle>>("/cycles", { limit: 30 }),
  );

  if (cycles.loading) return <LoadingBlock />;
  if (cycles.error) return <ErrorState message={cycles.error} retry={cycles.reload} />;

  const cycleList = cycles.data?.items ?? [];
  const cycle = cycleList.find((item) => item.id === selectedCycleId) ?? cycleList[0];

  if (!cycle) {
    return (
      <>
        <PageHeader
          eyebrow="نمای کلی فضای کاری"
          title="داشبورد هفتگی"
          subtitle="هنوز چرخه‌ای ساخته نشده است. برای شروع، اولین چرخه تولید محتوا را بسازید."
        />
        <Card>
          <EmptyState
            title="اولین چرخه را بسازید"
            description="هر چرخه از کشف موضوع آغاز می‌شود و با خروجی فارسی کانال‌ها پایان می‌یابد؛ تعداد هدف از تنظیمات خوانده می‌شود."
            action={
              <Link className="button" href="/cycles">
                رفتن به مدیریت چرخه‌ها
              </Link>
            }
          />
        </Card>
      </>
    );
  }

  return (
    <CycleDashboard
      cycle={cycle}
      cycles={cycleList}
      isAdmin={Boolean(user?.is_admin)}
      onSelectCycle={setSelectedCycleId}
    />
  );
}

function CycleDashboard({
  cycle,
  cycles,
  isAdmin,
  onSelectCycle,
}: {
  cycle: Cycle;
  cycles: Cycle[];
  isAdmin: boolean;
  onSelectCycle: (id: string) => void;
}) {
  const key = cycle.id;
  const dashboard = useResource<Dashboard>(`dashboard:${key}`, () =>
    apiGet<Dashboard>(`/cycles/${key}/dashboard`),
  );
  const inputStats = useResource<InputSourceStats>(`dashboard:inputs:${key}`, () =>
    apiGet<InputSourceStats>("/inputs/stats"),
  );
  const queue = useResource<WorkflowQueue>(`dashboard:queue:${key}`, () =>
    apiGet<WorkflowQueue>("/workflows/queue"),
  );
  const pendingTopics = useResource<Page<Topic>>(`dashboard:pending:${key}`, () =>
    apiGet<Page<Topic>>(`/cycles/${key}/topics`, { status: "pending_approval", limit: 1 }),
  );
  const research = useResource<ResearchProgress>(`dashboard:research:${key}`, () =>
    apiGet<ResearchProgress>(`/cycles/${key}/research`),
  );
  const packages = useResource<ContentPackage[]>(`dashboard:packages:${key}`, () =>
    apiGet<ContentPackage[]>(`/cycles/${key}/content/packages`),
  );
  const publishing = useResource<PublishingOverview>(`dashboard:publishing:${key}`, () =>
    apiGet<PublishingOverview>("/publishing/overview"),
  );
  const audit = useResource<AuditPage | null>(`dashboard:audit:${isAdmin ? key : "off"}`, () =>
    isAdmin ? apiGet<AuditPage>("/admin/audit-events", { limit: 8 }) : Promise.resolve(null),
  );

  const data = dashboard.data;
  const stats = inputStats.data;
  const categories = useMemo(() => categoryMeta(cycle), [cycle]);

  const approvedTotal = data ? sumValues(data.pipeline.approved) : 0;
  const approvalExpected = data ? sumValues(data.pipeline.approval_expected) : 0;
  const contentTotal = data ? sumValues(data.content_totals) : 0;
  const contentExpected = data
    ? sumValues(Object.values(data.content_by_channel).map((bucket) => bucket.expected))
    : 0;
  const failedContent = data
    ? sumValues(
        Object.values(data.content_by_channel).map((bucket) => bucket.by_status?.failed ?? 0),
      )
    : 0;

  const researchByCategory = useMemo(() => {
    const result: Record<string, { completed: number; expected: number }> = {};
    for (const topic of research.data?.topics ?? []) {
      const bucket = (result[topic.category_slug] ??= { completed: 0, expected: 0 });
      bucket.expected += 1;
      if (topic.status === "completed") bucket.completed += 1;
    }
    return result;
  }, [research.data]);

  const generatedByCategory = useMemo(() => {
    const result: Record<string, number> = {};
    for (const pkg of packages.data ?? []) {
      result[pkg.category_slug] = (result[pkg.category_slug] ?? 0) + (pkg.channels?.length ?? 0);
    }
    return result;
  }, [packages.data]);

  const attention = useMemo<AttentionRow[]>(() => {
    const rows: AttentionRow[] = [];
    const pending = pendingTopics.data?.total ?? 0;
    if (pending > 0) {
      rows.push({
        id: "approvals",
        title: `${faNumber(pending)} موضوع در انتظار تأیید انسانی`,
        detail: "تأیید موضوعات، ظرفیت پژوهش و تولید این چرخه را آزاد می‌کند.",
        href: `/cycles/${cycle.id}/approvals`,
        tone: "warning",
        count: pending,
      });
    }
    if (failedContent > 0) {
      rows.push({
        id: "content-failed",
        title: `${faNumber(failedContent)} خروجی محتوا ناموفق`,
        detail: "خطاهای تولید را بررسی و موارد قابل تلاش دوباره را از سر بگیرید.",
        href: `/cycles/${cycle.id}/content`,
        tone: "error",
        count: failedContent,
      });
    }
    const failedWorkflows = queue.data?.failed ?? 0;
    if (failedWorkflows > 0) {
      rows.push({
        id: "workflows",
        title: `${faNumber(failedWorkflows)} جریان پس‌زمینه ناموفق`,
        detail: "جزئیات خطا و امکان اجرای مجدد در مرکز خطاها موجود است.",
        href: "/admin/errors",
        tone: "error",
        count: failedWorkflows,
      });
    }
    const failedInputs = stats?.failed ?? 0;
    if (failedInputs > 0) {
      rows.push({
        id: "inputs",
        title: `${faNumber(failedInputs)} منبع ورودی پردازش نشده`,
        detail: "منابع دستی یا خودکار بدون متن قابل استخراج باقی مانده‌اند.",
        href: "/sources",
        tone: "warning",
        count: failedInputs,
      });
    }
    const telegramFailed = publishing.data?.totals?.telegram_failed ?? 0;
    if (telegramFailed > 0) {
      rows.push({
        id: "publishing",
        title: `${faNumber(telegramFailed)} ارسال تلگرام ناموفق`,
        detail: "کارهای انتشار ناموفق را در صف انتشار تلاش دوباره کنید.",
        href: "/publishing",
        tone: "error",
        count: telegramFailed,
      });
    }
    const blogInReview = publishing.data?.blog_by_status?.in_review ?? 0;
    if (blogInReview > 0) {
      rows.push({
        id: "blog",
        title: `${faNumber(blogInReview)} مقاله بلاگ در بازبینی`,
        detail: "مقاله‌های منتظر تصمیم تحریریه را تأیید یا رد کنید.",
        href: "/blog/studio",
        tone: "warning",
        count: blogInReview,
      });
    }
    const unchecked = data?.quality.not_checked ?? 0;
    if (unchecked > 0 && (data?.quality.checks ?? 0) === 0) {
      rows.push({
        id: "quality",
        title: `${faNumber(unchecked)} خروجی بدون کنترل کیفیت`,
        detail: "پیش از انتشار، ارزیابی قطعی را روی خروجی‌های این چرخه اجرا کنید.",
        href: `/cycles/${cycle.id}/quality`,
        tone: "warning",
        count: unchecked,
      });
    }
    return rows.slice(0, 5);
  }, [cycle.id, data, failedContent, pendingTopics.data, publishing.data, queue.data, stats]);

  if (dashboard.loading) return <LoadingBlock label="در حال جمع‌آوری وضعیت چرخه…" />;
  if (dashboard.error) return <ErrorState message={dashboard.error} retry={dashboard.reload} />;
  if (!data) return <EmptyState title="داده‌ای برای این چرخه پیدا نشد." />;

  const qualityProgress = data.quality.checks;
  const qualityTotal = data.quality.items;
  const telegram = publishing.data?.telegram_by_status ?? {};
  const blog = publishing.data?.blog_by_status ?? {};

  return (
    <>
      <PageHeader
        eyebrow="نمای کلی فضای کاری"
        title="داشبورد هفتگی"
        subtitle={`نمای زنده تولید محتوا · ${faDate(cycle.created_at)}`}
        actions={
          <div className="header-actions">
            <label className="cycle-select">
              <span className="tiny muted">چرخه</span>
              <select
                value={cycle.id}
                onChange={(event) => onSelectCycle(event.target.value)}
                aria-label="انتخاب چرخه هفتگی"
              >
                {cycles.map((item) => (
                  <option key={item.id} value={item.id}>
                    {faDate(item.created_at)} · {labelOf(STATUS_LABELS, item.status)}
                  </option>
                ))}
              </select>
            </label>
            <Badge tone={statusTone(cycle.status)}>{labelOf(STATUS_LABELS, cycle.status)}</Badge>
            <Link className="button button-ghost" href={`/cycles/${cycle.id}/discovery`}>
              مشاهده چرخه
            </Link>
          </div>
        }
      />

      <div className="stat-grid stat-grid-5">
        <StatCard
          label="موضوعات کشف‌شده"
          value={faNumber(data.pipeline.discovery_total)}
          hint={`هدف ${faNumber(data.pipeline.discovery_expected)} موضوع`}
          tone="sky"
          progress={{ current: data.pipeline.discovery_total, total: data.pipeline.discovery_expected }}
        />
        <StatCard
          label="تأییدشده"
          value={faNumber(approvedTotal)}
          hint={`از ${faNumber(approvalExpected)} موضوع هدف`}
          tone="green"
          progress={{ current: approvedTotal, total: approvalExpected }}
        />
        <StatCard
          label="پژوهش تکمیل‌شده"
          value={faNumber(data.pipeline.research_completed)}
          hint={`از ${faNumber(data.pipeline.research_expected)} موضوع تأییدشده`}
          tone="sky"
          progress={{ current: data.pipeline.research_completed, total: data.pipeline.research_expected }}
        />
        <StatCard
          label="خروجی تولیدشده"
          value={faNumber(contentTotal)}
          hint={`از ${faNumber(contentExpected)} خروجی این چرخه`}
          tone="green"
          progress={{ current: contentTotal, total: contentExpected }}
        />
        <StatCard
          label="کنترل کیفیت"
          value={faNumber(qualityProgress)}
          hint={`از ${faNumber(qualityTotal)} خروجی بررسی‌شده`}
          tone={qualityProgress >= qualityTotal && qualityTotal > 0 ? "green" : "amber"}
          progress={{ current: qualityProgress, total: qualityTotal }}
        />
      </div>

      <SectionCard
        title="خط تولید محتوای هفتگی"
        description="از کشف موضوع تا کنترل کیفیت؛ هر مرحله را باز کنید."
        action={<Link className="text-link" href={`/cycles/${cycle.id}/discovery`}>جزئیات چرخه</Link>}
      >
        <div className="pipeline-grid">
          <PipelineStage
            icon={Compass}
            label="کشف موضوع"
            current={data.pipeline.discovery_total}
            total={data.pipeline.discovery_expected}
            href={`/cycles/${cycle.id}/${STAGE_LINKS.discovery}`}
          />
          <PipelineStage
            icon={CheckCircle2}
            label="تأیید انسانی"
            current={approvedTotal}
            total={approvalExpected}
            href={`/cycles/${cycle.id}/${STAGE_LINKS.approvals}`}
          />
          <PipelineStage
            icon={BookOpen}
            label="پژوهش"
            current={data.pipeline.research_completed}
            total={data.pipeline.research_expected}
            href={`/cycles/${cycle.id}/${STAGE_LINKS.research}`}
          />
          <PipelineStage
            icon={Layers}
            label="تولید محتوا"
            current={contentTotal}
            total={contentExpected}
            href={`/cycles/${cycle.id}/${STAGE_LINKS.content}`}
          />
          <PipelineStage
            icon={ShieldCheck}
            label="کنترل کیفیت"
            current={qualityProgress}
            total={qualityTotal}
            href={`/cycles/${cycle.id}/${STAGE_LINKS.quality}`}
          />
        </div>
        <div className="channel-list channel-list-inline">
          {CHANNEL_ORDER.map((channel) => {
            const bucket = data.content_by_channel[channel];
            const total = bucket?.total ?? 0;
            const expected = bucket?.expected ?? 0;
            return (
              <div className="channel-row" key={channel}>
                <div className="channel-row-head">
                  <span>{CHANNEL_LABELS[channel]}</span>
                  <span className="mono small">
                    {faNumber(total)} / {faNumber(expected)}
                  </span>
                </div>
                <ProgressBar current={total} total={expected} tone="green" />
              </div>
            );
          })}
        </div>
      </SectionCard>

      <div className="grid-two">
        <SectionCard
          title="مقایسه دسته‌بندی‌ها"
          description="عملکرد دو حوزه اصلی در برابر سهمیه هفتگی"
        >
          <div className="compare-table">
            <div className="compare-head">
              <span>مرحله</span>
              <span>هوش مصنوعی</span>
              <span>آکادمیک</span>
            </div>
            <CompareRow
              label="کشف موضوع"
              ai={categories.ai?.discovered ?? 0}
              aiTarget={categories.ai?.target ?? 0}
              academic={categories.academic?.discovered ?? 0}
              academicTarget={categories.academic?.target ?? 0}
            />
            <CompareRow
              label="تأییدشده"
              ai={data.pipeline.approved.ai ?? 0}
              aiTarget={data.pipeline.approval_expected.ai ?? 0}
              academic={data.pipeline.approved.academic ?? 0}
              academicTarget={data.pipeline.approval_expected.academic ?? 0}
            />
            <CompareRow
              label="پژوهش تکمیل"
              ai={researchByCategory.ai?.completed ?? 0}
              aiTarget={data.pipeline.approval_expected.ai ?? 0}
              academic={researchByCategory.academic?.completed ?? 0}
              academicTarget={data.pipeline.approval_expected.academic ?? 0}
            />
            <CompareRow
              label="محتوای تولیدی"
              ai={generatedByCategory.ai ?? 0}
              aiTarget={generatedTarget(data, "ai")}
              academic={generatedByCategory.academic ?? 0}
              academicTarget={generatedTarget(data, "academic")}
            />
          </div>
        </SectionCard>

        <SectionCard
          title="نیازمند اقدام شما"
          description={
            attention.length > 0
              ? `${faNumber(attention.length)} گلوگاه باز در این چرخه`
              : "مورد بازی باقی نمانده است."
          }
        >
          {attention.length === 0 ? (
            <EmptyState
              title="همه‌چیز در مسیر است"
              description="در این چرخه موردی برای اقدام فوری گزارش نشده است."
            />
          ) : (
            <ul className="attention-list">
              {attention.map((row) => (
                <li key={row.id} className="attention-row">
                  <span className={`attention-icon tone-${row.tone}`} aria-hidden="true">
                    {row.tone === "error" ? <AlertTriangle size={16} /> : <Clock size={16} />}
                  </span>
                  <div className="attention-copy">
                    <strong>{row.title}</strong>
                    <span className="muted small">{row.detail}</span>
                  </div>
                  <Link className="button button-ghost button-small" href={row.href}>
                    رسیدگی
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>

      <div className="grid-two">
        <SectionCard
          title="فعالیت‌های اخیر"
          description={isAdmin ? "آخرین رویدادهای ثبت‌شده در سیستم" : "آخرین جریان‌های این چرخه"}
          action={
            isAdmin ? <Link className="text-link" href="/admin">گزارش کامل</Link> : undefined
          }
        >
          {isAdmin && audit.loading ? <LoadingBlock label="در حال خواندن رویدادها…" /> : null}
          {isAdmin && audit.error ? (
            <InlineAlert tone="warning" title="رویدادها در دسترس نیست">
              {audit.error}
            </InlineAlert>
          ) : null}
          {isAdmin && (audit.data?.items.length ?? 0) > 0 ? (
            <ol className="activity-list">
              {audit.data?.items.map((event) => (
                <li key={event.id} className="activity-row">
                  <span className="activity-dot" aria-hidden="true">
                    <Activity size={14} />
                  </span>
                  <div>
                    <strong>{auditLabel(event.event_type)}</strong>
                    <span className="muted small">
                      {event.actor} · {faDate(event.created_at)}
                    </span>
                  </div>
                </li>
              ))}
            </ol>
          ) : !isAdmin ? (
            <WorkflowActivity workflows={data.workflows} />
          ) : (
            <EmptyState title="رویدادی ثبت نشده" description="با فعالیت در سیستم، رویدادها اینجا نمایش داده می‌شوند." />
          )}
        </SectionCard>

        <SectionCard
          title="انتشار و کیفیت"
          description="وضعیت صف انتشار و ارزیابی این چرخه"
          action={<Link className="text-link" href="/publishing">مدیریت انتشار</Link>}
        >
          <div className="mini-bars">
            <MiniBar label="تلگرام · ارسال‌شده" value={telegram.sent ?? 0} total={sumValues(telegram)} tone="green" />
            <MiniBar label="تلگرام · در صف" value={(telegram.pending ?? 0) + (telegram.scheduled ?? 0)} total={sumValues(telegram)} tone="sky" />
            <MiniBar label="تلگرام · ناموفق" value={telegram.failed ?? 0} total={sumValues(telegram)} tone="red" />
            <MiniBar label="بلاگ · منتشرشده" value={blog.published ?? 0} total={sumValues(blog)} tone="green" />
            <MiniBar label="بلاگ · در بازبینی" value={blog.in_review ?? 0} total={sumValues(blog)} tone="amber" />
          </div>
          <div className="quality-summary">
            <div>
              <span className="big-number tone-green">{faNumber(data.quality.passed)}</span>
              <span className="muted">قبول</span>
            </div>
            <div>
              <span className="big-number tone-red">{faNumber(data.quality.failed)}</span>
              <span className="muted">نیازمند اصلاح</span>
            </div>
            <div>
              <span className="big-number">{faNumber(data.quality.not_checked)}</span>
              <span className="muted">بررسی‌نشده</span>
            </div>
          </div>
          <p className="muted small">
            {data.quality.checks > 0
              ? `${faPercent(data.quality.passed, data.quality.items)} از موارد بررسی‌شده قبول شده‌اند.`
              : "هنوز کنترل کیفیت روی خروجی‌های این چرخه اجرا نشده است."}
          </p>
        </SectionCard>
      </div>

      <SectionCard
        title="منابع ورودی"
        description="ورودی دستی در برابر کشف خودکار"
        action={<Link className="text-link" href="/sources">مدیریت منابع</Link>}
      >
        {inputStats.loading ? <LoadingBlock label="در حال خواندن آمار منابع…" /> : null}
        {inputStats.error ? (
          <InlineAlert tone="warning" title="آمار منابع در دسترس نیست">
            {inputStats.error}
          </InlineAlert>
        ) : null}
        {stats ? (
          <div className="inline-stats">
            <div>
              <strong>{faNumber(stats.manual)}</strong>
              <span className="muted small">ورودی دستی</span>
            </div>
            <div>
              <strong>{faNumber(stats.automated)}</strong>
              <span className="muted small">کشف خودکار</span>
            </div>
            <div>
              <strong className="tone-red">{faNumber(stats.failed)}</strong>
              <span className="muted small">ناموفق</span>
            </div>
            <div>
              <strong>{faNumber(stats.total)}</strong>
              <span className="muted small">کل منابع</span>
            </div>
            <Link className="button button-ghost button-small" href="/inputs">
              <Sparkles size={14} aria-hidden="true" />
              ثبت ورودی چندمنبعی
            </Link>
          </div>
        ) : null}
      </SectionCard>
    </>
  );
}

interface WorkflowQueue {
  pending: number;
  running: number;
  failed: number;
  completed: number;
  partial: number;
  cancelled: number;
}

function PipelineStage({
  icon: Icon,
  label,
  current,
  total,
  href,
}: {
  icon: LucideIcon;
  label: string;
  current: number;
  total: number;
  href: string;
}) {
  const ratio = total > 0 ? current / total : 0;
  const status = ratio >= 1 ? "done" : ratio > 0 ? "partial" : "pending";
  return (
    <Link className={`pipeline-stage is-${status}`} href={href}>
      <span className="pipeline-stage-icon" aria-hidden="true">
        <Icon size={17} />
      </span>
      <div className="pipeline-stage-copy">
        <strong>{label}</strong>
        <span className="mono small">
          {faNumber(current)} / {faNumber(total)}
        </span>
      </div>
      <div className="pipeline-stage-progress">
        <ProgressBar
          current={current}
          total={total}
          tone={status === "done" ? "green" : status === "partial" ? "amber" : "sky"}
        />
        <span className="tiny muted">
          {status === "done" ? "تکمیل‌شده" : status === "partial" ? "در جریان" : "در انتظار"}
        </span>
      </div>
      <ChevronLeft size={15} className="pipeline-stage-chevron" aria-hidden="true" />
    </Link>
  );
}

function CompareRow({
  label,
  ai,
  aiTarget,
  academic,
  academicTarget,
}: {
  label: string;
  ai: number;
  aiTarget: number;
  academic: number;
  academicTarget: number;
}) {
  return (
    <div className="compare-row">
      <div className="compare-label">
        <strong>{label}</strong>
        <span className="tiny muted">
          مجموع {faNumber(ai + academic)} از {faNumber(aiTarget + academicTarget)}
        </span>
      </div>
      <CompareCell value={ai} target={aiTarget} />
      <CompareCell value={academic} target={academicTarget} />
    </div>
  );
}

function CompareCell({ value, target }: { value: number; target: number }) {
  return (
    <div className="compare-cell">
      <div>
        <strong>{faNumber(value)}</strong>
        <span className="tiny muted"> / {faNumber(target)}</span>
        <span className="tiny muted compare-percent">{faPercent(value, target)}</span>
      </div>
      <ProgressBar current={value} total={target} tone="accent" />
    </div>
  );
}

function MiniBar({
  label,
  value,
  total,
  tone,
}: {
  label: string;
  value: number;
  total: number;
  tone: "green" | "amber" | "red" | "sky";
}) {
  return (
    <div className="mini-bar-row">
      <span>{label}</span>
      <span className="mono small">{faNumber(value)}</span>
      <ProgressBar current={value} total={total} tone={tone} compact />
    </div>
  );
}

function WorkflowActivity({ workflows }: { workflows: Dashboard["workflows"] }) {
  if (workflows.length === 0) {
    return <EmptyState title="اجرایی ثبت نشده" description="با شروع کشف موضوع، اولین جریان ساخته می‌شود." />;
  }
  return (
    <ol className="activity-list">
      {workflows.slice(0, 8).map((workflow) => (
        <li key={workflow.id} className="activity-row">
          <span className="activity-dot" aria-hidden="true">
            <RefreshCw size={14} />
          </span>
          <div>
            <strong>{workflowTypeLabel(workflow.workflow_type)}</strong>
            <span className="muted small">
              {labelOf(STATUS_LABELS, workflow.status)} · {faNumber(workflow.progress)}٪ ·{" "}
              {faDate(workflow.created_at)}
            </span>
          </div>
          <Badge tone={statusTone(workflow.status)}>{labelOf(STATUS_LABELS, workflow.status)}</Badge>
        </li>
      ))}
    </ol>
  );
}

function categoryMeta(cycle: Cycle): Record<string, CategoryMeta> {
  const result: Record<string, CategoryMeta> = {};
  const raw = cycle.extra_metadata?.categories;
  if (Array.isArray(raw)) {
    for (const entry of raw) {
      if (!entry || typeof entry !== "object") continue;
      const record = entry as Record<string, unknown>;
      const slug = typeof record.slug === "string" ? record.slug : null;
      if (!slug) continue;
      result[slug] = {
        discovered: toNumber(record.discovered),
        target: toNumber(record.target),
      };
    }
  }
  for (const [slug, target] of Object.entries(cycle.category_targets ?? {})) {
    result[slug] = {
      discovered: result[slug]?.discovered ?? 0,
      target: result[slug]?.target || toNumber(target),
    };
  }
  return result;
}

function generatedTarget(data: Dashboard, slug: string): number {
  const approved = data.pipeline.approved[slug] ?? 0;
  const reels = data.pipeline.reels_expected[slug] ?? 0;
  const longForm = data.pipeline.long_form_expected[slug] ?? 0;
  return approved + reels + longForm * 2;
}

function auditLabel(eventType: string): string {
  const labels: Record<string, string> = {
    user_login: "ورود کاربر",
    cycle_created: "ایجاد چرخه",
    content_published: "انتشار محتوا",
    publish_confirm: "تأیید انتشار",
    quality_check: "کنترل کیفیت",
    content_review: "بازبینی محتوا",
    selection_updated: "به‌روزرسانی انتخاب",
    submission_created: "ثبت ورودی چندمنبعی",
    blog_article_published: "انتشار مقاله بلاگ",
    workflow_failed: "شکست جریان",
  };
  return labels[eventType] ?? eventType;
}

function toNumber(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : Number(value) || 0;
}

function sumValues(values: Record<string, number> | number[]): number {
  const list = Array.isArray(values) ? values : Object.values(values);
  return list.reduce((sum, value) => sum + (Number(value) || 0), 0);
}
