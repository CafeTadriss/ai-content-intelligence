"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { Badge, Card, EmptyState, ErrorState, InlineAlert, LoadingBlock, PageHeader, ProgressBar, SectionCard } from "@/components/ui";
import { CycleInputTools } from "@/components/cycle-input-tools";
import { CancelWorkflowButton, isCancellable } from "@/components/workflow-cancel";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { faDate, faNumber, faPercent, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { DiscoveryProgress, WorkflowStartResponse } from "@/lib/types";
import { usePolling, useResource } from "@/lib/use-api";

export default function DiscoveryPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const progress = useResource<DiscoveryProgress>(`discovery:${cycleId}`, () =>
    apiGet<DiscoveryProgress>(`/cycles/${cycleId}/discovery`),
  );
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  usePolling(isCancellable(progress.data?.workflow?.status), progress.reload, 4000);

  async function start() {
    setError(null);
    setNotice(null);
    try {
      const started = await apiPost<WorkflowStartResponse>(`/cycles/${cycleId}/discovery/start`);
      setNotice(`کشف موضوع آغاز شد (شناسه اجرا: ${started.workflow_id?.slice(0, 8) ?? "—"}).`);
      progress.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <>
      <PageHeader
        title="کشف موضوع"
        subtitle={
          progress.data
            ? `جست‌وجوی هدفمند وب و منابع دستی برای رسیدن به ${faNumber(progress.data.total_target)} کاندید (${faNumber(progress.data.total_discovered)} کشف‌شده).`
            : "جست‌وجوی هدفمند وب و منابع دستی؛ هدف‌ها از تنظیمات نویسنده خوانده می‌شوند."
        }
        actions={
          <div className="header-actions">
            <Badge tone={statusTone(progress.data?.status ?? "pending")}>
              {labelOf(STATUS_LABELS, progress.data?.status ?? "pending")}
            </Badge>
            <button type="button" className="button" onClick={start}>
              شروع / اجرای دوباره
            </button>
          </div>
        }
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="شروع شد">{notice}</InlineAlert> : null}

      <CycleInputTools cycleId={cycleId} />

      {progress.loading ? <LoadingBlock label="در حال خواندن پیشرفت کشف…" /> : null}
      {progress.error ? <ErrorState message={progress.error} retry={progress.reload} /> : null}

      {progress.data ? (
        <>
          <div className="stat-grid stat-grid-3">
            <div className="stat-card tone-sky">
              <p className="stat-label">کل کشف‌شده</p>
              <p className="stat-value">{faNumber(progress.data.total_discovered)}</p>
              <ProgressBar current={progress.data.total_discovered} total={progress.data.total_target} />
              <p className="stat-hint">از {faNumber(progress.data.total_target)} کاندید هدف</p>
            </div>
            {progress.data.categories.map((category) => (
              <div className={`stat-card ${category.slug === "ai" ? "tone-violet" : "tone-green"}`} key={category.slug}>
                <p className="stat-label">{category.name}</p>
                <p className="stat-value">{faNumber(category.discovered)}</p>
                <ProgressBar current={category.discovered} total={category.target} tone={category.shortage > 0 ? "amber" : "green"} />
                <p className="stat-hint">
                  {category.shortage > 0
                    ? `${faNumber(category.shortage)} موضوع کمتر از هدف`
                    : "به هدف رسیده است"}
                </p>
              </div>
            ))}
          </div>

          <div className="grid-two">
            <SectionCard title="وضعیت جریان اجرا" description="آخرین اجرای ثبت‌شده برای این چرخه">
              {progress.data.workflow ? (
                <div className="stack">
                  <div className="inline-between">
                    <span>وضعیت</span>
                    <Badge tone={statusTone(progress.data.workflow.status)}>
                      {labelOf(STATUS_LABELS, progress.data.workflow.status)}
                    </Badge>
                  </div>
                  <ProgressBar current={progress.data.workflow.progress} total={100} />
                  <div className="inline-between muted small">
                    <span>شروع: {faDate(progress.data.workflow.started_at)}</span>
                    <span>پایان: {faDate(progress.data.workflow.completed_at)}</span>
                  </div>
                  {progress.data.workflow.error_message ? (
                    <InlineAlert tone="error" title="خطای اجرا">{progress.data.workflow.error_message}</InlineAlert>
                  ) : null}
                  {isCancellable(progress.data.workflow.status) ? (
                    <div className="button-row">
                      <CancelWorkflowButton
                        workflowId={progress.data.workflow.id}
                        onCancelled={() => {
                          setNotice("اجرای کشف لغو شد؛ نتایج ثبت‌شده حفظ می‌شوند.");
                          progress.reload();
                        }}
                      />
                    </div>
                  ) : null}
                </div>
              ) : (
                <EmptyState
                  title="هنوز اجرایی ثبت نشده"
                  description="با دکمه «شروع / اجرای دوباره» کشف موضوع را آغاز کنید."
                />
              )}
            </SectionCard>

            <SectionCard title="گام بعدی" description="پس از رسیدن به هدف کشف">
              <p className="muted">
                موضوعات کشف‌شده را بررسی کنید، منبع هر موضوع را ببینید و سپس موضوعات را در صفحه تأیید نهایی کنید.
              </p>
              <div className="button-row">
                <Link className="button" href={`/cycles/${cycleId}/topics`}>
                  مشاهده موضوعات
                </Link>
                <Link className="button button-ghost" href={`/cycles/${cycleId}/approvals`}>
                  رفتن به تأیید
                </Link>
              </div>
              <div className="mini-table">
                {progress.data.categories.map((category) => (
                  <div className="mini-row" key={category.slug}>
                    <span>{category.name}</span>
                    <span className="mono">{faPercent(category.discovered, category.target)}</span>
                  </div>
                ))}
              </div>
            </SectionCard>
          </div>

          {progress.data.error_message ? (
            <Card>
              <InlineAlert tone="warning" title="هشدار چرخه">{progress.data.error_message}</InlineAlert>
            </Card>
          ) : null}
        </>
      ) : null}
    </>
  );
}
