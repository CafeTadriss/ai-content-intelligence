"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Compass,
  FileText,
  FlaskConical,
  Image as ImageIcon,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  Square,
  Workflow as WorkflowIcon,
} from "lucide-react";

import { useToast } from "@/components/toast";
import {
  Badge,
  EmptyState,
  ErrorState,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  ProgressBar,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import {
  faDate,
  faNumber,
  labelOf,
  STATUS_LABELS,
  statusTone,
  workflowTypeLabel,
} from "@/lib/format";
import type { ApprovalStatus, CycleOverview, Dashboard, Workflow } from "@/lib/types";
import { usePolling, useResource } from "@/lib/use-api";

interface StageView {
  key: string;
  title: string;
  icon: typeof Compass;
  current: number;
  target: number | null;
  detail: string;
  href: string;
  status: "done" | "active" | "waiting";
}

export default function CycleOverviewPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const { push } = useToast();

  const overview = useResource<CycleOverview>(`cycle:overview:${cycleId}`, () =>
    apiGet<CycleOverview>(`/cycles/${cycleId}/overview`),
  );
  const dashboard = useResource<Dashboard>(`cycle:dashboard:${cycleId}`, () =>
    apiGet<Dashboard>(`/cycles/${cycleId}/dashboard`),
  );
  const approvals = useResource<ApprovalStatus>(`cycle:approvals:${cycleId}`, () =>
    apiGet<ApprovalStatus>(`/cycles/${cycleId}/approvals`),
  );

  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const cycle = overview.data;
  const running = cycle?.status === "running" || dashboard.data?.workflows.some((w) => w.status === "running");

  usePolling(Boolean(running), () => {
    overview.reload();
    dashboard.reload();
    approvals.reload();
  }, 5000);

  const reloadAll = useCallback(() => {
    overview.reload();
    dashboard.reload();
    approvals.reload();
  }, [overview, dashboard, approvals]);

  async function startDiscovery() {
    setBusy("discovery");
    setError(null);
    try {
      await apiPost(`/cycles/${cycleId}/discovery/start`);
      push({ title: "کشف موضوع آغاز شد", tone: "success" });
      reloadAll();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  async function cancelWorkflow(workflow: Workflow) {
    setBusy(workflow.id);
    setError(null);
    try {
      await apiPost(`/workflows/${workflow.id}/cancel`);
      push({ title: "جریان لغو شد", tone: "success" });
      reloadAll();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  if (overview.loading && !overview.data) {
    return <LoadingBlock label="در حال آماده‌سازی نمای کلی چرخه…" />;
  }
  if (overview.error) {
    return <ErrorState message={overview.error} retry={overview.reload} />;
  }
  if (!cycle) {
    return <EmptyState title="چرخه پیدا نشد" description="شناسه چرخه معتبر نیست یا حذف شده است." />;
  }

  const stats = cycle.stats;
  const pipeline = dashboard.data?.pipeline;
  const contentByChannel = dashboard.data?.content_by_channel ?? {};
  const contentExpected = Object.values(contentByChannel).reduce((sum, item) => sum + item.expected, 0);
  const contentTotal = Object.values(contentByChannel).reduce((sum, item) => sum + item.total, 0);
  const quality = dashboard.data?.quality;

  const approved = pipeline ? sum(pipeline.approved) : 0;
  const approvalTarget = pipeline ? sum(pipeline.approval_expected) : 0;
  const reels = pipeline ? sum(pipeline.reels) : 0;
  const reelsTarget = pipeline ? sum(pipeline.reels_expected) : 0;
  const longForm = pipeline ? sum(pipeline.long_form) : 0;
  const longFormTarget = pipeline ? sum(pipeline.long_form_expected) : 0;

  const stages: StageView[] = [
    stage("sources", "ورود منابع", Layers, stats.sources_total, null, `${faNumber(stats.sources_processed)} پردازش‌شده`, `/cycles/${cycleId}/inputs`),
    stage("discovery", "کشف موضوع", Search, pipeline?.discovery_total ?? 0, pipeline?.discovery_expected ?? null, `${faNumber(pipeline?.discovery_total ?? 0)} از ${faNumber(pipeline?.discovery_expected ?? 0)}`, `/cycles/${cycleId}/discovery`),
    stage("approval", "تأیید موضوعات", ShieldCheck, approved, approvalTarget, `${faNumber(approved)} از ${faNumber(approvalTarget)}`, `/cycles/${cycleId}/approvals`),
    stage("reels", "انتخاب ریلز", ImageIcon, reels, reelsTarget, `${faNumber(reels)} از ${faNumber(reelsTarget)}`, `/cycles/${cycleId}/selections/reels`),
    stage("long", "انتخاب بلندمدت", FileText, longForm, longFormTarget, `${faNumber(longForm)} از ${faNumber(longFormTarget)}`, `/cycles/${cycleId}/selections/long-form`),
    stage("research", "پژوهش", FlaskConical, pipeline?.research_completed ?? 0, pipeline?.research_expected ?? null, `${faNumber(pipeline?.research_completed ?? 0)} بریف آماده`, `/cycles/${cycleId}/research`),
    stage("content", "تولید محتوا", Layers, contentTotal, contentExpected || null, `${faNumber(contentTotal)} از ${faNumber(contentExpected)}`, `/cycles/${cycleId}/content`),
    stage("quality", "کنترل کیفیت", ClipboardCheck, quality?.passed ?? 0, quality?.checks ?? null, `${faNumber(quality?.passed ?? 0)} قبول از ${faNumber(quality?.checks ?? 0)}`, `/cycles/${cycleId}/quality`),
  ];

  const pendingApprovals = approvals.data
    ? Object.values(approvals.data.pending).reduce((sum, value) => sum + value, 0)
    : 0;
  const activeWorkflow = dashboard.data?.workflows.find(
    (workflow) => workflow.status === "running" || workflow.status === "pending",
  );
  const failedWorkflows = (dashboard.data?.workflows ?? []).filter((workflow) => workflow.status === "failed");
  const recentWorkflows = (dashboard.data?.workflows ?? []).slice(0, 6);

  return (
    <>
      <PageHeader
        eyebrow="CYCLE OVERVIEW"
        title="نمای کلی چرخه"
        subtitle="وضعیت واقعی هر مرحله، اقدامات انسانی و فعالیت‌های اخیر — همه از داده‌های ذخیره‌شده."
        actions={
          <div className="header-actions">
            <button type="button" className="button button-ghost button-small" onClick={reloadAll}>
              <RefreshCw size={14} aria-hidden="true" />
              به‌روزرسانی
            </button>
            <button
              type="button"
              className="button button-small"
              onClick={startDiscovery}
              disabled={busy === "discovery" || cycle.status === "running"}
            >
              {busy === "discovery" ? (
                <Loader2 size={14} className="spin" aria-hidden="true" />
              ) : (
                <Play size={14} aria-hidden="true" />
              )}
              {cycle.status === "running" ? "کشف در حال اجراست" : "شروع کشف"}
            </button>
          </div>
        }
      />

      {error ? <InlineAlert tone="error" title="عملیات انجام نشد">{error}</InlineAlert> : null}
      {cycle.error_message ? (
        <InlineAlert tone="error" title="خطای ثبت‌شده چرخه">{cycle.error_message}</InlineAlert>
      ) : null}

      <div className="stat-grid stat-grid-4">
        <StatCard label="منابع ورودی" value={stats.sources_total} hint={`${faNumber(stats.sources_processed)} پردازش‌شده`} tone="sky" />
        <StatCard label="فرصت‌های محتوا" value={stats.opportunities_total} hint="خوشه‌های ساخته‌شده از منابع" tone="violet" />
        <StatCard label="موضوعات" value={stats.topics_total} hint={`${faNumber(stats.topics_approved)} تأییدشده`} tone="green" />
        <StatCard label="نیازمند اقدام" value={stats.pending_actions} hint="تأیید موضوع یا بازبینی محتوا" tone={stats.pending_actions > 0 ? "amber" : "neutral"} />
      </div>

      <SectionCard
        title="خط تولید چرخه"
        description="هر مرحله با تعداد واقعی و هدف خوانده‌شده از تنظیمات نویسنده نمایش داده می‌شود."
      >
        {dashboard.loading && !dashboard.data ? <LoadingBlock label="در حال خواندن خط تولید…" /> : null}
        {dashboard.error ? <ErrorState message={dashboard.error} retry={dashboard.reload} /> : null}
        {dashboard.data ? (
          <div className="pipeline-grid">
            {stages.map((item, index) => (
              <Link key={item.key} href={item.href} className={`pipeline-stage is-${item.status}`}>
                <span className="pipeline-index">{faNumber(index + 1)}</span>
                <span className="pipeline-icon" aria-hidden="true">
                  <item.icon size={16} />
                </span>
                <span className="pipeline-copy">
                  <strong>{item.title}</strong>
                  <small>{item.detail}</small>
                </span>
                <Badge tone={item.status === "done" ? "green" : item.status === "active" ? "amber" : "neutral"}>
                  {item.status === "done" ? "تکمیل" : item.status === "active" ? "در جریان" : "در انتظار"}
                </Badge>
                {item.target !== null && item.target > 0 ? (
                  <ProgressBar current={item.current} total={item.target} compact />
                ) : null}
              </Link>
            ))}
          </div>
        ) : null}
      </SectionCard>

      <div className="grid-two">
        <SectionCard
          title="اقدامات موردنیاز"
          description="دروازه‌های انسانی هرگز خودکار تأیید نمی‌شوند."
          action={
            <Badge tone={stats.pending_actions > 0 ? "amber" : "green"}>
              {stats.pending_actions > 0 ? `${faNumber(stats.pending_actions)} مورد` : "بدون مورد"}
            </Badge>
          }
        >
          <div className="pending-list">
            <PendingRow
              icon={ShieldCheck}
              title="تأیید موضوعات"
              detail={pendingApprovals > 0 ? `${faNumber(pendingApprovals)} موضوع در انتظار تصمیم` : "همه موضوعات تعیین تکلیف شده‌اند"}
              href={`/cycles/${cycleId}/approvals`}
              active={pendingApprovals > 0}
            />
            <PendingRow
              icon={FileText}
              title="بازبینی محتوا"
              detail={
                stats.content_pending_review > 0
                  ? `${faNumber(stats.content_pending_review)} خروجی در انتظار بازبینی`
                  : "خروجی‌ای در انتظار بازبینی نیست"
              }
              href={`/cycles/${cycleId}/content`}
              active={stats.content_pending_review > 0}
            />
            <PendingRow
              icon={ImageIcon}
              title="تصاویر و کنترل کیفیت"
              detail={quality ? `${faNumber(quality.failed)} مورد ناموفق از ${faNumber(quality.checks)} بررسی` : "گزارشی ثبت نشده"}
              href={`/cycles/${cycleId}/quality`}
              active={(quality?.failed ?? 0) > 0}
            />
          </div>
        </SectionCard>

        <SectionCard
          title="وضعیت جریان"
          description="آخرین اجراهای ثبت‌شده برای این چرخه."
          action={
            activeWorkflow ? (
              <button
                type="button"
                className="button button-ghost button-small"
                onClick={() => cancelWorkflow(activeWorkflow)}
                disabled={busy === activeWorkflow.id}
              >
                {busy === activeWorkflow.id ? (
                  <Loader2 size={14} className="spin" aria-hidden="true" />
                ) : (
                  <Square size={13} aria-hidden="true" />
                )}
                لغو جریان فعال
              </button>
            ) : null
          }
        >
          {recentWorkflows.length === 0 ? (
            <EmptyState title="جریانی اجرا نشده" description="با شروع کشف، اولین جریان در این بخش ثبت می‌شود." />
          ) : (
            <ul className="activity-feed">
              {recentWorkflows.map((workflow) => (
                <li key={workflow.id}>
                  <span className={`activity-dot tone-${statusTone(workflow.status)}`} aria-hidden="true" />
                  <div>
                    <strong>{workflowTypeLabel(workflow.workflow_type)}</strong>
                    <small>
                      {labelOf(STATUS_LABELS, workflow.status)} · {faDate(workflow.started_at ?? workflow.created_at)}
                    </small>
                  </div>
                  <Badge tone={statusTone(workflow.status)}>{labelOf(STATUS_LABELS, workflow.status)}</Badge>
                </li>
              ))}
            </ul>
          )}
          {failedWorkflows.length > 0 ? (
            <InlineAlert tone="warning" title="جریان‌های ناموفق">
              {faNumber(failedWorkflows.length)} جریان نیازمند بررسی است.{" "}
              <Link className="text-link" href={`/cycles/${cycleId}/monitoring`}>
                مشاهده در پایش
              </Link>
            </InlineAlert>
          ) : null}
        </SectionCard>
      </div>

      <SectionCard
        title="شاخص‌های کلیدی"
        description="همه اعداد از ردیف‌های ذخیره‌شده محاسبه می‌شوند."
      >
        <div className="kpi-strip">
          <Kpi icon={Compass} label="موضوعات پیشنهادی" value={stats.topics_total} href={`/cycles/${cycleId}/topics`} />
          <Kpi icon={CheckCircle2} label="موضوعات تأییدشده" value={stats.topics_approved} href={`/cycles/${cycleId}/approvals`} />
          <Kpi icon={FlaskConical} label="بریف‌های پژوهش" value={pipeline?.research_completed ?? 0} href={`/cycles/${cycleId}/research`} />
          <Kpi icon={FileText} label="خروجی‌های تولیدشده" value={stats.content_total} href={`/cycles/${cycleId}/content`} />
          <Kpi icon={ShieldCheck} label="خروجی‌های تأییدشده" value={stats.content_approved} href={`/cycles/${cycleId}/quality`} />
          <Kpi icon={WorkflowIcon} label="انتخاب‌های کانال" value={stats.selections_total} href={`/cycles/${cycleId}/selections/reels`} />
        </div>
      </SectionCard>
    </>
  );
}

function stage(
  key: string,
  title: string,
  icon: typeof Compass,
  current: number,
  target: number | null,
  detail: string,
  href: string,
): StageView {
  const status: StageView["status"] =
    current <= 0 ? "waiting" : target !== null && target > 0 && current >= target ? "done" : "active";
  return { key, title, icon, current, target, detail, href, status };
}

function sum(values: Record<string, number>): number {
  return Object.values(values).reduce((total, value) => total + value, 0);
}

function PendingRow({
  icon: Icon,
  title,
  detail,
  href,
  active,
}: {
  icon: typeof ShieldCheck;
  title: string;
  detail: string;
  href: string;
  active: boolean;
}) {
  return (
    <Link className={active ? "pending-row is-active" : "pending-row"} href={href}>
      <span className="pending-icon" aria-hidden="true">
        <Icon size={16} />
      </span>
      <span className="pending-copy">
        <strong>{title}</strong>
        <small>{detail}</small>
      </span>
      {active ? <AlertTriangle size={15} aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />}
      <ArrowLeft size={14} aria-hidden="true" />
    </Link>
  );
}

function Kpi({
  icon: Icon,
  label,
  value,
  href,
}: {
  icon: typeof Compass;
  label: string;
  value: number;
  href: string;
}) {
  return (
    <Link className="kpi" href={href}>
      <span className="kpi-icon" aria-hidden="true">
        <Icon size={16} />
      </span>
      <span>
        <small>{label}</small>
        <strong>{faNumber(value)}</strong>
      </span>
      <ArrowLeft size={14} aria-hidden="true" />
    </Link>
  );
}
