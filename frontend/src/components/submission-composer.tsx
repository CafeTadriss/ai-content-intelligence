"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  Layers,
  Link2,
  Loader2,
  RefreshCw,
  Upload,
  Youtube,
} from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  EmptyState,
  Field,
  InlineAlert,
  LoadingBlock,
  SectionCard,
} from "@/components/ui";
import { apiGet, apiPost, apiPostForm, errorMessage } from "@/lib/api";
import {
  faDate,
  faNumber,
  labelOf,
  PROCESSING_STATUS_LABELS,
  processingStatusTone,
  SOURCE_TYPE_LABELS,
  sourceTypeTone,
  SUBMISSION_STATUS_LABELS,
  submissionStatusTone,
} from "@/lib/format";
import type {
  Category,
  InputContract,
  InputSourceIngestResponse,
  InputSubmissionRead,
  InputSubmissionSummary,
  Page,
} from "@/lib/types";
import { usePolling, useResource } from "@/lib/use-api";

type ComposeTab = "web" | "youtube" | "text" | "pdf";

interface ItemResult {
  id: string;
  ok: boolean;
  text: string;
}

const TABS: Array<{ key: ComposeTab; label: string; icon: typeof Link2 }> = [
  { key: "web", label: "صفحه وب", icon: Link2 },
  { key: "youtube", label: "یوتیوب", icon: Youtube },
  { key: "text", label: "متن آزاد", icon: FileText },
  { key: "pdf", label: "PDF", icon: Upload },
];

const HISTORY_LIMIT = 10;

export function SubmissionComposer({ cycleId }: { cycleId?: string }) {
  const { user } = useAuth();
  const categories = useResource<Category[]>("composer:categories", () =>
    apiGet<Category[]>("/categories"),
  );

  const [activeId, setActiveId] = useState<string | null>(null);
  const active = useResource<InputSubmissionRead | null>(
    `composer:active:${activeId ?? "none"}`,
    () =>
      activeId
        ? apiGet<InputSubmissionRead>(`/inputs/submissions/${activeId}`)
        : Promise.resolve(null),
  );
  const history = useResource<Page<InputSubmissionSummary>>(`composer:history:${cycleId ?? "all"}`, () =>
    apiGet<Page<InputSubmissionSummary>>("/inputs/submissions", {
      limit: HISTORY_LIMIT,
      cycle_id: cycleId,
    }),
  );

  usePolling(active.data?.status === "processing", active.reload, 4000);

  return (
    <div className="stack">
      {activeId ? (
        <ActiveSubmission
          submission={active.data}
          loading={active.loading}
          error={active.error}
          onReload={active.reload}
          onClose={() => setActiveId(null)}
          onChanged={() => {
            active.reload();
            history.reload();
          }}
        />
      ) : (
        <NewSubmission
          categories={categories}
          actor={user?.username}
          cycleId={cycleId}
          onCreated={(id) => {
            setActiveId(id);
            history.reload();
          }}
        />
      )}

      <SectionCard
        title="مجموعه‌های اخیر"
        description="هر مجموعه یک گروه از منابع چندگانه با وضعیت مستقل هر مورد است."
        action={
          <button type="button" className="button button-ghost button-small" onClick={history.reload}>
            <RefreshCw size={14} aria-hidden="true" />
            به‌روزرسانی
          </button>
        }
      >
        {history.loading ? <LoadingBlock label="در حال خواندن مجموعه‌ها…" /> : null}
        {history.error ? (
          <InlineAlert tone="warning" title="تاریخچه در دسترس نیست">
            {history.error}
          </InlineAlert>
        ) : null}
        {history.data && history.data.items.length === 0 ? (
          <EmptyState
            title="هنوز مجموعه‌ای ثبت نشده"
            description="با ساخت مجموعه جدید، می‌توانید چند منبع را هم‌زمان اضافه کنید."
          />
        ) : null}
        {history.data && history.data.items.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>مجموعه</th>
                  <th>دسته</th>
                  <th>وضعیت</th>
                  <th>موفق</th>
                  <th>ناموفق</th>
                  <th>در انتظار</th>
                  <th>زمان</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {history.data.items.map((row) => (
                  <tr key={row.id}>
                    <td>
                      <strong>{row.label || "مجموعه بدون عنوان"}</strong>
                      {row.note ? <p className="small muted clamp-1">{row.note}</p> : null}
                    </td>
                    <td className="small">{row.category_name || "—"}</td>
                    <td>
                      <Badge tone={submissionStatusTone(row.status)}>
                        {labelOf(SUBMISSION_STATUS_LABELS, row.status)}
                      </Badge>
                    </td>
                    <td className="mono">{faNumber(row.counts.succeeded)}</td>
                    <td className="mono">{faNumber(row.counts.failed)}</td>
                    <td className="mono">{faNumber(row.counts.pending)}</td>
                    <td className="small">{faDate(row.created_at)}</td>
                    <td>
                      <button
                        type="button"
                        className="button button-small button-ghost"
                        onClick={() => setActiveId(row.id)}
                      >
                        بازکردن
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </SectionCard>
    </div>
  );
}

function NewSubmission({
  categories,
  actor,
  cycleId,
  onCreated,
}: {
  categories: ReturnType<typeof useResource<Category[]>>;
  actor?: string;
  cycleId?: string;
  onCreated: (id: string) => void;
}) {
  const [categoryId, setCategoryId] = useState("");
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const activeCategories = (categories.data ?? []).filter((item) => item.is_active);
  const effectiveCategory = categoryId || activeCategories[0]?.id || "";
  const canCreate = Boolean(effectiveCategory) && !busy;

  async function create() {
    if (!canCreate) return;
    setBusy(true);
    setError(null);
    try {
      const created = await apiPost<InputSubmissionRead>("/inputs/submissions", {
        category_id: effectiveCategory,
        cycle_id: cycleId ?? null,
        label: label.trim() || null,
        note: note.trim() || null,
        actor: actor ?? null,
      });
      setLabel("");
      setNote("");
      onCreated(created.id);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard
      title="مجموعه ورودی چندمنبعی جدید"
      description="یک دسته انتخاب کنید و سپس هر تعداد صفحه وب، یوتیوب، متن یا PDF را به مجموعه اضافه کنید."
    >
      {categories.loading ? <LoadingBlock label="در حال خواندن دسته‌بندی‌ها…" /> : null}
      {categories.error ? (
        <InlineAlert tone="warning" title="دسته‌بندی‌ها بارگذاری نشد">
          {categories.error}
        </InlineAlert>
      ) : null}

      <div className="form-grid">
        <Field label="دسته" hint="همه موارد مجموعه باید در همین دسته باشند.">
          <select value={effectiveCategory} onChange={(event) => setCategoryId(event.target.value)}>
            {activeCategories.length === 0 ? <option value="">دسته فعالی وجود ندارد</option> : null}
            {activeCategories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="عنوان مجموعه" hint="اختیاری؛ برای پیدا کردن آسان‌تر در تاریخچه.">
          <input
            value={label}
            onChange={(event) => setLabel(event.target.value)}
            maxLength={255}
            placeholder="مثلاً منابع هفته اول آذر"
          />
        </Field>
      </div>

      <Field label="یادداشت مجموعه" hint="اختیاری؛ حداکثر ۴۰۰۰ نویسه.">
        <textarea value={note} onChange={(event) => setNote(event.target.value)} rows={2} maxLength={4000} />
      </Field>

      {error ? (
        <InlineAlert tone="error" title="ساخت مجموعه انجام نشد">
          {error}
        </InlineAlert>
      ) : null}

      <div className="button-row">
        <button type="button" className="button" onClick={create} disabled={!canCreate}>
          {busy ? "در حال ساخت…" : "ساخت مجموعه و شروع افزودن"}
        </button>
      </div>
    </SectionCard>
  );
}

function ActiveSubmission({
  submission,
  loading,
  error,
  onReload,
  onClose,
  onChanged,
}: {
  submission: InputSubmissionRead | null;
  loading: boolean;
  error: string | null;
  onReload: () => void;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);

  async function retryFailed() {
    if (!submission) return;
    setRetrying(true);
    setRetryError(null);
    try {
      await apiPost<InputSubmissionRead>(`/inputs/submissions/${submission.id}/retry-failed`);
      onChanged();
    } catch (caught) {
      setRetryError(errorMessage(caught));
    } finally {
      setRetrying(false);
    }
  }

  if (loading && !submission) return <LoadingBlock label="در حال خواندن مجموعه…" />;
  if (error) return <InlineAlert tone="error" title="مجموعه بارگذاری نشد">{error}</InlineAlert>;
  if (!submission) return null;

  return (
    <SectionCard
      title={submission.label || "مجموعه فعال"}
      description={`${submission.category_name} · ${faDate(submission.created_at)}`}
      action={
        <div className="header-actions">
          <Badge tone={submissionStatusTone(submission.status)}>
            {labelOf(SUBMISSION_STATUS_LABELS, submission.status)}
          </Badge>
          <button type="button" className="button button-ghost button-small" onClick={onClose}>
            بستن مجموعه
          </button>
        </div>
      }
    >
      <div className="inline-stats">
        <div>
          <strong>{faNumber(submission.counts.total)}</strong>
          <span className="muted small">کل موارد</span>
        </div>
        <div>
          <strong className="tone-green">{faNumber(submission.counts.succeeded)}</strong>
          <span className="muted small">موفق</span>
        </div>
        <div>
          <strong className="tone-red">{faNumber(submission.counts.failed)}</strong>
          <span className="muted small">ناموفق</span>
        </div>
        <div>
          <strong className="tone-sky">{faNumber(submission.counts.pending)}</strong>
          <span className="muted small">در انتظار</span>
        </div>
        <div className="button-row">
          <button type="button" className="button button-ghost button-small" onClick={onReload}>
            <RefreshCw size={14} aria-hidden="true" />
            تازه‌سازی
          </button>
          {submission.counts.failed > 0 ? (
            <button
              type="button"
              className="button button-small"
              onClick={retryFailed}
              disabled={retrying}
            >
              {retrying ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              تلاش دوباره موارد ناموفق
            </button>
          ) : null}
        </div>
      </div>

      {retryError ? (
        <InlineAlert tone="error" title="تلاش دوباره انجام نشد">
          {retryError}
        </InlineAlert>
      ) : null}

      <AddItemsPanel submission={submission} onChanged={onChanged} />

      <div className="stack">
        <h3>موارد مجموعه</h3>
        {submission.items.length === 0 ? (
          <EmptyState
            title="هنوز موردی اضافه نشده"
            description="از پنل بالا اولین صفحه وب، ویدیو، متن یا PDF را اضافه کنید."
          />
        ) : (
          <SubmissionItems items={submission.items} />
        )}
      </div>
    </SectionCard>
  );
}

function SubmissionItems({ items }: { items: InputContract[] }) {
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>مورد</th>
            <th>نوع</th>
            <th>وضعیت پردازش</th>
            <th>خطا</th>
            <th>زمان</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.source_id}>
              <td>
                <strong>{item.title ?? item.canonical_url ?? item.original_url ?? "بدون عنوان"}</strong>
                {item.user_metadata?.note ? (
                  <p className="small muted clamp-1">{item.user_metadata.note}</p>
                ) : null}
              </td>
              <td>
                <Badge tone={sourceTypeTone(item.source_type)}>
                  {labelOf(SOURCE_TYPE_LABELS, item.source_type)}
                </Badge>
              </td>
              <td>
                <Badge tone={processingStatusTone(item.processing_status)}>
                  {labelOf(PROCESSING_STATUS_LABELS, item.processing_status)}
                </Badge>
              </td>
              <td className="small">
                {item.error ? String(item.error.message ?? item.error.code ?? "خطا") : "—"}
              </td>
              <td className="small">{faDate(item.created_at)}</td>
              <td>
                <Link className="button button-small button-ghost" href={`/inputs/${item.source_id}`}>
                  جزئیات
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AddItemsPanel({
  submission,
  onChanged,
}: {
  submission: InputSubmissionRead;
  onChanged: () => void;
}) {
  const [tab, setTab] = useState<ComposeTab>("web");
  const [urls, setUrls] = useState("");
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [tagsInput, setTagsInput] = useState("");
  const [results, setResults] = useState<ItemResult[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement | null>(null);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  function parseTags(): string[] {
    const seen = new Set<string>();
    const tags: string[] = [];
    for (const part of tagsInput.split(",")) {
      const tag = part.trim();
      if (!tag || seen.has(tag)) continue;
      seen.add(tag);
      tags.push(tag);
    }
    return tags;
  }

  function selectTab(index: number) {
    const next = TABS[index];
    if (!next) return;
    setTab(next.key);
    tabRefs.current[index]?.focus();
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const step = event.key === "ArrowLeft" ? 1 : -1;
    selectTab((index + step + TABS.length) % TABS.length);
  }

  async function addItems() {
    setError(null);
    setResults([]);
    const tags = parseTags();
    const metadata = {
      category_id: submission.category_id,
      title: title.trim() || null,
      note: note.trim() || null,
      tags,
      submission_id: submission.id,
    };

    try {
      setBusy(true);
      if (tab === "web" || tab === "youtube") {
        const list = urls
          .split(/\r?\n/)
          .map((value) => value.trim())
          .filter(Boolean)
          .slice(0, 20);
        if (list.length === 0) {
          setError("حداقل یک نشانی وارد کنید.");
          return;
        }
        const settled = await Promise.allSettled(
          list.map((url) => apiPost<InputSourceIngestResponse>(`/inputs/${tab}`, { ...metadata, url })),
        );
        setResults(
          settled.map((result, index) =>
            result.status === "fulfilled"
              ? {
                  id: `${index}-${list[index]}`,
                  ok: true,
                  text: result.value.deduplicated
                    ? `${result.value.source.title ?? list[index]} — قبلاً ثبت شده بود`
                    : `${result.value.source.title ?? list[index]} — ثبت شد`,
                }
              : {
                  id: `${index}-${list[index]}`,
                  ok: false,
                  text: `${list[index]} — ${errorMessage(result.reason)}`,
                },
          ),
        );
        setUrls("");
      } else if (tab === "text") {
        const blocks = text
          .split(/\n\s*---\s*\n/)
          .map((value) => value.trim())
          .filter(Boolean)
          .slice(0, 20);
        if (blocks.length === 0) {
          setError("متن ورودی خالی است.");
          return;
        }
        const response = await apiPost<{
          items: Array<{
            index: number;
            success: boolean;
            source: InputContract | null;
            deduplicated: boolean;
            error: string | null;
          }>;
        }>("/inputs/text/batch", {
          submission_id: submission.id,
          items: blocks.map((block) => ({
            ...metadata,
            text: block,
          })),
        });
        setResults(
          response.items.map((item) => ({
            id: `text-${item.index}`,
            ok: item.success,
            text: item.success
              ? `${item.source?.title ?? `متن ${item.index + 1}`} — ثبت شد${
                  item.deduplicated ? " (تکراری)" : ""
                }`
              : `متن ${item.index + 1} — ${item.error ?? "ناموفق"}`,
          })),
        );
        setText("");
      } else {
        if (files.length === 0) {
          setError("حداقل یک فایل PDF انتخاب کنید.");
          return;
        }
        const selectedFiles = files.slice(0, 20);
        const settled = await Promise.allSettled(
          selectedFiles.map((file) => {
            const form = new FormData();
            form.append("file", file);
            form.append("category_id", submission.category_id);
            form.append("submission_id", submission.id);
            if (title.trim()) form.append("title", title.trim());
            if (note.trim()) form.append("note", note.trim());
            for (const tag of tags) form.append("tags", tag);
            return apiPostForm<InputSourceIngestResponse>("/inputs/pdf", form);
          }),
        );
        setResults(
          settled.map((result, index) => {
            const name = selectedFiles[index]?.name ?? `فایل ${index + 1}`;
            return result.status === "fulfilled"
              ? { id: `pdf-${index}-${name}`, ok: true, text: `${name} — ثبت شد` }
              : {
                  id: `pdf-${index}-${name}`,
                  ok: false,
                  text: `${name} — ${errorMessage(result.reason)}`,
                };
          }),
        );
        setFiles([]);
        if (fileInput.current) fileInput.current.value = "";
      }
      setTitle("");
      setNote("");
      setTagsInput("");
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const canAdd =
    !busy &&
    ((tab === "web" || tab === "youtube") ? urls.trim().length > 0 : tab === "text" ? text.trim().length > 0 : files.length > 0);

  return (
    <div className="stack">
      <div className="cycle-tabs" role="tablist" aria-label="نوع مورد جدید">
        {TABS.map((item, index) => {
          const Icon = item.icon;
          const activeTab = tab === item.key;
          return (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={activeTab}
              tabIndex={activeTab ? 0 : -1}
              className={activeTab ? "cycle-tab is-active" : "cycle-tab"}
              ref={(node) => {
                tabRefs.current[index] = node;
              }}
              onClick={() => setTab(item.key)}
              onKeyDown={(event) => onTabKeyDown(event, index)}
            >
              <Icon size={15} aria-hidden="true" />
              {item.label}
            </button>
          );
        })}
      </div>

      {tab === "web" || tab === "youtube" ? (
        <Field
          label={tab === "web" ? "نشانی‌های صفحه وب" : "نشانی‌های ویدیو"}
          hint="هر نشانی در یک خط؛ همه موارد هم‌زمان ارسال می‌شوند (حداکثر ۲۰ مورد)."
        >
          <textarea
            value={urls}
            onChange={(event) => setUrls(event.target.value)}
            rows={4}
            dir="ltr"
            placeholder={
              tab === "web"
                ? "https://example.com/article\nhttps://example.com/another"
                : "https://www.youtube.com/watch?v=…"
            }
          />
        </Field>
      ) : null}

      {tab === "text" ? (
        <Field
          label="متن‌های آزاد"
          hint="هر متن را با یک خط شامل --- از متن بعدی جدا کنید."
        >
          <textarea
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={8}
            dir="auto"
            placeholder={"متن اول…\n---\nمتن دوم…"}
          />
        </Field>
      ) : null}

      {tab === "pdf" ? (
        <Field
          label="فایل‌های PDF"
          hint={
            files.length > 0
              ? `${faNumber(files.length)} فایل انتخاب شده؛ همه هم‌زمان ارسال می‌شوند.`
              : "می‌توانید چند فایل را هم‌زمان انتخاب کنید."
          }
        >
          <input
            ref={fileInput}
            type="file"
            accept="application/pdf"
            multiple
            onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
          />
        </Field>
      ) : null}

      <div className="form-grid">
        <Field label="عنوان" hint="اختیاری؛ روی همه موارد این ارسال اعمال می‌شود.">
          <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={500} />
        </Field>
        <Field label="برچسب‌ها" hint="با کاما جدا کنید؛ حداکثر ۲۰ برچسب.">
          <input
            value={tagsInput}
            onChange={(event) => setTagsInput(event.target.value)}
            placeholder="teaching, ai, research"
            dir="ltr"
          />
        </Field>
      </div>

      <Field label="یادداشت" hint="اختیاری؛ روی همه موارد این ارسال اعمال می‌شود.">
        <textarea value={note} onChange={(event) => setNote(event.target.value)} rows={2} maxLength={2000} />
      </Field>

      {error ? (
        <InlineAlert tone="error" title="افزودن موارد انجام نشد">
          {error}
        </InlineAlert>
      ) : null}

      <div className="button-row">
        <button type="button" className="button" onClick={addItems} disabled={!canAdd}>
          {busy ? <Loader2 size={15} className="spin" aria-hidden="true" /> : <Layers size={15} aria-hidden="true" />}
          {busy ? "در حال ارسال…" : "افزودن به مجموعه"}
        </button>
        <span className="muted small">
          موارد ناموفق پس از ارسال در همان مجموعه قابل تلاش دوباره هستند.
        </span>
      </div>

      {results.length > 0 ? (
        <ul className="result-list" aria-live="polite">
          {results.map((result) => (
            <li key={result.id} className={result.ok ? "is-ok" : "is-error"}>
              {result.ok ? (
                <CheckCircle2 size={15} aria-hidden="true" />
              ) : (
                <AlertTriangle size={15} aria-hidden="true" />
              )}
              <span>{result.text}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
