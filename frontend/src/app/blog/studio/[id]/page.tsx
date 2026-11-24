"use client";

import Link from "next/link";
import { use, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  Card,
  ErrorState,
  Field,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  SectionCard,
} from "@/components/ui";
import { apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import { faDate } from "@/lib/format";
import type { BlogArticleAdmin } from "@/lib/types";
import { BLOG_STATUS_LABELS } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const STATUS_TONES: Record<string, "neutral" | "amber" | "sky" | "green" | "violet"> = {
  draft: "neutral",
  in_review: "amber",
  approved: "sky",
  scheduled: "violet",
  published: "green",
};

export default function BlogArticleEditorPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const article = useResource<BlogArticleAdmin>(`blog:article:${id}`, () =>
    apiGet<BlogArticleAdmin>(`/blog/studio/articles/${id}`),
  );

  if (article.loading) return <LoadingBlock label="در حال خواندن مقاله…" />;
  if (article.error) return <ErrorState message={article.error} retry={article.reload} />;
  if (!article.data) return <ErrorState message="مقاله یافت نشد." retry={article.reload} />;

  return <ArticleEditor article={article.data} onChanged={article.reload} />;
}

function ArticleEditor({ article, onChanged }: { article: BlogArticleAdmin; onChanged: () => void }) {
  const { user } = useAuth();
  const [title, setTitle] = useState(article.title);
  const [slug, setSlug] = useState(article.slug);
  const [excerpt, setExcerpt] = useState(article.excerpt ?? "");
  const [metaDescription, setMetaDescription] = useState(article.meta_description ?? "");
  const [body, setBody] = useState(article.body_markdown);
  const [scheduleAt, setScheduleAt] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const actor = user?.username || user?.full_name || "editor";
  const canReview = !user || user.is_admin || user.role === "reviewer";
  const readOnly = article.status === "published";

  async function save() {
    setBusy("save");
    setError(null);
    setNotice(null);
    try {
      await apiPatch(`/blog/studio/articles/${article.id}`, {
        title,
        slug,
        excerpt: excerpt || null,
        meta_description: metaDescription || null,
        body_markdown: body,
        actor,
      });
      setNotice("تغییرات ذخیره شد و HTML دوباره پاک‌سازی شد.");
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  async function act(action: string, payload: Record<string, unknown>, label: string) {
    setBusy(action);
    setError(null);
    setNotice(null);
    try {
      await apiPost(`/blog/studio/articles/${article.id}/${action}`, { actor, ...payload });
      setNotice(label);
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  async function schedule() {
    if (!scheduleAt) {
      setError("زمان انتشار را انتخاب کنید.");
      return;
    }
    const when = new Date(scheduleAt);
    if (Number.isNaN(when.getTime())) {
      setError("زمان انتخاب‌شده معتبر نیست.");
      return;
    }
    await act("schedule", { scheduled_at: when.toISOString() }, "مقاله زمان‌بندی شد.");
  }

  return (
    <>
      <PageHeader
        eyebrow="استودیو بلاگ"
        title={article.title}
        subtitle="ویرایش متن، اسلاگ و متادیتای سئو؛ انتشار فقط پس از تأیید نهایی انجام می‌شود."
        actions={
          <div className="button-row">
            <Badge tone={STATUS_TONES[article.status] ?? "neutral"}>
              {BLOG_STATUS_LABELS[article.status] ?? article.status}
            </Badge>
            <Link className="button button-ghost" href="/blog/studio">
              بازگشت به فهرست
            </Link>
            {article.status === "published" ? (
              <Link className="button button-ghost" href={`/blog/${encodeURIComponent(article.slug)}`}>
                مشاهده در بلاگ عمومی
              </Link>
            ) : null}
          </div>
        }
      />

      {error ? (
        <InlineAlert tone="error" title="عملیات انجام نشد">
          {error}
        </InlineAlert>
      ) : null}
      {notice ? (
        <InlineAlert tone="success" title="انجام شد">
          {notice}
        </InlineAlert>
      ) : null}
      {readOnly ? (
        <InlineAlert tone="warning" title="مقاله منتشرشده">
          برای ویرایش، ابتدا آن را از انتشار خارج کنید؛ سپس تغییرات ذخیره و دوباره منتشر شود.
        </InlineAlert>
      ) : null}

      <div className="grid-sidebar">
        <div className="stack">
          <Card>
            <div className="stack">
              <Field label="عنوان">
                <input value={title} onChange={(event) => setTitle(event.target.value)} disabled={readOnly} />
              </Field>
              <Field label="اسلاگ" hint="در آدرس عمومی استفاده می‌شود؛ حروف فارسی مجاز است.">
                <input
                  value={slug}
                  onChange={(event) => setSlug(event.target.value)}
                  dir="ltr"
                  disabled={readOnly}
                />
              </Field>
              <Field label="خلاصه">
                <textarea
                  value={excerpt}
                  onChange={(event) => setExcerpt(event.target.value)}
                  rows={3}
                  disabled={readOnly}
                />
              </Field>
              <Field label="توضیح متا (سئو)" hint="حداکثر ۲۰۰ نویسه؛ در نتایج جستجو نمایش داده می‌شود.">
                <textarea
                  value={metaDescription}
                  onChange={(event) => setMetaDescription(event.target.value)}
                  rows={2}
                  disabled={readOnly}
                />
              </Field>
              <div className="button-row">
                <button type="button" className="button" onClick={save} disabled={readOnly || busy !== null}>
                  ذخیره تغییرات
                </button>
              </div>
            </div>
          </Card>

          <SectionCard title="مسیر انتشار" description="هر گذار فقط از وضعیت مجاز انجام می‌شود.">
            <div className="stack">
              {article.status === "draft" ? (
                <button
                  type="button"
                  className="button"
                  disabled={busy !== null}
                  onClick={() => act("submit", {}, "برای بازبینی ارسال شد.")}
                >
                  ارسال به بازبینی
                </button>
              ) : null}
              {article.status === "in_review" && canReview ? (
                <>
                  <button
                    type="button"
                    className="button button-success"
                    disabled={busy !== null}
                    onClick={() => act("approve", {}, "مقاله تأیید شد.")}
                  >
                    تأیید نهایی
                  </button>
                  <button
                    type="button"
                    className="button button-warning"
                    disabled={busy !== null}
                    onClick={() => act("reject", { note: "نیاز به اصلاح" }, "به پیش‌نویس بازگشت.")}
                  >
                    رد و بازگشت به پیش‌نویس
                  </button>
                </>
              ) : null}
              {article.status === "approved" ? (
                <>
                  <div className="field">
                    <span className="field-label">زمان‌بندی انتشار</span>
                    <input
                      type="datetime-local"
                      value={scheduleAt}
                      onChange={(event) => setScheduleAt(event.target.value)}
                      disabled={busy !== null}
                    />
                  </div>
                  <div className="button-row">
                    <button
                      type="button"
                      className="button button-ghost"
                      disabled={busy !== null}
                      onClick={schedule}
                    >
                      زمان‌بندی
                    </button>
                    {canReview ? (
                      <button
                        type="button"
                        className="button button-success"
                        disabled={busy !== null}
                        onClick={() => act("publish", {}, "مقاله منتشر شد.")}
                      >
                        انتشار فوری
                      </button>
                    ) : null}
                  </div>
                </>
              ) : null}
              {article.status === "scheduled" ? (
                <>
                  <p className="muted small">زمان انتشار: {faDate(article.scheduled_at)}</p>
                  <button
                    type="button"
                    className="button button-warning"
                    disabled={busy !== null}
                    onClick={() => act("cancel-schedule", {}, "زمان‌بندی لغو شد.")}
                  >
                    لغو زمان‌بندی
                  </button>
                </>
              ) : null}
              {article.status === "published" && canReview ? (
                <button
                  type="button"
                  className="button button-warning"
                  disabled={busy !== null}
                  onClick={() => act("unpublish", {}, "از انتشار خارج شد.")}
                >
                  خروج از انتشار
                </button>
              ) : null}
              {!canReview && (article.status === "in_review" || article.status === "approved") ? (
                <p className="muted small">تأیید و انتشار در اختیار بازبین است.</p>
              ) : null}
              <p className="muted small">
                آخرین به‌روزرسانی: {faDate(article.updated_at)}
                {article.published_at ? ` — انتشار: ${faDate(article.published_at)}` : ""}
              </p>
            </div>
          </SectionCard>
        </div>

        <div className="stack">
          <SectionCard title="متن مقاله (Markdown)" description="HTML خروجی سمت سرور با فهرست مجاز پاک‌سازی می‌شود.">
            <textarea
              className="code-editor"
              value={body}
              onChange={(event) => setBody(event.target.value)}
              rows={22}
              dir="rtl"
              disabled={readOnly}
              aria-label="متن مقاله"
            />
          </SectionCard>

          <SectionCard
            title="پیش‌نمایش نسخه ذخیره‌شده"
            description="پیش‌نمایش از HTML پاک‌سازی‌شده‌ی ذخیره‌شده ساخته می‌شود؛ برای دیدن تغییرات جدید، ابتدا ذخیره کنید."
          >
            <div className="blog-prose" dangerouslySetInnerHTML={{ __html: article.body_html }} />
          </SectionCard>
        </div>
      </div>
    </>
  );
}
