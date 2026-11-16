"use client";

import { useParams } from "next/navigation";

import { Badge, Card, EmptyState, ErrorState, InlineAlert, LoadingBlock, PageHeader, ProgressBar, SectionCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { faDate, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { CycleMonitoring } from "@/lib/types";
import { useResource } from "@/lib/use-api";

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

  if (monitoring.loading) return <LoadingBlock label="در حال خواندن پایش چرخه…" />;
  if (monitoring.error) return <ErrorState message={monitoring.error} retry={monitoring.reload} />;
  if (!monitoring.data) return <EmptyState title="اطلاعات پایشی موجود نیست" />;

  const data = monitoring.data;

  return (
    <>
      <PageHeader
        title="پایش چرخه"
        subtitle="وضعیت هر مرحله، پیشرفت جریان‌های اجرا و خطاهای ثبت‌شده در یک نما."
        actions={
          <div className="header-actions">
            <Badge tone={statusTone(data.overall_status)}>{labelOf(STATUS_LABELS, data.overall_status)}</Badge>
            <button type="button" className="button button-ghost" onClick={monitoring.reload}>
              به‌روزرسانی
            </button>
          </div>
        }
      />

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
              {stage.error ? <InlineAlert tone="error" title="خطای مرحله">{stage.error}</InlineAlert> : null}
            </div>
          ))}
        </div>
      </SectionCard>

      <div className="grid-two">
        <SectionCard title="خطاها" description="آخرین خطاهای ثبت‌شده به‌تفکیک مرحله">
          {data.errors.length === 0 ? (
            <EmptyState title="خطایی ثبت نشده" description="همه مراحل بدون خطا اجرا شده‌اند." />
          ) : (
            <div className="mini-table">
              {data.errors.map((item, index) => (
                <div className="mini-row" key={`${item.stage}-${index}`}>
                  <span>
                    <Badge tone="red">{item.stage}</Badge>{" "}
                    <span className="small">{item.message}</span>
                  </span>
                  <span className="muted small">{faDate(item.created_at)}</span>
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="جریان‌های اجرا" description="آخرین وضعیت هر نوع جریان">
          {data.workflows.length === 0 ? (
            <EmptyState title="جریانی ثبت نشده" />
          ) : (
            <div className="mini-table">
              {data.workflows.map((workflow) => (
                <div className="mini-row" key={workflow.id}>
                  <span className="mono small">{workflow.type}</span>
                  <span className="inline-between small">
                    <Badge tone={statusTone(workflow.status)}>{labelOf(STATUS_LABELS, workflow.status)}</Badge>
                    <span className="muted">{faNumber(workflow.progress)}٪</span>
                  </span>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      <Card>
        <p className="muted small">
          آخرین به‌روزرسانی: {faDate(data.generated_at)} — برای دیدن لاگ کامل، خروجی سرویس بک‌اند را بررسی کنید.
        </p>
      </Card>
    </>
  );
}
