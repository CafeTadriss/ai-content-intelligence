"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Badge, Card, ErrorState, Field, InlineAlert, KeyValue, LoadingBlock, PageHeader, SectionCard } from "@/components/ui";
import { VisualPanel } from "@/components/visual-panel";
import { apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import { CHANNEL_LABELS, DECISION_LABELS, faDate, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { ContentItem, QualityCheck } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function ContentEditorPage() {
  const params = useParams<{ cycleId: string; itemId: string }>();
  const { cycleId, itemId } = params;
  const item = useResource<ContentItem>(`content-item:${itemId}`, () => apiGet<ContentItem>(`/content/items/${itemId}`));

  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [reviewer, setReviewer] = useState("editor");
  const [note, setNote] = useState("");
  const [distinctness, setDistinctness] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!item.data) return;
    setTitle(item.data.title ?? "");
    setBody(item.data.body);
  }, [item.data]);

  if (item.loading) return <LoadingBlock label="در حال خواندن محتوا…" />;
  if (item.error) return <ErrorState message={item.error} retry={item.reload} />;
  if (!item.data) return null;

  const data = item.data;
  const final = data.status === "approved" || data.status === "rejected";

  async function save() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiPatch<ContentItem>(`/content/items/${itemId}`, { title, body });
      setNotice("تغییرات ذخیره شد و وضعیت به «تولیدشده» بازگشت.");
      item.reload();
      setBody(updated.body);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function review(decision: "approved" | "rejected" | "changes_requested") {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPost<ContentItem>(`/content/items/${itemId}/review`, {
        reviewer_id: reviewer.trim() || "editor",
        decision,
        review_note: note.trim() || null,
        distinctness_note: distinctness.trim() || null,
      });
      setNotice(`تصمیم «${DECISION_LABELS[decision] ?? decision}» ثبت شد.`);
      item.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function recheck() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPost<QualityCheck>(`/content/items/${itemId}/quality-check`);
      setNotice("کنترل کیفیت دوباره اجرا شد.");
      item.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        eyebrow={data.topic_title}
        title={data.title ?? "محتوای بدون عنوان"}
        subtitle={`${CHANNEL_LABELS[data.channel]} · ${data.category_name}`}
        actions={
          <div className="header-actions">
            <Badge tone={statusTone(data.status)}>{labelOf(STATUS_LABELS, data.status)}</Badge>
            <Link className="button button-ghost" href={`/cycles/${cycleId}/content`}>
              بازگشت به بسته‌ها
            </Link>
          </div>
        }
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}
      {data.error_message ? <InlineAlert tone="error" title="خطای تولید یا کیفیت">{data.error_message}</InlineAlert> : null}
      {final ? <InlineAlert tone="warning" title="تصمیم نهایی ثبت شده">این محتوا قابل ویرایش نیست. برای تغییر، چرخه بازبینی جدید لازم است.</InlineAlert> : null}

      <div className="editor-layout">
        <div className="editor-main">
          <SectionCard title="ویرایش متن" description="متن نهایی فارسی؛ کدها و شناسه‌ها انگلیسی می‌مانند.">
            <Field label="عنوان">
              <input value={title} onChange={(event) => setTitle(event.target.value)} disabled={final} />
            </Field>
            <Field label="متن محتوا" hint={`${faNumber(body.length)} نویسه`}>
              <textarea className="editor-textarea" value={body} onChange={(event) => setBody(event.target.value)} disabled={final} rows={22} />
            </Field>
            <div className="button-row">
              <button type="button" className="button" onClick={save} disabled={busy || final}>
                ذخیره تغییرات
              </button>
              <button type="button" className="button button-ghost" onClick={recheck} disabled={busy || data.status === "approved"}>
                اجرای دوباره کنترل کیفیت
              </button>
            </div>
          </SectionCard>

          <SectionCard title="بازبینی انسانی" description="تصمیم نهایی پس از بررسی کیفیت و متن">
            <div className="filters">
              <Field label="شناسه بازبین">
                <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} disabled={final} />
              </Field>
              <Field label="یادداشت بازبینی">
                <input value={note} onChange={(event) => setNote(event.target.value)} placeholder="اختیاری" disabled={final} />
              </Field>
              <Field
                label="یادداشت تمایز"
                hint="اگر موضوع مشابه قبلاً منتشر شده، تفاوت زاویه/عمق/کاربرد را صریحاً بنویسید (حداقل ۲۰ نویسه)."
              >
                <input
                  value={distinctness}
                  onChange={(event) => setDistinctness(event.target.value)}
                  placeholder="مثلاً: این نسخه بر هزینه اجرا تمرکز دارد، نه معماری مدل"
                  disabled={final}
                />
              </Field>
            </div>
            <div className="button-row">
              <button type="button" className="button button-success" onClick={() => review("approved")} disabled={busy || final}>
                تأیید نهایی
              </button>
              <button type="button" className="button button-warning" onClick={() => review("changes_requested")} disabled={busy || final}>
                درخواست اصلاح
              </button>
              <button type="button" className="button button-danger" onClick={() => review("rejected")} disabled={busy || final}>
                رد محتوا
              </button>
            </div>
            {data.reviewed_by ? (
              <p className="muted small">آخرین تصمیم: {data.review_note ?? "—"} · بازبین {data.reviewed_by} · {faDate(data.reviewed_at)}</p>
            ) : null}
          </SectionCard>
        </div>

        <aside className="editor-side">
          <SectionCard title="فراداده تولید">
            <div className="key-grid key-grid-one">
              <KeyValue label="کانال" value={CHANNEL_LABELS[data.channel]} />
              <KeyValue label="دسته" value={data.category_name} />
              <KeyValue label="نویسنده" value={data.prompt_name} />
              <KeyValue label="نسخه پرامپت" value={faNumber(data.prompt_version)} />
              <KeyValue label="مدل" value={data.generation_model ?? "—"} />
              <KeyValue label="ارائه‌دهنده" value={data.generation_provider ?? "—"} />
              <KeyValue label="نسخه بریف" value={data.research_brief_version ? faNumber(data.research_brief_version) : "—"} />
              <KeyValue label="هش محتوا" value={<span className="mono tiny">{data.content_hash.slice(0, 12)}…</span>} />
            </div>
          </SectionCard>

          <SectionCard title="کنترل کیفیت" description="آخرین ارزیابی قطعی">
            {data.latest_quality ? (
              <>
                <div className="inline-between">
                  <Badge tone={statusTone(data.latest_quality.status)}>{labelOf(STATUS_LABELS, data.latest_quality.status)}</Badge>
                  <span className="muted small">{faDate(data.latest_quality.created_at)}</span>
                </div>
                {data.latest_quality.explanation ? (
                  <InlineAlert tone="error" title="دلیل عدم قبول">{data.latest_quality.explanation}</InlineAlert>
                ) : null}
                <ul className="check-list">
                  {data.latest_quality.checks.map((check) => (
                    <li key={check.id}>
                      <span className={check.status === "passed" ? "check-dot is-ok" : "check-dot is-bad"} />
                      <div>
                        <strong>{check.label}</strong>
                        {check.details ? <span className="muted small">{check.details}</span> : null}
                      </div>
                    </li>
                  ))}
                </ul>
                {data.latest_quality.suggested_corrections.length > 0 ? (
                  <div className="correction-box">
                    <h4>پیشنهاد اصلاح</h4>
                    <ul>{data.latest_quality.suggested_corrections.map((item) => <li key={item}>{item}</li>)}</ul>
                  </div>
                ) : null}
              </>
            ) : (
              <p className="muted small">هنوز بررسی کیفیتی برای این محتوا ثبت نشده است.</p>
            )}
          </SectionCard>

          <SectionCard title="ساختار خروجی" description="خروجی JSON نویسنده">
            <details>
              <summary className="text-link">نمایش ساختار</summary>
              <pre className="json-block">{JSON.stringify(data.structured_output, null, 2)}</pre>
            </details>
          </SectionCard>

          <VisualPanel itemId={itemId} />
        </aside>
      </div>
    </>
  );
}
