"use client";

import Link from "next/link";

import { Badge, Card, EmptyState, ErrorState, InlineAlert, KeyValue, LoadingBlock, PageHeader, ProgressBar, SectionCard, StatCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { CHANNEL_LABELS, CHANNEL_ORDER, faDate, faNumber, faPercent, labelOf, SOURCE_TYPE_LABELS, STATUS_LABELS, statusTone } from "@/lib/format";
import type { Cycle, Dashboard, InputSourceStats, Page } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const SOURCE_TYPE_KEYS = ["web", "youtube", "text", "pdf", "rss"] as const;

export default function DashboardPage() {
  const cycles = useResource<Page<Cycle>>("cycles", () => apiGet<Page<Cycle>>("/cycles", { limit: 1 }));

  if (cycles.loading) return <LoadingBlock />;
  if (cycles.error) return <ErrorState message={cycles.error} retry={cycles.reload} />;

  const cycle = cycles.data?.items[0];
  if (!cycle) {
    return (
      <>
        <PageHeader
          title="داشبورد هفتگی"
          subtitle="هنوز چرخه‌ای ساخته نشده است. برای شروع، اولین چرخه تولید محتوا را بسازید."
        />
        <Card>
          <EmptyState
            title="اولین چرخه را بسازید"
            description="هر چرخه از کشف موضوع آغاز می‌شود و با خروجی فارسی کانال‌ها پایان می‌یابد؛ تعداد هدف از تنظیمات نویسنده خوانده می‌شود."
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

  return <CycleDashboard cycle={cycle} />;
}

function CycleDashboard({ cycle }: { cycle: Cycle }) {
  const dashboard = useResource<Dashboard>(`dashboard:${cycle.id}`, () =>
    apiGet<Dashboard>(`/cycles/${cycle.id}/dashboard`),
  );
  const inputStats = useResource<InputSourceStats>("input-stats", () => apiGet<InputSourceStats>("/inputs/stats"));

  if (dashboard.loading) return <LoadingBlock label="در حال جمع‌آوری وضعیت چرخه…" />;
  if (dashboard.error) return <ErrorState message={dashboard.error} retry={dashboard.reload} />;
  if (!dashboard.data) return <EmptyState title="داده‌ای برای این چرخه پیدا نشد." />;

  const data = dashboard.data;
  const stats = inputStats.data;
  const pipeline = data.pipeline;
  const approvedTotal = Object.values(pipeline.approved).reduce((sum, value) => sum + value, 0);
  const discoveryTotal = pipeline.discovery_total;
  const contentTotal = Object.values(data.content_totals).reduce((sum, value) => sum + value, 0);
  const approvalExpected = Object.values(pipeline.approval_expected).reduce((sum, value) => sum + value, 0);
  const reelsTotal = (pipeline.reels.ai ?? 0) + (pipeline.reels.academic ?? 0);
  const reelsExpected = Object.values(pipeline.reels_expected).reduce((sum, value) => sum + value, 0);
  const longTotal = (pipeline.long_form.ai ?? 0) + (pipeline.long_form.academic ?? 0);
  const longExpected = Object.values(pipeline.long_form_expected).reduce((sum, value) => sum + value, 0);
  const contentExpected = Object.values(data.content_by_channel).reduce(
    (sum, bucket) => sum + (bucket?.expected ?? 0),
    0,
  );

  return (
    <>
      <PageHeader
        eyebrow={`چرخه ${cycle.id.slice(0, 8)}`}
        title="داشبورد هفتگی"
        subtitle={`وضعیت زنده تولید محتوای فارسی — ${faDate(cycle.created_at)}`}
        actions={
          <div className="header-actions">
            <Badge tone={statusTone(cycle.status)}>{labelOf(STATUS_LABELS, cycle.status)}</Badge>
            <Link className="button button-ghost" href={`/cycles/${cycle.id}/discovery`}>
              مشاهده چرخه
            </Link>
          </div>
        }
      />

      <div className="stat-grid">
        <StatCard
          label="موضوعات کشف‌شده"
          value={faNumber(discoveryTotal)}
          hint={`هدف ${faNumber(pipeline.discovery_expected)} موضوع`}
          tone="sky"
          progress={{ current: discoveryTotal, total: pipeline.discovery_expected }}
        />
        <StatCard
          label="موضوعات تأییدشده"
          value={faNumber(approvedTotal)}
          hint={`${faNumber(pipeline.approval_expected.ai ?? 0)} هوش مصنوعی + ${faNumber(pipeline.approval_expected.academic ?? 0)} آکادمیک`}
          tone="green"
          progress={{ current: approvedTotal, total: approvalExpected }}
        />
        <StatCard
          label="انتخاب ریلز"
          value={faNumber(reelsTotal)}
          hint={`${faNumber(pipeline.reels_expected.ai ?? 0)} هوش مصنوعی + ${faNumber(pipeline.reels_expected.academic ?? 0)} آکادمیک`}
          tone="amber"
          progress={{ current: reelsTotal, total: reelsExpected }}
        />
        <StatCard
          label="انتخاب بلندمدت"
          value={faNumber(longTotal)}
          hint={`${faNumber(pipeline.long_form_expected.ai ?? 0)} هوش مصنوعی + ${faNumber(pipeline.long_form_expected.academic ?? 0)} آکادمیک`}
          tone="amber"
          progress={{ current: longTotal, total: longExpected }}
        />
        <StatCard
          label="پژوهش تکمیل‌شده"
          value={faNumber(pipeline.research_completed)}
          hint={`از ${faNumber(pipeline.research_expected)} موضوع تأییدشده`}
          tone="sky"
          progress={{ current: pipeline.research_completed, total: pipeline.research_expected }}
        />
        <StatCard
          label="خروجی تولیدشده"
          value={faNumber(contentTotal)}
          hint={`از ${faNumber(contentExpected)} خروجی هفتگی`}
          tone="green"
          progress={{ current: contentTotal, total: contentExpected }}
        />
      </div>

      <SectionCard
        title="منابع ورودی"
        description="ورودی دستی در برابر کشف خودکار"
        action={<Link className="text-link" href="/inputs">مدیریت منابع</Link>}
      >
        {inputStats.loading ? <LoadingBlock label="در حال خواندن آمار منابع…" /> : null}
        {inputStats.error ? (
          <InlineAlert tone="warning" title="آمار منابع در دسترس نیست">
            {inputStats.error}
          </InlineAlert>
        ) : null}
        {stats ? (
          <>
            <div className="stat-grid stat-grid-3">
              <StatCard label="منابع دستی" value={stats.manual} tone="sky" />
              <StatCard label="کشف خودکار" value={stats.automated} tone="violet" />
              <StatCard label="ناموفق" value={stats.failed} tone="red" />
            </div>
            <div className="key-grid key-grid-one">
              {SOURCE_TYPE_KEYS.map((key) => (
                <KeyValue key={key} label={SOURCE_TYPE_LABELS[key] ?? key} value={faNumber(stats.by_type[key] ?? 0)} />
              ))}
            </div>
            <p className="muted small">مجموع {faNumber(stats.total)} منبع ثبت‌شده</p>
          </>
        ) : null}
      </SectionCard>

      <div className="grid-two">
        <SectionCard
          title="قیف تولید"
          description="از کشف منبع تا محتوای آماده انتشار"
          action={<Link className="text-link" href={`/cycles/${cycle.id}/discovery`}>جزئیات</Link>}
        >
          <div className="funnel">
            <FunnelRow label="کشف موضوع" current={discoveryTotal} total={pipeline.discovery_expected} href={`/cycles/${cycle.id}/topics`} />
            <FunnelRow label="تأیید انسانی" current={approvedTotal} total={approvalExpected} href={`/cycles/${cycle.id}/approvals`} />
            <FunnelRow label="پژوهش" current={pipeline.research_completed} total={pipeline.research_expected} href={`/cycles/${cycle.id}/research`} />
            <FunnelRow label="تولید محتوا" current={contentTotal} total={contentExpected} href={`/cycles/${cycle.id}/content`} />
          </div>
        </SectionCard>

        <SectionCard
          title="توزیع کانال‌ها"
          description={`${faNumber(contentExpected)} خروجی هفتگی در چهار کانال`}
          action={<Link className="text-link" href={`/cycles/${cycle.id}/content`}>بسته‌ها</Link>}
        >
          <div className="channel-list">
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
      </div>

      <div className="grid-two">
        <SectionCard
          title="کنترل کیفیت"
          description="ارزیابی قطعی و قابل تکرار"
          action={<Link className="text-link" href={`/cycles/${cycle.id}/quality`}>بازبینی</Link>}
        >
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
              : "هنوز کنترل کیفیت اجرا نشده است."}
          </p>
        </SectionCard>

        <SectionCard title="آخرین اجراها" description="وضعیت جریان‌های پس‌زمینه">
          {data.workflows.length === 0 ? (
            <EmptyState title="اجرایی ثبت نشده" description="با شروع کشف موضوع، اولین جریان ساخته می‌شود." />
          ) : (
            <ul className="workflow-list">
              {data.workflows.slice(0, 6).map((workflow) => (
                <li key={workflow.id}>
                  <div>
                    <strong>{workflowLabel(workflow.workflow_type)}</strong>
                    <span className="muted small">{faDate(workflow.created_at)}</span>
                  </div>
                  <div className="workflow-meta">
                    <Badge tone={statusTone(workflow.status)}>{labelOf(STATUS_LABELS, workflow.status)}</Badge>
                    <span className="mono small">{faNumber(workflow.progress)}٪</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>
    </>
  );
}

function FunnelRow({ label, current, total, href }: { label: string; current: number; total: number; href: string }) {
  return (
    <Link href={href} className="funnel-row">
      <div className="funnel-row-head">
        <span>{label}</span>
        <span className="mono small">
          {faNumber(current)} / {faNumber(total)}
        </span>
      </div>
      <ProgressBar current={current} total={total} />
    </Link>
  );
}

function workflowLabel(type: string): string {
  const labels: Record<string, string> = {
    discovery: "کشف موضوع",
    research: "پژوهش",
    content_generation: "تولید محتوا",
    quality_check: "کنترل کیفیت",
  };
  return labels[type] ?? type;
}
