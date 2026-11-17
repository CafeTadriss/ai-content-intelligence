"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { Badge, Card, EmptyState, ErrorState, InlineAlert, LoadingBlock, PageHeader, ProgressBar, SectionCard, StatCard } from "@/components/ui";
import { CancelWorkflowButton, isCancellable } from "@/components/workflow-cancel";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { CHANNEL_LABELS, faNumber, faPercent, labelOf, STATUS_LABELS, statusTone, truncate } from "@/lib/format";
import type { ContentItem, CycleMonitoring, Page, QualitySummary, WorkflowStartResponse } from "@/lib/types";
import { usePolling, useResource } from "@/lib/use-api";

export default function QualityPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const summary = useResource<QualitySummary>(`quality:${cycleId}`, () =>
    apiGet<QualitySummary>(`/cycles/${cycleId}/quality`),
  );
  const items = useResource<Page<ContentItem>>(`quality-items:${cycleId}`, () =>
    apiGet<Page<ContentItem>>(`/cycles/${cycleId}/content/items`, { limit: 500 }),
  );
  const monitoring = useResource<CycleMonitoring>(`quality-monitoring:${cycleId}`, () =>
    apiGet<CycleMonitoring>(`/cycles/${cycleId}/monitoring`),
  );
  const qualityWorkflow =
    monitoring.data?.workflows.find((workflow) => workflow.type === "quality_check") ?? null;
  usePolling(isCancellable(qualityWorkflow?.status), monitoring.reload, 4000);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function startCheck() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPost<WorkflowStartResponse>(`/cycles/${cycleId}/quality/start`);
      setNotice("کنترل کیفیت برای همه موارد قابل بررسی آغاز شد.");
      summary.reload();
      items.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const allItems = items.data?.items ?? [];
  const failed = allItems.filter((item) => item.status === "failed" || item.latest_quality?.status === "failed");
  const passed = allItems.filter((item) => item.latest_quality?.status === "passed");
  const unchecked = allItems.filter((item) => !item.latest_quality);

  return (
    <>
      <PageHeader
        title="کنترل کیفیت"
        subtitle="ارزیابی قطعی زبان، قالب، طول، منابع، پژوهش، تکرار، ادعا و ایمنی آکادمیک."
        actions={
          <div className="header-actions">
            <button type="button" className="button" onClick={startCheck} disabled={busy}>
              اجرای کنترل کیفیت موارد آماده
            </button>
            <Link className="button button-ghost" href={`/cycles/${cycleId}/content`}>
              بسته‌های محتوا
            </Link>
          </div>
        }
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="شروع شد">{notice}</InlineAlert> : null}

      {qualityWorkflow ? (
        <Card>
          <div className="inline-between">
            <span className="field-label">وضعیت جریان کنترل کیفیت</span>
            <div className="header-actions">
              <Badge tone={statusTone(qualityWorkflow.status)}>{labelOf(STATUS_LABELS, qualityWorkflow.status)}</Badge>
              <span className="mono small">{faNumber(qualityWorkflow.progress)}٪</span>
            </div>
          </div>
          <ProgressBar current={qualityWorkflow.progress} total={100} />
          {qualityWorkflow.error_message ? (
            <InlineAlert tone="error" title="خطای اجرا">{qualityWorkflow.error_message}</InlineAlert>
          ) : null}
          {isCancellable(qualityWorkflow.status) ? (
            <div className="button-row">
              <CancelWorkflowButton
                workflowId={qualityWorkflow.id}
                onCancelled={() => {
                  setNotice("اجرای کنترل کیفیت لغو شد؛ نتایج ثبت‌شده حفظ می‌شوند.");
                  monitoring.reload();
                  summary.reload();
                  items.reload();
                }}
              />
            </div>
          ) : null}
        </Card>
      ) : null}

      {summary.loading ? <LoadingBlock label="در حال خواندن خلاصه کیفیت…" /> : null}
      {summary.error ? <ErrorState message={summary.error} retry={summary.reload} /> : null}

      {summary.data ? (
        <>
          <div className="stat-grid stat-grid-4">
            <StatCard
              label="قبول"
              value={summary.data.passed}
              tone="green"
              hint={faPercent(summary.data.passed, summary.data.items)}
              progress={{ current: summary.data.passed, total: summary.data.items }}
            />
            <StatCard label="نیازمند اصلاح" value={summary.data.failed} tone="red" hint={faPercent(summary.data.failed, summary.data.items)} />
            <StatCard label="بررسی‌نشده" value={summary.data.not_checked} tone="neutral" />
            <StatCard label="کل موارد" value={summary.data.items} tone="sky" hint={`${faNumber(summary.data.checks)} بررسی ثبت‌شده`} />
          </div>

          <div className="grid-two">
            <SectionCard title="شکست بر اساس معیار" description="بعدهایی که بیشترین خطا را داشته‌اند">
              {Object.keys(summary.data.dimension_failures).length === 0 ? (
                <p className="muted small">هیچ خطایی ثبت نشده است.</p>
              ) : (
                <div className="dimension-list">
                  {Object.entries(summary.data.dimension_failures)
                    .sort(([, a], [, b]) => b - a)
                    .map(([dimension, count]) => (
                      <div className="dimension-row" key={dimension}>
                        <span>{dimensionLabel(dimension)}</span>
                        <ProgressBar current={count} total={Math.max(summary.data?.items ?? 1, 1)} compact tone="red" />
                        <span className="mono small">{faNumber(count)}</span>
                      </div>
                    ))}
                </div>
              )}
            </SectionCard>

            <SectionCard title="راهنمای بازبینی" description="ترتیب پیشنهادی">
              <ol className="steps">
                <li><span>۱</span> ابتدا موارد «ناموفق» را از فهرست پایین باز کنید.</li>
                <li><span>۲</span> دلیل دقیق و پیشنهاد اصلاح را بخوانید.</li>
                <li><span>۳</span> متن را ویرایش کنید یا کنترل کیفیت را دوباره اجرا کنید.</li>
                <li><span>۴</span> پس از قبولی، در صفحه ویرایش تصمیم انسانی را ثبت کنید.</li>
              </ol>
              <div className="inline-stats">
                <span>قبول: {faNumber(passed.length)}</span>
                <span>ناموفق: {faNumber(failed.length)}</span>
                <span>بررسی‌نشده: {faNumber(unchecked.length)}</span>
              </div>
            </SectionCard>
          </div>

          <SectionCard title="موارد نیازمند توجه" description="ناموفق‌ها و موارد بررسی‌نشده">
            {items.loading ? <LoadingBlock /> : null}
            {items.error ? <ErrorState message={items.error} retry={items.reload} /> : null}
            {!items.loading && failed.length === 0 && unchecked.length === 0 ? (
              <EmptyState title="همه موارد قبول شده‌اند" description="می‌توانید در صفحه هر محتوا تصمیم نهایی را ثبت کنید." />
            ) : null}
            <div className="quality-items">
              {[...failed, ...unchecked].map((item) => (
                <Card key={item.id} className="quality-item">
                  <div className="quality-item-head">
                    <div>
                      <Badge tone={channelToneFor(item.channel)}>{CHANNEL_LABELS[item.channel]}</Badge>
                      <h3>{item.title ?? item.topic_title}</h3>
                      <p className="muted small">{item.topic_title}</p>
                    </div>
                    <div className="header-actions">
                      <Badge tone={statusTone(item.latest_quality?.status ?? item.status)}>
                        {labelOf(STATUS_LABELS, item.latest_quality?.status ?? item.status)}
                      </Badge>
                      <Link className="button button-small button-ghost" href={`/cycles/${cycleId}/content/${item.id}`}>
                        بررسی و ویرایش
                      </Link>
                    </div>
                  </div>
                  {item.latest_quality?.explanation ? (
                    <p className="quality-explanation">{truncate(item.latest_quality.explanation, 400)}</p>
                  ) : (
                    <p className="muted small">هنوز کنترل کیفیتی برای این مورد اجرا نشده است.</p>
                  )}
                  {item.latest_quality && item.latest_quality.checks.length > 0 ? (
                    <div className="check-chips">
                      {item.latest_quality.checks.map((check) => (
                        <span key={check.id} className={check.status === "passed" ? "check-chip is-ok" : "check-chip is-bad"}>
                          {check.label}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </Card>
              ))}
            </div>
          </SectionCard>
        </>
      ) : null}
    </>
  );
}

function dimensionLabel(key: string): string {
  const labels: Record<string, string> = {
    language: "زبان فارسی",
    tone: "لحن و مخاطب",
    length: "طول محتوا",
    template: "قالب کانال",
    urls: "ردیابی نشانی‌ها",
    research: "وفاداری به پژوهش",
    duplicate: "محتوای تکراری",
    claims: "ادعاهای اغراق‌آمیز",
    academic_safety: "ایمنی آکادمیک",
    category: "دسته‌بندی",
    channel: "کانال",
  };
  return labels[key] ?? key;
}

function channelToneFor(channel: string): "sky" | "rose" | "amber" | "violet" | "neutral" {
  if (channel === "telegram") return "sky";
  if (channel === "instagram_reels") return "rose";
  if (channel === "blog") return "amber";
  if (channel === "youtube") return "violet";
  return "neutral";
}
