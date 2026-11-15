"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import {
  Badge,
  EmptyState,
  ErrorState,
  InlineAlert,
  KeyValue,
  LoadingBlock,
  PageHeader,
  SectionCard,
} from "@/components/ui";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import {
  faDate,
  faNumber,
  INPUT_METHOD_LABELS,
  inputMethodTone,
  labelOf,
  PROCESSING_STATUS_LABELS,
  processingStatusTone,
  SOURCE_TYPE_LABELS,
  sourceTypeTone,
  truncate,
} from "@/lib/format";
import type { Category, InputContract, InputSourceIngestResponse } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const DISCOVERY_METHOD_LABELS: Record<string, string> = {
  latest: "تازه‌ترین",
  popular: "محبوب",
  web_search: "جست‌وجوی وب",
  rss: "فید RSS",
};

export default function InputSourceDetailPage() {
  const params = useParams();
  const sourceId = typeof params.sourceId === "string" ? params.sourceId : "";

  const source = useResource<InputContract>(`input:${sourceId}`, async () => {
    if (!sourceId) throw new Error("شناسه منبع نامعتبر است.");
    return apiGet<InputContract>(`/inputs/${sourceId}`);
  });
  const categories = useResource<Category[]>("categories:inputs", () => apiGet<Category[]>("/categories"));

  const [retryBusy, setRetryBusy] = useState(false);
  const [retryNotice, setRetryNotice] = useState<string | null>(null);
  const [retryError, setRetryError] = useState<string | null>(null);

  if (source.loading) return <LoadingBlock label="در حال خواندن منبع…" />;
  if (source.error) return <ErrorState message={source.error} retry={source.reload} />;
  if (!source.data) {
    return <EmptyState title="منبعی یافت نشد" description="این منبع حذف شده است یا شناسه آن معتبر نیست." />;
  }

  const data = source.data;
  const categoryName = categories.data?.find((item) => item.id === data.category_id)?.name ?? "—";

  const noteText = readString(data.user_metadata.note);
  const tags = readStringArray(data.user_metadata.tags);

  const discoveryMethod = readString(data.discovery.discovery_method);
  const discoveryRunId = readString(data.discovery.discovery_run_id);
  const matchedKeywords = readStringArray(data.discovery.matched_keywords);
  const hasDiscovery = Boolean(discoveryMethod || discoveryRunId || matchedKeywords.length > 0);

  const rawText = readString(data.raw_content.text);
  const contentAvailable = readBool(data.raw_content.content_available) === true;
  const extractionMethod = readString(data.raw_content.extraction_method);

  const errorObject = data.error;
  const hasError = Boolean(errorObject && Object.keys(errorObject).length > 0);

  const canRetry =
    data.input_method === "manual" && (data.source_type === "web" || data.source_type === "youtube");

  async function retry() {
    setRetryBusy(true);
    setRetryNotice(null);
    setRetryError(null);
    try {
      await apiPost<InputSourceIngestResponse>(`/inputs/${sourceId}/retry`);
      setRetryNotice("پردازش دوباره انجام شد؛ وضعیت منبع به‌روزرسانی شد.");
      source.reload();
    } catch (caught) {
      setRetryError(errorMessage(caught));
    } finally {
      setRetryBusy(false);
    }
  }

  const heading = data.title?.trim()
    ? data.title
    : data.canonical_url ?? data.original_url ?? "منبع بدون عنوان";
  const subtitle = data.description
    ? truncate(data.description, 180)
    : data.canonical_url ?? data.original_url ?? "نشانی یا توضیحی برای این منبع ثبت نشده است.";

  return (
    <>
      <PageHeader
        eyebrow="منبع ورودی"
        title={heading}
        subtitle={subtitle}
        actions={
          <div className="header-actions">
            <Badge tone={sourceTypeTone(data.source_type)}>{labelOf(SOURCE_TYPE_LABELS, data.source_type)}</Badge>
            <Badge tone={inputMethodTone(data.input_method)}>{labelOf(INPUT_METHOD_LABELS, data.input_method)}</Badge>
            <Badge tone={processingStatusTone(data.processing_status)}>
              {labelOf(PROCESSING_STATUS_LABELS, data.processing_status)}
            </Badge>
            {canRetry ? (
              <button type="button" className="button" onClick={retry} disabled={retryBusy}>
                {retryBusy ? "در حال تلاش…" : "تلاش دوباره"}
              </button>
            ) : null}
            <Link className="button button-ghost" href="/inputs">
              بازگشت به فهرست
            </Link>
          </div>
        }
      />

      {retryNotice ? (
        <InlineAlert tone="success" title="انجام شد">
          {retryNotice}
        </InlineAlert>
      ) : null}
      {retryError ? (
        <InlineAlert tone="error" title="تلاش دوباره انجام نشد">
          {retryError}
        </InlineAlert>
      ) : null}

      <div className="grid-two">
        <SectionCard title="مشخصات" description="فیلدهای استاندارد قرارداد ورودی">
          <div className="key-grid">
            <KeyValue label="دسته" value={categoryName} />
            <KeyValue label="نوع" value={labelOf(SOURCE_TYPE_LABELS, data.source_type)} />
            <KeyValue label="روش" value={labelOf(INPUT_METHOD_LABELS, data.input_method)} />
            <KeyValue label="اولویت" value={faNumber(data.priority)} />
            <KeyValue label="وضعیت پردازش" value={labelOf(PROCESSING_STATUS_LABELS, data.processing_status)} />
            <KeyValue label="زبان" value={data.language ?? "—"} />
            <KeyValue label="نویسنده" value={data.author ?? "—"} />
            <KeyValue label="ناشر" value={data.publisher ?? "—"} />
            <KeyValue label="تاریخ انتشار" value={faDate(data.published_at)} />
            <KeyValue label="زمان ثبت ورودی" value={faDate(data.timestamps.submitted_at)} />
            <KeyValue label="زمان کشف" value={faDate(data.timestamps.discovered_at)} />
            <KeyValue label="آخرین تغییر" value={faDate(data.updated_at)} />
          </div>
          {data.thumbnail_url ? (
            <img
              src={data.thumbnail_url}
              alt=""
              loading="lazy"
              style={{ maxWidth: 320, borderRadius: 12 }}
            />
          ) : null}
        </SectionCard>

        <div className="stack">
          <SectionCard title="پیوندها" description="نشانی اصلی و نشانی متعارف منبع">
            <div className="key-grid key-grid-one">
              <KeyValue
                label="نشانی اصلی"
                value={
                  data.original_url ? (
                    <a
                      href={data.original_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="text-link"
                      dir="ltr"
                    >
                      {data.original_url}
                    </a>
                  ) : (
                    "—"
                  )
                }
              />
              <KeyValue
                label="نشانی متعارف"
                value={
                  data.canonical_url ? (
                    <a
                      href={data.canonical_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="text-link"
                      dir="ltr"
                    >
                      {data.canonical_url}
                    </a>
                  ) : (
                    "—"
                  )
                }
              />
            </div>
          </SectionCard>

          <SectionCard title="یادداشت و برچسب‌ها" description="اطلاعات تکمیلی ثبت‌شده توسط کاربر">
            {noteText ? <p className="small" style={{ whiteSpace: "pre-wrap" }}>{noteText}</p> : null}
            {tags.length > 0 ? (
              <div className="header-actions" dir="ltr">
                {tags.map((tag) => (
                  <Badge key={tag} tone="neutral">
                    {tag}
                  </Badge>
                ))}
              </div>
            ) : null}
            {!noteText && tags.length === 0 ? (
              <p className="muted small">یادداشت یا برچسبی برای این منبع ثبت نشده است.</p>
            ) : null}
          </SectionCard>
        </div>
      </div>

      {hasDiscovery ? (
        <SectionCard title="زمینه کشف" description="چگونگی پیدا شدن این منبع توسط اجرای کشف خودکار">
          <div className="key-grid">
            <KeyValue
              label="روش کشف"
              value={discoveryMethod ? labelOf(DISCOVERY_METHOD_LABELS, discoveryMethod) : "—"}
            />
            <KeyValue
              label="اجرای کشف"
              value={discoveryRunId ? <span className="mono small">{discoveryRunId}</span> : "—"}
            />
          </div>
          {matchedKeywords.length > 0 ? (
            <div className="stack">
              <span className="field-label">کلیدواژه‌های منطبق</span>
              <div className="header-actions" dir="ltr">
                {matchedKeywords.map((keyword) => (
                  <Badge key={keyword} tone="violet">
                    {keyword}
                  </Badge>
                ))}
              </div>
            </div>
          ) : null}
          <p className="muted small">ردیف‌های خودکار با اجرای کشف به‌روزرسانی می‌شوند.</p>
        </SectionCard>
      ) : null}

      <SectionCard title="محتوای استخراج‌شده" description="متن خام ذخیره‌شده برای استفاده در پژوهش">
        {contentAvailable && rawText ? (
          <>
            {extractionMethod ? (
              <p className="muted small">
                روش استخراج: <span className="mono">{extractionMethod}</span>
              </p>
            ) : null}
            <div
              className="mono small"
              dir="auto"
              style={{ maxHeight: 420, overflow: "auto", whiteSpace: "pre-wrap" }}
            >
              {rawText}
            </div>
          </>
        ) : (
          <EmptyState title="متنی استخراج نشده است" description="برای این منبع متن قابل استخراجی ثبت نشده است." />
        )}
      </SectionCard>

      {hasError ? (
        <SectionCard title="خطا" description="جزئیات آخرین خطای پردازش">
          <InlineAlert tone="error" title="پردازش منبع با خطا مواجه شد">
            <div className="key-grid key-grid-one">
              <KeyValue
                label="کد"
                value={<span className="mono">{readString(errorObject?.code) ?? "—"}</span>}
              />
              <KeyValue label="مرحله" value={readString(errorObject?.stage) ?? "—"} />
              <KeyValue label="پیام" value={readString(errorObject?.message) ?? "—"} />
              <KeyValue
                label="قابل تلاش دوباره"
                value={
                  readBool(errorObject?.retryable) === null
                    ? "—"
                    : readBool(errorObject?.retryable)
                      ? "بله"
                      : "خیر"
                }
              />
            </div>
          </InlineAlert>
        </SectionCard>
      ) : null}
    </>
  );
}

function readString(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

function readBool(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

function readStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string" && item.trim() !== "");
}
