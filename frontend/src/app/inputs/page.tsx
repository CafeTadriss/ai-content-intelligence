"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import type { KeyboardEvent } from "react";

import { SubmissionComposer } from "@/components/submission-composer";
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
import { apiGet, apiPost, apiPostForm, errorMessage } from "@/lib/api";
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
import type { Category, InputContract, InputSourceIngestResponse, Page } from "@/lib/types";
import { useResource } from "@/lib/use-api";

type TabKey = "web" | "youtube" | "text" | "pdf";

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: "web", label: "صفحه وب" },
  { key: "youtube", label: "یوتیوب" },
  { key: "text", label: "متن آزاد" },
  { key: "pdf", label: "PDF" },
];

const SOURCE_TYPE_KEYS = ["web", "youtube", "text", "pdf", "rss"] as const;
const PAGE_SIZE = 20;

export default function InputsPage() {
  const categories = useResource<Category[]>("categories:inputs", () => apiGet<Category[]>("/categories"));

  const [typeFilter, setTypeFilter] = useState("");
  const [methodFilter, setMethodFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);

  const sources = useResource<Page<InputContract>>(
    `inputs:${typeFilter}:${methodFilter}:${statusFilter}:${categoryFilter}:${search}:${offset}`,
    () =>
      apiGet<Page<InputContract>>("/inputs", {
        source_type: typeFilter || undefined,
        input_method: methodFilter || undefined,
        processing_status: statusFilter || undefined,
        category_id: categoryFilter || undefined,
        q: search || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
  );

  const [tab, setTab] = useState<TabKey>("web");
  const [categoryId, setCategoryId] = useState("");
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [tagsInput, setTagsInput] = useState("");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<InputSourceIngestResponse | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const defaultCategory = categories.data?.find((item) => item.is_active)?.id ?? categories.data?.[0]?.id ?? "";
  const effectiveCategory = categoryId || defaultCategory;
  const categoryName = (id: string): string => categories.data?.find((item) => item.id === id)?.name ?? "—";

  const requiredMissing = tab === "web" || tab === "youtube" ? !url.trim() : tab === "text" ? !text.trim() : !file;
  const canSubmit = Boolean(effectiveCategory) && !requiredMissing && !busy;

  function parseTags(value: string): string[] {
    const seen = new Set<string>();
    const tags: string[] = [];
    for (const part of value.split(",")) {
      const tag = part.trim();
      if (!tag || seen.has(tag)) continue;
      seen.add(tag);
      tags.push(tag);
    }
    return tags;
  }

  function selectTab(nextIndex: number) {
    const next = TABS[nextIndex];
    if (!next) return;
    setTab(next.key);
    tabRefs.current[nextIndex]?.focus();
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    // RTL layout: the left arrow moves to the next tab, the right arrow to the previous one.
    const step = event.key === "ArrowLeft" ? 1 : -1;
    selectTab((index + step + TABS.length) % TABS.length);
  }

  function resetResult() {
    setResult(null);
    setFormError(null);
  }

  async function submit() {
    if (!canSubmit) return;
    const tags = parseTags(tagsInput);
    setBusy(true);
    setFormError(null);
    setResult(null);

    try {
      let response: InputSourceIngestResponse;

      if (tab === "web" || tab === "youtube") {
        response = await apiPost<InputSourceIngestResponse>(`/inputs/${tab}`, {
          category_id: effectiveCategory,
          url: url.trim(),
          title: title.trim() || null,
          note: note.trim() || null,
          tags,
        });
        setUrl("");
      } else if (tab === "text") {
        response = await apiPost<InputSourceIngestResponse>("/inputs/text", {
          category_id: effectiveCategory,
          text,
          title: title.trim() || null,
          note: note.trim() || null,
          tags,
        });
        setText("");
      } else {
        const formData = new FormData();
        if (file) formData.append("file", file);
        formData.append("category_id", effectiveCategory);
        if (title.trim()) formData.append("title", title.trim());
        if (note.trim()) formData.append("note", note.trim());
        for (const tag of tags) formData.append("tags", tag);
        response = await apiPostForm<InputSourceIngestResponse>("/inputs/pdf", formData);
        setFile(null);
        if (fileInputRef.current) fileInputRef.current.value = "";
      }

      setTitle("");
      setNote("");
      setTagsInput("");
      setResult(response);
      // The newest row is first on page 1; return there so the result is visible.
      setOffset(0);
      sources.reload();
    } catch (caught) {
      setFormError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function resetFilters() {
    setTypeFilter("");
    setMethodFilter("");
    setStatusFilter("");
    setCategoryFilter("");
    setSearchDraft("");
    setSearch("");
    setOffset(0);
  }

  const total = sources.data?.total ?? 0;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);
  const page = sources.data;

  return (
    <>
      <PageHeader
        title="ورودی دستی چندمنبعی"
        subtitle="چند منبع را در یک مجموعه ثبت کنید، وضعیت هر مورد را جدا ببینید و موارد ناموفق را دوباره تلاش کنید."
      />

      <SubmissionComposer />

      <div className="grid-two">
        <SectionCard title="ثبت سریع تک‌منبعی" description="برای افزودن یک منبع بدون ساخت مجموعه.">
          <div className="cycle-tabs" role="tablist" aria-label="نوع ورودی">
            {TABS.map((item, index) => {
              const active = tab === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  role="tab"
                  id={`input-tab-${item.key}`}
                  aria-selected={active}
                  aria-controls={`input-panel-${item.key}`}
                  tabIndex={active ? 0 : -1}
                  className={active ? "cycle-tab is-active" : "cycle-tab"}
                  ref={(node) => {
                    tabRefs.current[index] = node;
                  }}
                  onClick={() => setTab(item.key)}
                  onKeyDown={(event) => onTabKeyDown(event, index)}
                >
                  {item.label}
                </button>
              );
            })}
          </div>

          {categories.loading ? <LoadingBlock label="در حال خواندن دسته‌بندی‌ها…" /> : null}
          {categories.error ? (
            <InlineAlert tone="warning" title="دسته‌بندی‌ها بارگذاری نشد">
              {categories.error}
            </InlineAlert>
          ) : null}

          <div
            role="tabpanel"
            id={`input-panel-${tab}`}
            aria-labelledby={`input-tab-${tab}`}
            className="stack"
          >
            <Field label="دسته">
              <select value={effectiveCategory} onChange={(event) => setCategoryId(event.target.value)}>
                <option value="">انتخاب دسته…</option>
                {(categories.data ?? []).map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                    {category.is_active ? "" : " (غیرفعال)"}
                  </option>
                ))}
              </select>
            </Field>

            {tab === "web" || tab === "youtube" ? (
              <Field
                label={tab === "web" ? "نشانی صفحه" : "نشانی ویدیو"}
                hint={tab === "web" ? "نشانی کامل صفحه را با http یا https وارد کنید." : "نشانی ویدیوی یوتیوب را وارد کنید."}
              >
                <input
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  placeholder={tab === "web" ? "https://example.com/article" : "https://www.youtube.com/watch?v=…"}
                  dir="ltr"
                  maxLength={2048}
                />
              </Field>
            ) : null}

            {tab === "text" ? (
              <Field label="متن" hint="متن کامل را وارد کنید؛ پردازش و اعتبارسنجی در سرور انجام می‌شود.">
                <textarea
                  value={text}
                  onChange={(event) => setText(event.target.value)}
                  placeholder="متن منبع را اینجا بچسبانید…"
                  rows={8}
                  dir="auto"
                />
              </Field>
            ) : null}

            {tab === "pdf" ? (
              <Field
                label="فایل PDF"
                hint={file ? `${file.name} — ${faNumber((file.size / 1024).toFixed(1))} کیلوبایت` : "فایلی انتخاب نشده است."}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
              </Field>
            ) : null}

            <Field label="عنوان" hint="اختیاری؛ حداکثر ۵۰۰ نویسه.">
              <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={500} />
            </Field>

            <Field label="یادداشت" hint="اختیاری؛ حداکثر ۲۰۰۰ نویسه.">
              <textarea value={note} onChange={(event) => setNote(event.target.value)} rows={3} maxLength={2000} />
            </Field>

            <Field label="برچسب‌ها" hint="با کاما جدا کنید؛ حداکثر ۲۰ برچسب">
              <input
                value={tagsInput}
                onChange={(event) => setTagsInput(event.target.value)}
                placeholder="teaching, ai, research"
                dir="ltr"
              />
            </Field>

            <div className="button-row">
              <button type="button" className="button" onClick={submit} disabled={!canSubmit}>
                {busy ? "در حال ارسال…" : "ثبت منبع"}
              </button>
              {result || formError ? (
                <button type="button" className="button button-ghost" onClick={resetResult}>
                  ورودی جدید
                </button>
              ) : null}
            </div>
          </div>

          <div aria-live="polite">
            {formError ? (
              <InlineAlert tone="error" title="ثبت منبع انجام نشد">
                {formError}
              </InlineAlert>
            ) : null}
            {result ? (
              <div className="stack">
                <InlineAlert tone="success" title="نتیجه ثبت">
                  {ingestMessage(result)}
                </InlineAlert>
                <Card as="div" className="source-card">
                  <div className="source-head">
                    <strong>{result.source.title ?? result.source.canonical_url ?? result.source.original_url ?? "منبع بدون عنوان"}</strong>
                    <Badge tone={sourceTypeTone(result.source.source_type)}>
                      {labelOf(SOURCE_TYPE_LABELS, result.source.source_type)}
                    </Badge>
                  </div>
                  <div className="header-actions">
                    <Badge tone={inputMethodTone(result.source.input_method)}>
                      {labelOf(INPUT_METHOD_LABELS, result.source.input_method)}
                    </Badge>
                    <Badge tone={processingStatusTone(result.source.processing_status)}>
                      {labelOf(PROCESSING_STATUS_LABELS, result.source.processing_status)}
                    </Badge>
                    <span className="muted small">اولویت {faNumber(result.source.priority)}</span>
                    <span className="muted small">{faDate(result.source.created_at)}</span>
                  </div>
                  <Link className="text-link" href={`/inputs/${result.source.source_id}`}>
                    مشاهده جزئیات
                  </Link>
                </Card>
              </div>
            ) : null}
          </div>
        </SectionCard>

        <SectionCard title="راهنمای ورودی" description="چه چیزی ثبت می‌شود؟">
          <div className="prose-block">
            <h3>صفحه وب و یوتیوب</h3>
            <p>نشانی منبع ذخیره و محتوای آن در سرور واکشی می‌شود؛ اگر همان نشانی قبلاً ثبت شده باشد، رکورد موجود بازگردانده می‌شود.</p>
            <h3>متن آزاد</h3>
            <p>متن خام بدون تغییر ذخیره می‌شود و در ادامه در دسترس پژوهش قرار می‌گیرد.</p>
            <h3>فایل PDF</h3>
            <p>فایل در سرور ذخیره و متن آن استخراج می‌شود؛ محدودیت حجم و اعتبارسنجی قالب در سرور اعمال می‌شود.</p>
          </div>
          <div className="key-grid key-grid-one">
            <div className="key-value">
              <span>دسته‌بندی فعال</span>
              <strong>{effectiveCategory ? categoryName(effectiveCategory) : "انتخاب نشده"}</strong>
            </div>
            <div className="key-value">
              <span>برچسب‌های آماده ارسال</span>
              <strong>{faNumber(parseTags(tagsInput).length)}</strong>
            </div>
          </div>
        </SectionCard>
      </div>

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
                placeholder="عنوان، نشانی یا متن…"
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

      <SectionCard title="منابع اخیر" description="همه ورودی‌های دستی و خودکار در یک قرارداد استاندارد">
        {sources.loading ? <LoadingBlock /> : null}
        {sources.error ? <ErrorState message={sources.error} retry={sources.reload} /> : null}
        {page && page.items.length === 0 ? (
          <EmptyState
            title="منبعی یافت نشد"
            description="از فرم بالا اولین منبع را اضافه کنید یا فیلترها را پاک کنید."
          />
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
                    <th>زمان ثبت</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {page.items.map((row) => {
                    const host = hostnameOf(row.canonical_url ?? row.original_url);
                    return (
                      <tr key={row.source_id}>
                        <td>
                          <Link className="table-link" href={`/inputs/${row.source_id}`}>
                            {row.title ?? row.canonical_url ?? row.original_url ?? "—"}
                          </Link>
                          {host ? <p className="mono small muted">{host}</p> : null}
                        </td>
                        <td>
                          <Badge tone={sourceTypeTone(row.source_type)}>{labelOf(SOURCE_TYPE_LABELS, row.source_type)}</Badge>
                        </td>
                        <td>
                          <Badge tone={inputMethodTone(row.input_method)}>{labelOf(INPUT_METHOD_LABELS, row.input_method)}</Badge>
                        </td>
                        <td className="small">{categoryName(row.category_id)}</td>
                        <td>
                          <span className="mono">{faNumber(row.priority)}</span>
                        </td>
                        <td>
                          <Badge tone={processingStatusTone(row.processing_status)}>
                            {labelOf(PROCESSING_STATUS_LABELS, row.processing_status)}
                          </Badge>
                        </td>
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

function ingestMessage(result: Pick<InputSourceIngestResponse, "deduplicated" | "upgraded">): string {
  if (result.deduplicated && result.upgraded) {
    return "این منبع قبلاً به‌صورت خودکار کشف شده بود و به ورودی دستی ارتقا یافت.";
  }
  if (result.deduplicated) {
    return "این منبع قبلاً ثبت شده بود؛ رکورد موجود بازگردانده شد.";
  }
  return "منبع جدید با موفقیت ثبت شد.";
}

function hostnameOf(value: string | null): string | null {
  if (!value) return null;
  try {
    return new URL(value).hostname || null;
  } catch {
    return null;
  }
}
