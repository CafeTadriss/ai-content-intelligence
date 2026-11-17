"use client";

import { useParams } from "next/navigation";

import { ActiveAgentHero, PipelineTracePanel } from "@/components/pipeline-trace";
import { ToolHealthPanel } from "@/components/tool-health-panel";
import { Badge, Card, EmptyState, ErrorState, InlineAlert, LoadingBlock, PageHeader, ProgressBar, SectionCard } from "@/components/ui";
import { CancelWorkflowButton, isCancellable } from "@/components/workflow-cancel";
import { apiGet } from "@/lib/api";
import { faDate, faNumber, labelOf, STATUS_LABELS, statusTone, workflowTypeLabel } from "@/lib/format";
import type { CycleMonitoring } from "@/lib/types";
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

      <Card>
        <p className="muted small">
          آخرین به‌روزرسانی: {faDate(data.generated_at)} — صفحه هنگام اجرای فعال هر ۳.۵ ثانیه خودکار
          به‌روزرسانی می‌شود.
        </p>
      </Card>
    </>
  );
}

function stageDetailLabel(key: string): string {
  const labels: Record<string, string> = {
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
