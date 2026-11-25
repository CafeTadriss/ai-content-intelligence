"use client";

import Link from "next/link";
import { useState } from "react";

import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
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
} from "@/lib/format";
import type { Category, Cycle, InputContract, InputSourceIngestResponse, Page } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const PAGE_SIZE = 20;
const SOURCE_TYPE_KEYS = ["web", "youtube", "text", "pdf", "rss"] as const;

export default function SourcesPage() {
  const categories = useResource<Category[]>("categories:sources", () => apiGet<Category[]>("/categories"));
  const cycles = useResource<Page<Cycle>>("cycles:sources", () => apiGet<Page<Cycle>>("/cycles", { limit: 50 }));

  const [typeFilter, setTypeFilter] = useState("");
  const [methodFilter, setMethodFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [cycleFilter, setCycleFilter] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);

  const [addCategoryId, setAddCategoryId] = useState("");
  const [addUrl, setAddUrl] = useState("");
  const [addTitle, setAddTitle] = useState("");
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const sources = useResource<Page<InputContract>>(
    `sources:${typeFilter}:${methodFilter}:${statusFilter}:${categoryFilter}:${cycleFilter}:${search}:${offset}`,
    () =>
      apiGet<Page<InputContract>>("/sources", {
        source_type: typeFilter || undefined,
        input_method: methodFilter || undefined,
        processing_status: statusFilter || undefined,
        category_id: categoryFilter || undefined,
        cycle_id: cycleFilter || undefined,
        search: search || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
  );

  const page = sources.data;
  const total = page?.total ?? 0;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);
  const categoryById = new Map((categories.data ?? []).map((category) => [category.id, category.name]));

  function resetFilters() {
    setTypeFilter("");
    setMethodFilter("");
    setStatusFilter("");
    setCategoryFilter("");
    setCycleFilter("");
    setSearchDraft("");
    setSearch("");
    setOffset(0);
  }

  async function addSource() {
    const url = addUrl.trim();
    if (!addCategoryId) {
      setError("دسته‌بندی منبع را انتخاب کنید.");
      return;
    }
    if (!url) {
      setError("نشانی منبع را وارد کنید.");
      return;
    }
    setAdding(true);
    setError(null);
    setNotice(null);
    try {
      const isYouTube = /youtube\.com|youtu\.be/i.test(url);
      const result = await apiPost<InputSourceIngestResponse>(isYouTube ? "/inputs/youtube" : "/inputs/web", {
        category_id: addCategoryId,
        url,
        title: addTitle.trim() || null,
      });
      setNotice(
        result.deduplicated
          ? "این منبع قبلاً در رجیستری ثبت شده بود؛ همان رکورد نمایش داده می‌شود."
          : "منبع جدید در رجیستری ثبت شد.",
      );
      setAddUrl("");
      setAddTitle("");
      sources.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setAdding(false);
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="چرخه محتوا"
        title="منابع"
        subtitle="یک رجیستری واحد برای منابع دستی و خودکار؛ هر نشانی فقط یک رکورد دارد و به چرخه‌ها و پژوهش‌ها متصل می‌شود."
        actions={
          <>
            <Link href="/inputs" className="button button-ghost">
              فرم کامل ورودی
            </Link>
            <Link href="/discovery" className="button button-ghost">
              کشف خودکار
            </Link>
          </>
        }
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <SectionCard title="افزودن سریع منبع" description="نشانی صفحه وب یا ویدئوی یوتیوب را ثبت کنید؛ متن و PDF از فرم کامل ورودی.">
        <div className="filters">
          <label className="field">
            <span className="field-label">دسته‌بندی</span>
            <select value={addCategoryId} onChange={(event) => setAddCategoryId(event.target.value)}>
              <option value="">انتخاب دسته…</option>
              {(categories.data ?? []).filter((category) => category.is_active).map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
            </select>
          </label>
          <Field label="نشانی منبع" hint="صفحه وب، ویدئوی یوتیوب یا مقاله">
            <input
              value={addUrl}
              onChange={(event) => setAddUrl(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") addSource();
              }}
              placeholder="https://example.com/article"
              dir="ltr"
            />
          </Field>
          <Field label="عنوان (اختیاری)">
            <input value={addTitle} onChange={(event) => setAddTitle(event.target.value)} placeholder="عنوان خوانا برای شناسایی" />
          </Field>
          <button type="button" className="button" onClick={addSource} disabled={adding}>
            {adding ? "در حال ثبت…" : "افزودن به رجیستری"}
          </button>
        </div>
      </SectionCard>

      <Card className="filter-card">
        <div className="filters">
          <label className="field">
            <span className="field-label">نوع</span>
            <select
              value={typeFilter}
              onChange={(event) => {
                setTypeFilter(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">همه</option>
              {SOURCE_TYPE_KEYS.map((key) => (
                <option key={key} value={key}>
                  {SOURCE_TYPE_LABELS[key] ?? key}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">روش</span>
            <select
              value={methodFilter}
              onChange={(event) => {
                setMethodFilter(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">همه</option>
              <option value="manual">دستی</option>
              <option value="automated">خودکار</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">وضعیت</span>
            <select
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">همه</option>
              {Object.entries(PROCESSING_STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">دسته</span>
            <select
              value={categoryFilter}
              onChange={(event) => {
                setCategoryFilter(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">همه</option>
              {(categories.data ?? []).map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">چرخه</span>
            <select
              value={cycleFilter}
              onChange={(event) => {
                setCycleFilter(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">همه</option>
              {(cycles.data?.items ?? []).map((cycle) => (
                <option key={cycle.id} value={cycle.id}>
                  چرخه {faDate(cycle.created_at)}
                </option>
              ))}
            </select>
          </label>
          <label className="field field-grow">
            <span className="field-label">جست‌وجو</span>
            <div className="input-with-button">
              <input
                value={searchDraft}
                onChange={(event) => setSearchDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    setSearch(searchDraft.trim());
                    setOffset(0);
                  }
                }}
                placeholder="عنوان یا نشانی…"
              />
              <button
                type="button"
                className="button button-small"
                onClick={() => {
                  setSearch(searchDraft.trim());
                  setOffset(0);
                }}
              >
                جست‌وجو
              </button>
            </div>
          </label>
          <button type="button" className="button button-ghost button-small" onClick={resetFilters}>
            پاک‌کردن فیلترها
          </button>
        </div>
      </Card>

      <SectionCard title="رجیستری منابع" description="همه منابع دستی و خودکار با منشأ و اتصال به چرخه">
        {sources.loading ? <LoadingBlock /> : null}
        {sources.error ? <ErrorState message={sources.error} retry={sources.reload} /> : null}
        {page && page.items.length === 0 ? (
          <EmptyState title="منبعی یافت نشد" description="از فرم بالا منبع اضافه کنید یا فیلترها را پاک کنید." />
        ) : null}
        {page && page.items.length > 0 ? (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>عنوان</th>
                    <th>نوع</th>
                    <th>روش</th>
                    <th>دسته</th>
                    <th>اولویت</th>
                    <th>وضعیت</th>
                    <th>چرخه</th>
                    <th>زمان</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {page.items.map((row) => {
                    const host = hostnameOf(row.canonical_url ?? row.original_url);
                    const provider =
                      typeof row.raw_metadata.provider === "string" ? row.raw_metadata.provider : null;
                    const cycleId = typeof row.discovery.cycle_id === "string" ? row.discovery.cycle_id : null;
                    return (
                      <tr key={row.source_id}>
                        <td>
                          <Link className="table-link" href={`/inputs/${row.source_id}`}>
                            {row.title ?? row.canonical_url ?? row.original_url ?? "—"}
                          </Link>
                          {host || provider ? (
                            <p className="mono small muted">{[provider, host].filter(Boolean).join(" · ")}</p>
                          ) : null}
                        </td>
                        <td>
                          <Badge tone={sourceTypeTone(row.source_type)}>
                            {labelOf(SOURCE_TYPE_LABELS, row.source_type)}
                          </Badge>
                        </td>
                        <td>
                          <Badge tone={inputMethodTone(row.input_method)}>
                            {labelOf(INPUT_METHOD_LABELS, row.input_method)}
                          </Badge>
                        </td>
                        <td className="small">{categoryById.get(row.category_id) ?? "—"}</td>
                        <td>
                          <span className="mono">{faNumber(row.priority)}</span>
                        </td>
                        <td>
                          <Badge tone={processingStatusTone(row.processing_status)}>
                            {labelOf(PROCESSING_STATUS_LABELS, row.processing_status)}
                          </Badge>
                        </td>
                        <td className="small mono">{cycleId ? `#${cycleId.slice(0, 8)}` : "—"}</td>
                        <td className="small">
                          {faDate(row.timestamps.submitted_at ?? row.timestamps.discovered_at ?? row.created_at)}
                        </td>
                        <td>
                          <Link className="button button-small button-ghost" href={`/inputs/${row.source_id}`}>
                            جزئیات
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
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
                  onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                  disabled={offset === 0}
                >
                  قبلی
                </button>
                <button
                  type="button"
                  className="button button-small button-ghost"
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                  disabled={pageEnd >= total}
                >
                  بعدی
                </button>
              </div>
            </div>
          </>
        ) : null}
      </SectionCard>
    </>
  );
}

function hostnameOf(value: string | null): string | null {
  if (!value) return null;
  try {
    return new URL(value).hostname || null;
  } catch {
    return null;
  }
}
