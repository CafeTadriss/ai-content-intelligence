"use client";

import Link from "next/link";
import { useState } from "react";

import { useAuth } from "@/components/auth-provider";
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
import { CATEGORY_LABELS, faDate, faNumber, labelOf } from "@/lib/format";
import type { BlogArticleAdmin } from "@/lib/types";
import { BLOG_STATUS_LABELS } from "@/lib/types";
import { useResource } from "@/lib/use-api";

interface BlogCandidate {
  id: string;
  title: string | null;
  topic_title: string;
  category_slug: string;
  category_name: string;
  updated_at: string;
}

const STATUS_TONES: Record<string, "neutral" | "amber" | "sky" | "green" | "violet"> = {
  draft: "neutral",
  in_review: "amber",
  approved: "sky",
  scheduled: "violet",
  published: "green",
};

export default function BlogStudioPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const articles = useResource<BlogArticleAdmin[]>(`blog:studio:${status}:${q}`, () =>
    apiGet<BlogArticleAdmin[]>("/blog/studio/articles", {
      status: status || undefined,
      q: q || undefined,
      limit: 100,
    }),
  );
  const candidates = useResource<BlogCandidate[]>("blog:studio:candidates", () =>
    apiGet<BlogCandidate[]>("/blog/studio/candidates"),
  );

  const actor = user?.username || user?.full_name || "editor";
  const canReview = !user || user.is_admin || user.role === "reviewer";

  function reloadAll() {
    articles.reload();
    candidates.reload();
  }

  async function act(article: BlogArticleAdmin, action: string, label: string) {
    setBusy(`${article.id}:${action}`);
    setError(null);
    setNotice(null);
    try {
      await apiPost(`/blog/studio/articles/${article.id}/${action}`, { actor });
      setNotice(`«${article.title}» ${label}.`);
      reloadAll();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  async function createFromCandidate(candidate: BlogCandidate) {
    setBusy(`create:${candidate.id}`);
    setError(null);
    setNotice(null);
    try {
      const article = await apiPost<BlogArticleAdmin>("/blog/studio/articles", {
        content_item_id: candidate.id,
        actor,
      });
      setNotice(`پیش‌نویس مقاله «${article.title}» ساخته شد.`);
      reloadAll();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  async function publishDue() {
    setBusy("publish-due");
    setError(null);
    setNotice(null);
    try {
      const result = await apiPost<{ count: number }>("/blog/studio/articles/publish-due");
      setNotice(
        result.count > 0
          ? `${faNumber(result.count)} مقاله زمان‌بندی‌شده منتشر شد.`
          : "هیچ مقاله‌ای زمان انتشارش نرسیده است.",
      );
      reloadAll();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="استودیو بلاگ"
        title="مدیریت مقاله‌ها"
        subtitle="از محتوای تأییدشده بلاگ، پیش‌نویس بسازید و آن را در مسیر بازبینی، زمان‌بندی و انتشار قرار دهید."
        actions={
          <div className="button-row">
            <button type="button" className="button button-ghost" onClick={publishDue} disabled={busy !== null}>
              انتشار زمان‌بندی‌شده‌های سررسیده
            </button>
            <Link className="button button-ghost" href="/blog">
              مشاهده بلاگ عمومی
            </Link>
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

      <Card>
        <div className="filters">
          <Field label="جستجو">
            <input
              type="search"
              value={q}
              onChange={(event) => setQ(event.target.value)}
              placeholder="عنوان یا متن مقاله…"
            />
          </Field>
          <Field label="وضعیت">
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">همه وضعیت‌ها</option>
              {Object.entries(BLOG_STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      <SectionCard
        title="مقاله‌ها"
        description="ویرایش متن، اسلاگ و متادیتا در صفحه هر مقاله انجام می‌شود."
        action={articles.loading ? null : <Badge tone="neutral">{faNumber(articles.data?.length ?? 0)} مقاله</Badge>}
      >
        {articles.loading ? <LoadingBlock label="در حال خواندن مقاله‌ها…" /> : null}
        {articles.error ? <ErrorState message={articles.error} retry={articles.reload} /> : null}
        {!articles.loading && !articles.error && (articles.data?.length ?? 0) === 0 ? (
          <EmptyState
            title="مقاله‌ای با این فیلتر نیست"
            description="از بخش «کاندیدهای آماده» یک محتوای تأییدشده را به مقاله تبدیل کنید."
          />
        ) : null}
        {!articles.loading && !articles.error && (articles.data?.length ?? 0) > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>عنوان</th>
                  <th>دسته</th>
                  <th>وضعیت</th>
                  <th>انتشار</th>
                  <th>اقدام</th>
                </tr>
              </thead>
              <tbody>
                {(articles.data ?? []).map((article) => (
                  <tr key={article.id}>
                    <td>
                      <Link href={`/blog/studio/${article.id}`} className="strong-link">
                        {article.title}
                      </Link>
                      <div className="muted small mono" dir="ltr">
                        /{article.slug}
                      </div>
                    </td>
                    <td>{labelOf(CATEGORY_LABELS, article.category_slug)}</td>
                    <td>
                      <Badge tone={STATUS_TONES[article.status] ?? "neutral"}>
                        {BLOG_STATUS_LABELS[article.status] ?? article.status}
                      </Badge>
                      {article.scheduled_at ? (
                        <div className="muted small">زمان‌بندی: {faDate(article.scheduled_at)}</div>
                      ) : null}
                    </td>
                    <td className="muted small">{faDate(article.published_at)}</td>
                    <td>
                      <div className="button-row">
                        <Link className="button button-ghost button-small" href={`/blog/studio/${article.id}`}>
                          ویرایش
                        </Link>
                        {article.status === "draft" ? (
                          <button
                            type="button"
                            className="button button-small"
                            disabled={busy !== null}
                            onClick={() => act(article, "submit", "برای بازبینی ارسال شد")}
                          >
                            ارسال به بازبینی
                          </button>
                        ) : null}
                        {article.status === "in_review" && canReview ? (
                          <>
                            <button
                              type="button"
                              className="button button-success button-small"
                              disabled={busy !== null}
                              onClick={() => act(article, "approve", "تأیید شد")}
                            >
                              تأیید
                            </button>
                            <button
                              type="button"
                              className="button button-warning button-small"
                              disabled={busy !== null}
                              onClick={() => act(article, "reject", "به پیش‌نویس بازگشت")}
                            >
                              رد
                            </button>
                          </>
                        ) : null}
                        {article.status === "approved" && canReview ? (
                          <button
                            type="button"
                            className="button button-success button-small"
                            disabled={busy !== null}
                            onClick={() => act(article, "publish", "منتشر شد")}
                          >
                            انتشار
                          </button>
                        ) : null}
                        {article.status === "scheduled" && canReview ? (
                          <button
                            type="button"
                            className="button button-warning button-small"
                            disabled={busy !== null}
                            onClick={() => act(article, "cancel-schedule", "زمان‌بندی لغو شد")}
                          >
                            لغو زمان‌بندی
                          </button>
                        ) : null}
                        {article.status === "published" ? (
                          <Link className="button button-ghost button-small" href={`/blog/${encodeURIComponent(article.slug)}`}>
                            لینک عمومی
                          </Link>
                        ) : null}
                        {article.status === "published" && canReview ? (
                          <button
                            type="button"
                            className="button button-warning button-small"
                            disabled={busy !== null}
                            onClick={() => act(article, "unpublish", "از انتشار خارج شد")}
                          >
                            خروج از انتشار
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </SectionCard>

      <SectionCard
        title="کاندیدهای آماده"
        description="محتوای بلاگ با وضعیت «تأییدشده» که هنوز مقاله ندارد."
        action={
          candidates.loading ? null : <Badge tone="sky">{faNumber(candidates.data?.length ?? 0)} کاندید</Badge>
        }
      >
        {candidates.loading ? <LoadingBlock label="در حال خواندن کاندیدها…" /> : null}
        {candidates.error ? <ErrorState message={candidates.error} retry={candidates.reload} /> : null}
        {!candidates.loading && !candidates.error && (candidates.data?.length ?? 0) === 0 ? (
          <EmptyState
            title="کاندید تأییدشده‌ای باقی نمانده"
            description="پس از تأیید محتوای بلاگ در چرخه تولید، اینجا ظاهر می‌شود."
          />
        ) : null}
        {!candidates.loading && !candidates.error && (candidates.data?.length ?? 0) > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>موضوع</th>
                  <th>عنوان محتوا</th>
                  <th>دسته</th>
                  <th>آخرین به‌روزرسانی</th>
                  <th>اقدام</th>
                </tr>
              </thead>
              <tbody>
                {(candidates.data ?? []).map((candidate) => (
                  <tr key={candidate.id}>
                    <td>{candidate.topic_title}</td>
                    <td className="muted">{candidate.title ?? "—"}</td>
                    <td>{labelOf(CATEGORY_LABELS, candidate.category_slug)}</td>
                    <td className="muted small">{faDate(candidate.updated_at)}</td>
                    <td>
                      <button
                        type="button"
                        className="button button-small"
                        disabled={busy !== null}
                        onClick={() => createFromCandidate(candidate)}
                      >
                        ساخت پیش‌نویس
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </SectionCard>
    </>
  );
}
