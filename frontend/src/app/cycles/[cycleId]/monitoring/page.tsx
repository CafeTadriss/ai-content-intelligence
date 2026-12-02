"use client";

import { useParams } from "next/navigation";

import { useAuth } from "@/components/auth-provider";
import { AutomationPolicyPanel } from "@/components/automation-policy-panel";
import { ActiveAgentHero, PipelineTracePanel } from "@/components/pipeline-trace";
import { ToolHealthPanel } from "@/components/tool-health-panel";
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
import { CancelWorkflowButton, isCancellable } from "@/components/workflow-cancel";
import { apiGet } from "@/lib/api";
import { faDate, faNumber, labelOf, STATUS_LABELS, statusTone, workflowTypeLabel } from "@/lib/format";
import type { CycleMetrics, CycleMonitoring, ToolLogSummary } from "@/lib/types";
import { usePolling, useResource } from "@/lib/use-api";

const STAGE_TONE: Record<string, "green" | "amber" | "red" | "sky" | "neutral"> = {
  completed: "green",
  running: "sky",
  pending: "neutral",
  partial: "amber",
  failed: "red",
  cancelled: "neutral",
};

export default function MonitoringPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const { user } = useAuth();
  const monitoring = useResource<CycleMonitoring>(`monitoring:${cycleId}`, () =>
    apiGet<CycleMonitoring>(`/cycles/${cycleId}/monitoring`),
  );

  const active = monitoring.data?.active_agent;
  const hasRunning = Boolean(
    active || monitoring.data?.workflows.some((workflow) => isCancellable(workflow.status)),
  );
  usePolling(hasRunning, monitoring.reload, 3500);

  if (monitoring.loading) return <LoadingBlock label="در حال خواندن پایش چرخه…" />;
  if (monitoring.error) return <ErrorState message={monitoring.error} retry={monitoring.reload} />;
  if (!monitoring.data) return <EmptyState title="اطلاعات پایشی موجود نیست" />;

  const data = monitoring.data;

  return (
    <>
      <PageHeader
        title="پایش چرخه"
        subtitle="وضعیت هر مرحله، عامل فعال، ردیابی ورودی/خروجی و سلامت ابزارها در یک نما."
        actions={
          <div className="header-actions">
            <Badge tone={statusTone(data.overall_status)}>{labelOf(STATUS_LABELS, data.overall_status)}</Badge>
            <button type="button" className="button button-ghost" onClick={monitoring.reload}>
              به‌روزرسانی
            </button>
          </div>
        }
      />

      <ActiveAgentHero trace={data.trace} />

      {data.metrics ? <MetricsCards metrics={data.metrics} /> : null}

      <div className="stat-grid stat-grid-4">
        <div className="stat-card tone-sky">
          <p className="stat-label">منابع متصل</p>
          <p className="stat-value">{faNumber(data.sources.attached)}</p>
          <p className="stat-hint">از {faNumber(data.sources.total)} منبع ثبت‌شده</p>
        </div>
        <div className="stat-card tone-amber">
          <p className="stat-label">منابع دارای خطا</p>
          <p className="stat-value">{faNumber(data.sources.failed)}</p>
          <p className="stat-hint">استخراج یا دسترسی ناموفق</p>
        </div>
        <div className="stat-card tone-violet">
          <p className="stat-label">خطاهای فعال</p>
          <p className="stat-value">{faNumber(data.errors.length)}</p>
          <p className="stat-hint">در مراحل چرخه</p>
        </div>
        <div className="stat-card tone-green">
          <p className="stat-label">شروع چرخه</p>
          <p className="stat-value small-value">{faDate(data.started_at)}</p>
          <p className="stat-hint">پایان: {faDate(data.completed_at)}</p>
        </div>
      </div>

      <SectionCard title="پیشرفت مراحل" description="ترتیب واقعی چرخه تولید محتوا">
        <div className="stack">
          {data.stages.map((stage) => (
            <div key={stage.key} className="stage-row">
              <div className="inline-between">
                <strong>{stage.label}</strong>
                <Badge tone={STAGE_TONE[stage.status] ?? "neutral"}>
                  {labelOf(STATUS_LABELS, stage.status)}
                </Badge>
              </div>
              <ProgressBar current={stage.progress} total={100} tone={stage.status === "failed" ? "red" : "sky"} />
              <div className="inline-between muted small">
                <span className="mono">{stage.key}</span>
                <span>{faNumber(stage.progress)}٪</span>
              </div>
              {stage.detail && Object.keys(stage.detail).length > 0 ? (
                <div className="stage-facts">
                  {Object.entries(stage.detail).map(([key, value]) => (
                    <span key={key} className="stage-fact">
                      <span>{stageDetailLabel(key)}</span>
                      <strong>{stageDetailValue(value)}</strong>
                    </span>
                  ))}
                </div>
              ) : null}
              {stage.error ? <InlineAlert tone="error" title="خطای مرحله">{stage.error}</InlineAlert> : null}
            </div>
          ))}
        </div>
      </SectionCard>

      <PipelineTracePanel trace={data.trace} />

      <ToolTimeline tools={data.tools} />

      <div className="grid-two">
        <SectionCard title="خطاها" description="آخرین خطاهای ثبت‌شده به‌تفکیک مرحله">
          {data.errors.length === 0 ? (
            <EmptyState title="خطایی ثبت نشده" description="همه مراحل بدون خطا اجرا شده‌اند." />
          ) : (
            <div className="mini-table">
              {data.errors.map((item, index) => (
                <div className="mini-row" key={`${item.stage}-${index}`}>
                  <span>
                    <Badge tone="red">{workflowTypeLabel(item.stage)}</Badge>{" "}
                    <span className="small">{item.message}</span>
                  </span>
                  <span className="muted small">{faDate(item.created_at)}</span>
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="جریان‌های اجرا" description="آخرین وضعیت هر نوع جریان و امکان لغو اجرای فعال">
          {data.workflows.length === 0 ? (
            <EmptyState title="جریانی ثبت نشده" />
          ) : (
            <div className="mini-table">
              {data.workflows.map((workflow) => (
                <div className="mini-row" key={workflow.id}>
                  <span>
                    <strong className="small">{workflowTypeLabel(workflow.type)}</strong>
                    <span className="mono tiny muted"> {workflow.id.slice(0, 8)}</span>
                  </span>
                  <span className="inline-between small">
                    <Badge tone={statusTone(workflow.status)}>{labelOf(STATUS_LABELS, workflow.status)}</Badge>
                    <span className="muted">{faNumber(workflow.progress)}٪</span>
                    {isCancellable(workflow.status) ? (
                      <CancelWorkflowButton
                        workflowId={workflow.id}
                        onCancelled={monitoring.reload}
                        small
                      />
                    ) : null}
                  </span>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      <ToolHealthPanel />

      <AutomationPolicyPanel readOnly={!user?.is_admin} />

      <Card>
        <p className="muted small">
          آخرین به‌روزرسانی: {faDate(data.generated_at)} — صفحه هنگام اجرای فعال هر ۳.۵ ثانیه خودکار
          به‌روزرسانی می‌شود.
        </p>
      </Card>
    </>
  );
}

const TOOL_TITLE_LABELS: Record<string, string> = {
  web_search: "جست‌وجوی وب",
  youtube_search: "جست‌وجوی یوتیوب",
  youtube_lookup: "اطلاعات یوتیوب",
  rss_fetch: "فید RSS",
  web_fetch: "دریافت صفحه",
  content_extract: "استخراج متن",
  llm_generate: "مدل زبانی",
  image_generate: "تولید تصویر",
  telegram_publish: "انتشار تلگرام",
};

function toolLabel(key: string): string {
  return TOOL_TITLE_LABELS[key] ?? key;
}

function primaryInputValue(summary: Record<string, unknown>): string {
  const candidate =
    summary.query ??
    summary.url ??
    summary.feed_url ??
    (typeof summary.task === "string" ? summary.task : null);
  return typeof candidate === "string" && candidate ? candidate : "—";
}

function percent(value: number | null | undefined): string {
  return value == null ? "—" : `${faNumber(Math.round(value * 1000) / 10)}٪`;
}

function MetricsCards({ metrics }: { metrics: CycleMetrics }) {
  const creditsHint =
    metrics.search.max_credits > 0
      ? `${faNumber(metrics.search.credits_used)} از ${faNumber(metrics.search.max_credits)} اعتبار`
      : `${faNumber(metrics.search.credits_used)} اعتبار مصرف‌شده`;
  return (
    <div className="stat-grid stat-grid-5">
      <StatCard
        label="نرخ موفقیت ابزارها"
        value={percent(metrics.tools.error_rate == null ? null : 1 - metrics.tools.error_rate)}
        hint={`${faNumber(metrics.tools.errors)} خطا از ${faNumber(metrics.tools.total)} فراخوانی`}
        tone={metrics.tools.error_rate && metrics.tools.error_rate > 0.15 ? "red" : "green"}
      />
      <StatCard
        label="نرخ کش منابع"
        value={percent(metrics.cache.hit_rate)}
        hint={`${faNumber(metrics.cache.hits)} برداشت از ${faNumber(metrics.cache.total)} منبع`}
        tone="sky"
      />
      <StatCard
        label="پشتیبان‌گردی جست‌وجو"
        value={percent(metrics.search.fallback_rate)}
        hint={creditsHint}
        tone={metrics.search.fallback_rate && metrics.search.fallback_rate > 0.3 ? "amber" : "violet"}
      />
      <StatCard
        label="مصرف مدل زبانی"
        value={faNumber(metrics.llm.total_tokens)}
        hint={`${faNumber(metrics.llm.calls)} فراخوانی (توکن ورودی/خروجی)`}
        tone="amber"
      />
      <StatCard
        label="توکن خروجی"
        value={faNumber(metrics.llm.output_tokens)}
        hint={`ورودی: ${faNumber(metrics.llm.input_tokens)} توکن`}
        tone="neutral"
      />
    </div>
  );
}

function ToolTimeline({ tools }: { tools: ToolLogSummary }) {  const recent = tools?.recent ?? [];
  const summary = tools?.summary ?? [];
  return (
    <SectionCard
      title="خط زمانی ابزارها"
      description={`یک ردیف برای هر فراخوانی بیرونی این چرخه (${faNumber(tools?.total ?? 0)} فراخوانی ثبت‌شده)`}
    >
      {summary.length > 0 ? (
        <div className="health-summary">
          {summary.map((item) => (
            <span
              key={item.tool}
              className={`health-pill ${item.failed > 0 ? "tone-red" : "tone-green"}`}
              title={`حداکثر مدت: ${item.max_duration_ms ? `${item.max_duration_ms}ms` : "—"}`}
            >
              {toolLabel(item.tool)}: {faNumber(item.calls)}
              {item.failed > 0 ? ` (${faNumber(item.failed)} ناموفق)` : ""}
            </span>
          ))}
        </div>
      ) : null}

      {recent.length === 0 ? (
        <EmptyState
          title="فراخوانی ابزاری ثبت نشده"
          description="با اجرای کشف یا پژوهش، هر فراخوانی بیرونی این‌جا ثبت می‌شود."
        />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">زمان</th>
                <th scope="col">ابزار</th>
                <th scope="col">ارائه‌دهنده</th>
                <th scope="col">عامل</th>
                <th scope="col">ورودی</th>
                <th scope="col">مدت</th>
                <th scope="col">وضعیت</th>
              </tr>
            </thead>
            <tbody>
              {recent.map((row) => (
                <tr key={row.id}>
                  <td className="small">{faDate(row.created_at)}</td>
                  <td>{toolLabel(row.tool)}</td>
                  <td className="small mono">{row.provider ?? "—"}</td>
                  <td className="small">{row.agent ?? "—"}</td>
                  <td className="small mono" dir="ltr">
                    {primaryInputValue(row.input_summary)}
                  </td>
                  <td className="small mono">
                    {row.duration_ms != null ? `${faNumber(Math.round(row.duration_ms))}ms` : "—"}
                  </td>
                  <td>
                    {row.status === "failed" ? (
                      <Badge tone="red" >{row.error ? "خطا" : "ناموفق"}</Badge>
                    ) : (
                      <Badge tone="green">موفق</Badge>
                    )}
                    {row.error ? (
                      <p className="tiny muted" dir="ltr">
                        {row.error.slice(0, 120)}
                      </p>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </SectionCard>
  );
}

function stageDetailLabel(key: string): string {  const labels: Record<string, string> = {
    topics: "موضوع",
    target: "هدف",
    approved: "تأییدشده",
    pending: "در انتظار",
    rejected: "ردشده",
    by_status: "به تفکیک وضعیت",
    sources_attached: "منبع متصل",
    items: "خروجی",
    approved_topics: "موضوع تأییدشده",
    checked: "بررسی‌شده",
    total: "مجموع",
  };
  return labels[key] ?? key;
}

function stageDetailValue(value: unknown): string {
  if (Array.isArray(value)) return value.map(String).join("، ");
  if (typeof value === "object" && value !== null) {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => `${key}: ${String(item)}`)
      .join(" · ");
  }
  if (typeof value === "boolean") return value ? "بله" : "خیر";
  return String(value);
}
