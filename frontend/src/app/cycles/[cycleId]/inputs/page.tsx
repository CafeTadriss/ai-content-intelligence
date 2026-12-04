"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  ExternalLink,
  FileText,
  Layers,
  RefreshCw,
  Upload,
} from "lucide-react";

import { SubmissionComposer } from "@/components/submission-composer";
import {
  Badge,
  EmptyState,
  ErrorState,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiGet } from "@/lib/api";
import {
  faDate,
  faNumber,
  labelOf,
  PROCESSING_STATUS_LABELS,
  processingStatusTone,
  SOURCE_TYPE_LABELS,
  sourceTypeTone,
  STATUS_LABELS,
  statusTone,
} from "@/lib/format";
import type { CycleOverview, CycleSourceList, InputContract } from "@/lib/types";
import { usePolling, useResource } from "@/lib/use-api";

export default function CycleInputsPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;

  const overview = useResource<CycleOverview>(`cycle:overview:${cycleId}`, () =>
    apiGet<CycleOverview>(`/cycles/${cycleId}/overview`),
  );
  const sources = useResource<CycleSourceList>(`cycle:sources:${cycleId}`, () =>
    apiGet<CycleSourceList>(`/cycles/${cycleId}/sources`, { limit: 200 }),
  );

  const items = sources.data?.items ?? [];
  const pending = items.some((item) => item.processing_status === "pending" || item.processing_status === "processing");
  usePolling(pending, () => {
    sources.reload();
    overview.reload();
  }, 4000);

  const stats = useMemo(
    () => ({
      total: items.length,
      manual: items.filter((item) => item.input_method === "manual").length,
      processed: items.filter((item) => ["success", "partial_success", "duplicate"].includes(item.processing_status)).length,
      failed: items.filter((item) => ["failed", "unavailable", "no_extractable_text"].includes(item.processing_status)).length,
    }),
    [items],
  );

  const cycle = overview.data;

  return (
    <>
      <PageHeader
        eyebrow="ورودی‌های چرخه"
        title="ورود منابع به چرخه"
        subtitle="منابع موردنظر را اضافه کنید. سیستم آن‌ها را دریافت، بررسی و پردازش می‌کند؛ وضعیت هر منبع مستقل است."
        actions={
          <div className="header-actions">
            <button type="button" className="button button-ghost button-small" onClick={sources.reload}>
              <RefreshCw size={14} aria-hidden="true" />
              به‌روزرسانی
            </button>
            <Link className="button button-small" href={`/cycles/${cycleId}`}>
              نمای کلی چرخه
              <ArrowLeft size={14} aria-hidden="true" />
            </Link>
          </div>
        }
      />

      <div className="input-context-bar">
        <span className="input-context-title">
          <Layers size={16} aria-hidden="true" />
          {cycle?.name?.trim() || `چرخه ${cycleId.slice(0, 8)}`}
        </span>
        <Badge tone={statusTone(cycle?.status ?? "pending")}>
          {labelOf(STATUS_LABELS, cycle?.status ?? "pending")}
        </Badge>
        <span className="muted small">
          {cycle ? `${faNumber(cycle.stats.sources_total)} منبع فعلی · ${cycle.stats.current_stage}` : "در حال خواندن وضعیت…"}
        </span>
      </div>

      <div className="stat-grid stat-grid-4">
        <StatCard label="منابع این چرخه" value={stats.total} hint="شامل دستی و خودکار" tone="sky" />
        <StatCard label="ورود دستی" value={stats.manual} hint="اولویت ۱ در پردازش" tone="violet" />
        <StatCard label="پردازش‌شده" value={stats.processed} hint="آماده مصرف در کشف" tone="green" />
        <StatCard label="ناموفق" value={stats.failed} hint="قابل تلاش دوباره" tone={stats.failed > 0 ? "red" : "neutral"} />
      </div>

      <InlineAlert tone="info" title="اولویت منابع">
        منابع دستی (این صفحه) با اولویت ۱ و منابع کشف خودکار با اولویت ۲ پردازش می‌شوند. منابع تکراری
        ساخته نمی‌شوند و شکست یک مورد، بقیه صف را متوقف نمی‌کند.
      </InlineAlert>

      <SubmissionComposer cycleId={cycleId} />

      <SectionCard
        title="منابع ثبت‌شده در این چرخه"
        description="هر ردیف یک منبع مستقل با وضعیت پردازش خودش است."
        action={
          <Link className="button button-ghost button-small" href={`/cycles/${cycleId}/discovery`}>
            کشف خودکار
            <ArrowLeft size={14} aria-hidden="true" />
          </Link>
        }
      >
        {sources.loading && !sources.data ? <LoadingBlock label="در حال خواندن منابع چرخه…" /> : null}
        {sources.error ? <ErrorState message={sources.error} retry={sources.reload} /> : null}
        {sources.data && items.length === 0 ? (
          <EmptyState
            title="منبعی به این چرخه متصل نشده است"
            description="از فرم بالا یک مجموعه چندمنبعی بسازید یا از صفحه کشف خودکار استفاده کنید."
          />
        ) : null}
        {items.length > 0 ? (
          <div className="source-table">
            <div className="source-table-head">
              <span>منبع</span>
              <span>نوع</span>
              <span>اولویت</span>
              <span>وضعیت</span>
              <span>تاریخ</span>
            </div>
            {items.map((source) => (
              <SourceRow key={source.source_id} source={source} />
            ))}
          </div>
        ) : null}
      </SectionCard>
    </>
  );
}

function SourceRow({ source }: { source: InputContract }) {
  const title = source.title?.trim() || source.original_url || source.canonical_url || "منبع بدون عنوان";
  const url = source.original_url || source.canonical_url;
  const isPdf = source.source_type === "pdf";
  const isText = source.source_type === "text";
  const failed = ["failed", "unavailable", "no_extractable_text"].includes(source.processing_status);

  return (
    <div className="source-row">
      <div className="source-main">
        <span className="source-icon" aria-hidden="true">
          {failed ? <AlertTriangle size={15} /> : isPdf ? <FileText size={15} /> : isText ? <FileText size={15} /> : <Upload size={15} />}
        </span>
        <div className="source-copy">
          <strong title={title}>{title}</strong>
          {url ? (
            <a href={url} target="_blank" rel="noreferrer" dir="ltr" className="source-url">
              {url}
              <ExternalLink size={11} aria-hidden="true" />
            </a>
          ) : (
            <small className="muted">
              {typeof source.user_metadata.note === "string" && source.user_metadata.note
                ? source.user_metadata.note
                : "متن آزاد"}
            </small>
          )}
          {source.error ? <small className="tone-red">پردازش این منبع ناموفق بود.</small> : null}
        </div>
      </div>
      <span>
        <Badge tone={sourceTypeTone(source.source_type)}>
          {labelOf(SOURCE_TYPE_LABELS, source.source_type)}
        </Badge>
      </span>
      <span>
        <Badge tone={source.priority === 1 ? "violet" : "neutral"}>
          {source.priority === 1 ? "دستی · ۱" : "خودکار · ۲"}
        </Badge>
      </span>
      <span>
        <Badge tone={processingStatusTone(source.processing_status)}>
          {labelOf(PROCESSING_STATUS_LABELS, source.processing_status)}
        </Badge>
      </span>
      <span className="source-date muted small">
        {source.processing_status === "pending" ? <Clock size={12} aria-hidden="true" /> : null}
        {source.processing_status === "success" ? <CheckCircle2 size={12} aria-hidden="true" /> : null}
        {faDate(source.created_at)}
      </span>
    </div>
  );
}
