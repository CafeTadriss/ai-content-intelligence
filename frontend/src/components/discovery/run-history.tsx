"use client";

import Link from "next/link";
import { useState } from "react";

import { Badge, EmptyState, ErrorState, LoadingBlock, SectionCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { readDiscoveryStats, readRunErrors } from "@/lib/discovery";
import type { RunErrorView } from "@/lib/discovery";
import {
  DISCOVERY_SOURCE_LABELS,
  faDate,
  faNumber,
  labelOf,
  PROCESSING_STATUS_LABELS,
  processingStatusTone,
  SOURCE_TYPE_LABELS,
  sourceTypeTone,
  STATUS_LABELS,
  statusTone,
  TRIGGER_LABELS,
  truncate,
} from "@/lib/format";
import type { DiscoveryRun, InputContract, Page } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const PAGE_SIZE = 10;

export function RunHistory({
  runs,
  loading,
  error,
  reload,
  offset,
  onOffsetChange,
}: {
  runs: Page<DiscoveryRun> | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
  offset: number;
  onOffsetChange: (offset: number) => void;
}) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const total = runs?.total ?? 0;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);
  const expanded = runs?.items.find((item) => item.id === expandedId) ?? null;

  function toggle(runId: string) {
    setExpandedId((current) => (current === runId ? null : runId));
  }

  return (
    <SectionCard
      title="تاریخچه اجراها"
      description="آخرین اجراهای کشف خودکار و نتیجه هر منبع"
      action={
        <button
          type="button"
          className="button button-small button-ghost"
          onClick={reload}
          disabled={loading}
        >
          {loading ? "در حال به‌روزرسانی…" : "به‌روزرسانی"}
        </button>
      }
    >
      {loading ? <LoadingBlock label="در حال خواندن اجراها…" /> : null}
      {error ? <ErrorState message={error} retry={reload} /> : null}

      {!loading && !error && runs && runs.items.length === 0 ? (
        <EmptyState
          title="هنوز اجرایی ثبت نشده است."
          description="از پنل «اجرای کشف» بالای صفحه اولین اجرا را شروع کنید."
        />
      ) : null}

      {runs && runs.items.length > 0 ? (
        <>
          <div className="table-wrap">
            <table className="data-table" aria-label="تاریخچه اجراهای کشف">
              <thead>
                <tr>
                  <th>شناسه</th>
                  <th>وضعیت</th>
                  <th>محرک</th>
                  <th>منابع</th>
                  <th>ایجاد</th>
                  <th>مدت/پایان</th>
                  <th>جزئیات</th>
                </tr>
              </thead>
              <tbody>
                {runs.items.map((run) => (
                  <tr key={run.id}>
                    <td>
                      <span className="mono" title={run.id}>
                        {run.label}
                      </span>
                    </td>
                    <td>
                      <Badge tone={statusTone(run.status)}>{labelOf(STATUS_LABELS, run.status)}</Badge>
                    </td>
                    <td className="small">{labelOf(TRIGGER_LABELS, run.trigger)}</td>
                    <td className="small" title={sourceLabels(run.sources_requested)}>
                      {truncate(sourceLabels(run.sources_requested), 46)}
                    </td>
                    <td className="small">{faDate(run.created_at)}</td>
                    <td className="small">
                      {runDuration(run)}
                      {run.completed_at ? (
                        <p className="muted small">{faDate(run.completed_at)}</p>
                      ) : null}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="button button-small button-ghost"
                        aria-expanded={expandedId === run.id}
                        onClick={() => toggle(run.id)}
                      >
                        {expandedId === run.id ? "بستن" : "جزئیات"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="inline-between muted small">
            <span>
              {faNumber(offset + 1)}–{faNumber(pageEnd)} از {faNumber(total)}
            </span>
            <div className="button-row">
              <button
                type="button"
                className="button button-small button-ghost"
                onClick={() => onOffsetChange(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0}
              >
                قبلی
              </button>
              <button
                type="button"
                className="button button-small button-ghost"
                onClick={() => onOffsetChange(offset + PAGE_SIZE)}
                disabled={pageEnd >= total}
              >
                بعدی
              </button>
            </div>
          </div>

          {expanded ? <RunDetails run={expanded} /> : null}
        </>
      ) : null}
    </SectionCard>
  );
}

function RunDetails({ run }: { run: DiscoveryRun }) {
  const stats = readDiscoveryStats(run.stats);
  const errors = readRunErrors(run.errors);
  const sourceKeys = Object.keys(stats.perSource);

  return (
    <div className="detail-panel">
      <div className="inline-between">
        <strong>جزئیات اجرای <span className="mono">{run.label}</span></strong>
        <Badge tone={statusTone(run.status)}>{labelOf(STATUS_LABELS, run.status)}</Badge>
      </div>

      <div>
        <h4>شمارش منابع</h4>
        {sourceKeys.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table" aria-label={`شمارش منابع اجرای ${run.label}`}>
              <thead>
                <tr>
                  <th>منبع</th>
                  <th>یافت‌شده</th>
                  <th>ساخته‌شده</th>
                  <th>تکراری</th>
                  <th>ناموفق</th>
                </tr>
              </thead>
              <tbody>
                {sourceKeys.map((key) => {
                  const counters = stats.perSource[key];
                  if (!counters) return null;
                  return (
                    <tr key={key}>
                      <td>{labelOf(DISCOVERY_SOURCE_LABELS, key)}</td>
                      <td>{faNumber(counters.found)}</td>
                      <td>{faNumber(counters.created)}</td>
                      <td>{faNumber(counters.duplicates)}</td>
                      <td>
                        <span className={counters.failed > 0 ? "tone-red" : undefined}>
                          {faNumber(counters.failed)}
                        </span>
                      </td>
                    </tr>
                  );
                })}
                <tr>
                  <td>
                    <strong>جمع</strong>
                  </td>
                  <td>{faNumber(stats.totals.found)}</td>
                  <td>{faNumber(stats.totals.created)}</td>
                  <td>{faNumber(stats.totals.duplicates)}</td>
                  <td>{faNumber(stats.totals.failed)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted small">آماری برای منابع این اجرا ثبت نشده است.</p>
        )}
        <div className="inline-stats">
          <span>واحد سهمیه: {faNumber(stats.quotaUnits)}</span>
          <span>غنی‌سازی موفق: {faNumber(stats.enrichmentUsed)}</span>
          <span>غنی‌سازی ناموفق: {faNumber(stats.enrichmentFailed)}</span>
        </div>
      </div>

      <div>
        <h4>خطاها</h4>
        {errors.length > 0 ? (
          <ul className="error-list">
            {errors.map((error, index) => (
              <ErrorRow error={error} key={`${error.code ?? "error"}-${index}`} />
            ))}
          </ul>
        ) : (
          <p className="muted small">خطایی ثبت نشده است.</p>
        )}
      </div>

      <RunSources runId={run.id} />
    </div>
  );
}

function ErrorRow({ error }: { error: RunErrorView }) {
  return (
    <li>
      <div className="inline-between">
        <Badge tone="red">
          {error.code ? (
            <span className="mono" dir="ltr">
              {error.code}
            </span>
          ) : (
            "خطا"
          )}
        </Badge>
        <span className="muted small">
          تلاش دوباره: {error.retryable === null ? "—" : error.retryable ? "بله" : "خیر"}
        </span>
      </div>
      <p className="small">{error.message ?? "—"}</p>
      <div className="error-meta">
        {error.source ? <span>منبع: {labelOf(DISCOVERY_SOURCE_LABELS, error.source)}</span> : null}
        {error.keyword ? <span>کلیدواژه: {error.keyword}</span> : null}
        {error.feedId ? (
          <span>
            فید: <span className="mono">{error.feedId}</span>
          </span>
        ) : null}
        {error.at ? <span>زمان: {faDate(error.at)}</span> : null}
      </div>
    </li>
  );
}

function RunSources({ runId }: { runId: string }) {
  const sources = useResource<Page<InputContract>>(`run-sources:${runId}`, () =>
    apiGet<Page<InputContract>>(`/discovery/runs/${runId}/sources`, { limit: 20, offset: 0 }),
  );

  return (
    <div>
      <div className="inline-between">
        <h4>منابع کشف‌شده</h4>
        {sources.data ? <span className="muted small">{faNumber(sources.data.total)} منبع</span> : null}
      </div>
      {sources.loading ? <LoadingBlock label="در حال خواندن منابع…" /> : null}
      {sources.error ? <ErrorState message={sources.error} retry={sources.reload} /> : null}
      {sources.data && sources.data.items.length === 0 ? (
        <p className="muted small">منبعی برای این اجرا ثبت نشده است.</p>
      ) : null}
      {sources.data && sources.data.items.length > 0 ? (
        <ul className="source-links">
          {sources.data.items.map((source) => (
            <li key={source.source_id}>
              <Link href={`/inputs/${source.source_id}`}>
                {source.title ?? source.canonical_url ?? source.original_url ?? "منبع بدون عنوان"}
              </Link>
              <div className="header-actions">
                <Badge tone={sourceTypeTone(source.source_type)}>
                  {labelOf(SOURCE_TYPE_LABELS, source.source_type)}
                </Badge>
                <Badge tone={processingStatusTone(source.processing_status)}>
                  {labelOf(PROCESSING_STATUS_LABELS, source.processing_status)}
                </Badge>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {sources.data && sources.data.total > sources.data.items.length ? (
        <p className="muted small">
          نمایش {faNumber(sources.data.items.length)} مورد نخست از {faNumber(sources.data.total)}.
        </p>
      ) : null}
    </div>
  );
}

function sourceLabels(keys: string[]): string {
  if (keys.length === 0) return "—";
  return keys.map((key) => DISCOVERY_SOURCE_LABELS[key] ?? key).join("، ");
}

function runDuration(run: DiscoveryRun): string {
  if (!run.started_at) return "—";
  if (!run.completed_at) return run.status === "running" ? "در حال اجرا" : "—";
  const start = new Date(run.started_at).getTime();
  const end = new Date(run.completed_at).getTime();
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return "—";
  const seconds = Math.round((end - start) / 1000);
  if (seconds < 60) return `${faNumber(seconds)} ثانیه`;
  return `${faNumber(Math.round(seconds / 60))} دقیقه`;
}
