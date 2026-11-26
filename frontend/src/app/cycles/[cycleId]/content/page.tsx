"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Badge, Card, EmptyState, ErrorState, InlineAlert, LoadingBlock, PageHeader, ProgressBar, SectionCard, StatCard } from "@/components/ui";
import { CancelWorkflowButton, isCancellable } from "@/components/workflow-cancel";
import { apiDownload, apiGet, apiPost, errorMessage } from "@/lib/api";
import { CHANNEL_LABELS, CHANNEL_ORDER, faNumber, labelOf, STATUS_LABELS, statusTone, truncate } from "@/lib/format";
import type { ContentItem, ContentPackage, ContentProgress, Page, RuntimeLimits, WorkflowStartResponse } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function ContentPackagesPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const router = useRouter();
  const searchParams = useSearchParams();
  const topicFilter = searchParams.get("topic") ?? "";
  const [channelFilter, setChannelFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const progress = useResource<ContentProgress>(`content-progress:${cycleId}`, () =>
    apiGet<ContentProgress>(`/cycles/${cycleId}/content`),
  );
  const packages = useResource<ContentPackage[]>(`packages:${cycleId}`, () =>
    apiGet<ContentPackage[]>(`/cycles/${cycleId}/content/packages`),
  );
  const items = useResource<Page<ContentItem>>(
    `content-items:${cycleId}:${channelFilter}:${statusFilter}:${topicFilter}`,
    () =>
      apiGet<Page<ContentItem>>(`/cycles/${cycleId}/content/items`, {
        channel: channelFilter || undefined,
        status: statusFilter || undefined,
        topic_id: topicFilter || undefined,
        limit: 500,
      }),
  );
  // Phase 6: the runtime ``content_processes`` setting sizes the parallel
  // generation pool; surface it so editors can see why a run is fast or slow.
  const limits = useResource<RuntimeLimits>("writer-config:limits:content-page", () =>
    apiGet<RuntimeLimits>("/writer-config/limits"),
  );
  const contentProcesses = limits.data?.values.content_processes;

  const workflowStatus = progress.data?.workflow?.status;
  useEffect(() => {
    if (workflowStatus !== "running") return;
    const timer = window.setInterval(() => {
      progress.reload();
      packages.reload();
      items.reload();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [workflowStatus, progress.reload, packages.reload, items.reload]);

  async function startGeneration() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await apiPost<WorkflowStartResponse>(`/cycles/${cycleId}/content/start`);
      setNotice(`تولید محتوا آغاز شد (شناسه اجرا: ${result.workflow_id?.slice(0, 8) ?? "—"}).`);
      progress.reload();
      packages.reload();
      items.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function startQuality() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPost<WorkflowStartResponse>(`/cycles/${cycleId}/quality/start`);
      setNotice("کنترل کیفیت آغاز شد.");
      progress.reload();
      items.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function exportContent(format: "json" | "markdown" | "csv", status: string, filename: string) {
    setError(null);
    setNotice(null);
    try {
      // The export endpoint requires the bearer token, so it is fetched as a
      // blob instead of a plain <a href> navigation.
      await apiDownload(`/cycles/${cycleId}/export`, filename, { format, status });
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <>
      <PageHeader
        title="بسته‌های محتوا"
        subtitle={
          progress.data
            ? `${faNumber(progress.data.expected_total)} خروجی در چهار کانال؛ ${faNumber(progress.data.ready_total)} آماده است.`
            : "هر بسته از یک بریف پژوهشی تغذیه می‌شود و وضعیت هر کانال جداگانه نمایش داده می‌شود."
        }
        actions={
          <div className="header-actions">
            {contentProcesses != null ? (
              <Badge tone={contentProcesses > 1 ? "green" : "neutral"}>
                {contentProcesses > 1
                  ? `تولید موازی · ${faNumber(contentProcesses)} پردازش`
                  : "تولید ترتیبی"}
              </Badge>
            ) : null}
            <button type="button" className="button" onClick={startGeneration} disabled={busy}>
              تولید / تکمیل خروجی‌ها
            </button>
            <button type="button" className="button button-ghost" onClick={startQuality} disabled={busy}>
              شروع کنترل کیفیت
            </button>
          </div>
        }
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="شروع شد">{notice}</InlineAlert> : null}
      {topicFilter ? (
        <InlineAlert tone="info" title="فیلتر موضوع فعال است">
          <div className="inline-between">
            <span>فقط خروجی‌های موضوع انتخاب‌شده نمایش داده می‌شوند.</span>
            <button
              type="button"
              className="button button-small button-ghost"
              onClick={() => router.replace(`/cycles/${cycleId}/content`)}
            >
              حذف فیلتر
            </button>
          </div>
        </InlineAlert>
      ) : null}

      {progress.loading ? <LoadingBlock label="در حال خواندن پیشرفت تولید…" /> : null}
      {progress.error ? <ErrorState message={progress.error} retry={progress.reload} /> : null}

      {progress.data ? (
        <>
          <div className="stat-grid stat-grid-5">
            <StatCard
              label="خروجی آماده"
              value={progress.data.ready_total}
              hint={
                progress.data.failed_total > 0
                  ? `از ${faNumber(progress.data.expected_total)} · ${faNumber(progress.data.failed_total)} ناموفق`
                  : `از ${faNumber(progress.data.expected_total)}`
              }
              tone="green"
              progress={{ current: progress.data.ready_total, total: progress.data.expected_total }}
            />
            {CHANNEL_ORDER.map((channel) => {
              const bucket = progress.data?.by_channel[channel];
              return (
                <StatCard
                  key={channel}
                  label={CHANNEL_LABELS[channel] ?? channel}
                  value={bucket?.ready ?? 0}
                  hint={`هدف ${faNumber(bucket?.expected ?? 0)}`}
                  tone="sky"
                  progress={{ current: bucket?.ready ?? 0, total: bucket?.expected ?? 0 }}
                />
              );
            })}
          </div>

          {progress.data.workflow ? (
            <Card>
              <div className="inline-between">
                <span className="field-label">وضعیت جریان تولید محتوا</span>
                <Badge tone={statusTone(progress.data.workflow.status)}>
                  {labelOf(STATUS_LABELS, progress.data.workflow.status)}
                </Badge>
              </div>
              <ProgressBar current={progress.data.workflow.progress} total={100} />
              <div className="inline-between muted small">
                <span>تولیدشده در این اجرا: {faNumber(Number(progress.data.workflow.extra_metadata.generated ?? 0))}</span>
                <span>ناموفق: {faNumber(Number(progress.data.workflow.extra_metadata.failed ?? 0))}</span>
                <span>از قبل آماده: {faNumber(Number(progress.data.workflow.extra_metadata.skipped ?? 0))}</span>
              </div>
              {progress.data.workflow.error_message ? (
                <InlineAlert tone="error" title="خطای اجرا">
                  {progress.data.workflow.error_message}
                </InlineAlert>
              ) : null}
              {isCancellable(progress.data.workflow.status) ? (
                <div className="button-row">
                  <CancelWorkflowButton
                    workflowId={progress.data.workflow.id}
                    onCancelled={() => {
                      setNotice("اجرای تولید محتوا لغو شد؛ خروجی‌های ساخته‌شده حفظ می‌شوند.");
                      progress.reload();
                      packages.reload();
                      items.reload();
                    }}
                  />
                </div>
              ) : null}
            </Card>
          ) : null}

          <Card className="filter-card">
            <div className="filters">
              <label className="field">
                <span className="field-label">کانال</span>
                <select value={channelFilter} onChange={(event) => setChannelFilter(event.target.value)}>
                  <option value="">همه کانال‌ها</option>
                  {CHANNEL_ORDER.map((channel) => (
                    <option key={channel} value={channel}>{CHANNEL_LABELS[channel]}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="field-label">وضعیت</span>
                <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                  <option value="">همه وضعیت‌ها</option>
                  <option value="generated">تولیدشده</option>
                  <option value="review">در بازبینی</option>
                  <option value="approved">تأییدشده</option>
                  <option value="rejected">ردشده</option>
                  <option value="failed">ناموفق</option>
                </select>
              </label>
              <div className="filter-note">
                <span className="muted small">خروجی برای بازبینی انسانی آماده است.</span>
                <div className="export-links">
                  <button type="button" className="text-link link-button" onClick={() => exportContent("json", "all", `cycle-${cycleId}.json`)}>JSON</button>
                  <button type="button" className="text-link link-button" onClick={() => exportContent("markdown", "approved", `cycle-${cycleId}.md`)}>Markdown</button>
                  <button type="button" className="text-link link-button" onClick={() => exportContent("csv", "approved", `cycle-${cycleId}.csv`)}>CSV</button>
                </div>
              </div>
            </div>
          </Card>

          <SectionCard title="بسته‌های موضوعی" description="وضعیت هر کانال؛ پس از کنترل کیفیت، مورد قبول‌شده «در حال بازبینی» می‌شود تا تصمیم نهایی ثبت شود.">
            {packages.loading ? <LoadingBlock /> : null}
            {packages.error ? <ErrorState message={packages.error} retry={packages.reload} /> : null}
            {packages.data && packages.data.length === 0 ? (
              <EmptyState title="بسته‌ای ساخته نشده" description="پس از تأیید، انتخاب و پژوهش، تولید محتوا را شروع کنید." />
            ) : null}
            <div className="package-grid">
              {(packages.data ?? []).map((pkg) => (
                <Card key={pkg.id} className="package-card">
                  <div className="package-head">
                    <div>
                      <Badge tone={pkg.category_slug === "ai" ? "violet" : "green"}>{pkg.category_name}</Badge>
                      <h3>{pkg.topic_title}</h3>
                    </div>
                    <Badge tone={statusTone(pkg.status)}>{labelOf(STATUS_LABELS, pkg.status)}</Badge>
                  </div>
                  <div className="package-channels">
                    {CHANNEL_ORDER.map((channel) => {
                      const status = pkg.item_statuses[channel];
                      if (!status) return null;
                      return (
                        <span key={channel} className="package-channel">
                          <span>{CHANNEL_LABELS[channel]}</span>
                          <Badge tone={statusTone(status)}>{labelOf(STATUS_LABELS, status)}</Badge>
                        </span>
                      );
                    })}
                  </div>
                  <div className="inline-between muted tiny">
                    <span>نسخه بریف: {pkg.research_brief_version ? faNumber(pkg.research_brief_version) : "—"}</span>
                    <Link className="text-link" href={`/cycles/${cycleId}/content?topic=${pkg.topic_id}`}>فیلتر خروجی‌ها</Link>
                  </div>
                </Card>
              ))}
            </div>
          </SectionCard>

          <SectionCard title="خروجی‌ها" description="برای ویرایش و بازبینی، روی عنوان کلیک کنید.">
            {items.loading ? <LoadingBlock /> : null}
            {items.error ? <ErrorState message={items.error} retry={items.reload} /> : null}
            {items.data && items.data.items.length === 0 ? <EmptyState title="خروجی‌ای پیدا نشد" /> : null}
            {items.data && items.data.items.length > 0 ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>عنوان</th>
                      <th>موضوع</th>
                      <th>کانال</th>
                      <th>دسته</th>
                      <th>وضعیت</th>
                      <th>کیفیت</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {items.data.items.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <Link className="table-link" href={`/cycles/${cycleId}/content/${item.id}`}>
                            {item.title ?? item.topic_title}
                          </Link>
                          <p className="muted small clamp-1">{truncate(item.body.replace(/\n/g, " "), 90)}</p>
                        </td>
                        <td className="small">{item.topic_title}</td>
                        <td><Badge tone={channelToneFor(item.channel)}>{CHANNEL_LABELS[item.channel]}</Badge></td>
                        <td className="small">{item.category_name}</td>
                        <td><Badge tone={statusTone(item.status)}>{labelOf(STATUS_LABELS, item.status)}</Badge></td>
                        <td>
                          {item.latest_quality ? (
                            <Badge tone={statusTone(item.latest_quality.status)}>{labelOf(STATUS_LABELS, item.latest_quality.status)}</Badge>
                          ) : (
                            <span className="muted small">—</span>
                          )}
                        </td>
                        <td>
                          <Link className="button button-small button-ghost" href={`/cycles/${cycleId}/content/${item.id}`}>
                            ویرایش
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </SectionCard>
        </>
      ) : null}
    </>
  );
}

function channelToneFor(channel: string): "sky" | "rose" | "amber" | "violet" | "neutral" {
  if (channel === "telegram") return "sky";
  if (channel === "instagram_reels") return "rose";
  if (channel === "blog") return "amber";
  if (channel === "youtube") return "violet";
  return "neutral";
}
