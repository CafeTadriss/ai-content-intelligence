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
  StatCard,
} from "@/components/ui";
import { apiGet, apiPost, apiPut, errorMessage } from "@/lib/api";
import { faDate, faNumber } from "@/lib/format";
import {
  PUBLICATION_MODE_LABELS,
  PUBLISHING_JOB_LABELS,
  type ChannelCapability,
  type PublishingJob,
  type PublishingJobDetail,
  type PublishingJobList,
  type PublishingOverview,
  type PublishingPolicy,
  type PublishingPreview,
} from "@/lib/types";
import { useResource } from "@/lib/use-api";

interface Candidate {
  id: string;
  title: string | null;
  channel: string;
  topic_title: string;
  category_id: string | null;
  category_slug: string;
  category_name: string;
  updated_at: string;
}

const JOB_TONES: Record<PublishingJob["status"], "neutral" | "amber" | "sky" | "green" | "red" | "violet"> = {
  pending: "sky",
  scheduled: "violet",
  running: "amber",
  sent: "green",
  failed: "red",
  cancelled: "neutral",
};

const BLOG_STATUS_LABELS: Record<string, string> = {
  draft: "پیش‌نویس",
  in_review: "در بازبینی",
  approved: "تأییدشده",
  scheduled: "زمان‌بندی‌شده",
  published: "منتشرشده",
};

const BLOG_STATUS_TONES: Record<string, "neutral" | "amber" | "sky" | "green" | "violet"> = {
  draft: "neutral",
  in_review: "amber",
  approved: "sky",
  scheduled: "violet",
  published: "green",
};

export default function PublishingPage() {
  const { user, can } = useAuth();
  const [statusFilter, setStatusFilter] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selectedJob, setSelectedJob] = useState<string | null>(null);
  const [manualItem, setManualItem] = useState<Candidate | null>(null);
  const [manualChannel, setManualChannel] = useState("");
  const [manualReference, setManualReference] = useState("");
  const [manualNote, setManualNote] = useState("");

  const actor = user?.username || user?.full_name || "editor";
  // Backend guards are the source of truth; these flags only hide actions the
  // caller cannot perform. Editors queue/cancel/retry, reviewers send, and only
  // the super admin edits the policy matrix.
  const canManagePolicy = can("publishing.manage");
  const canEnqueue = can("content.manage");
  const canSend = can("content.approve");
  const canManualPublish = can("content.manage");

  const policies = useResource<PublishingPolicy[]>("publishing:policies", () =>
    apiGet<PublishingPolicy[]>("/publishing/policies"),
  );
  const capabilities = useResource<ChannelCapability[]>("publishing:capabilities", () =>
    apiGet<ChannelCapability[]>("/publishing/channels"),
  );
  const candidates = useResource<Candidate[]>("publishing:candidates", () =>
    apiGet<Candidate[]>("/publishing/items/candidates"),
  );
  const manualCandidates = useResource<Candidate[]>("publishing:manual-candidates", async () => {
    const lists = await Promise.all(
      ["instagram_reels", "youtube"].map((channel) =>
        apiGet<Candidate[]>("/publishing/items/candidates", { channel, limit: 50 }),
      ),
    );
    return lists.flat();
  });
  const jobs = useResource<PublishingJobList>(`publishing:jobs:${statusFilter}`, () =>
    apiGet<PublishingJobList>("/publishing/jobs", { status: statusFilter || undefined, limit: 100 }),
  );
  const detail = useResource<PublishingJobDetail | null>(`publishing:job:${selectedJob}`, () =>
    selectedJob ? apiGet<PublishingJobDetail>(`/publishing/jobs/${selectedJob}`) : Promise.resolve(null),
  );
  // Phase 8: one aggregated read model over Telegram + Blog.
  const overview = useResource<PublishingOverview>("publishing:overview", () =>
    apiGet<PublishingOverview>("/publishing/overview"),
  );

  const manualCapabilities = (capabilities.data ?? []).filter((item) => item.delivery === "manual");

  function reloadAll() {
    policies.reload();
    capabilities.reload();
    candidates.reload();
    manualCandidates.reload();
    jobs.reload();
    detail.reload();
    overview.reload();
  }

  async function run(key: string, action: () => Promise<void>, done: string) {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(done);
      reloadAll();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  async function processDue() {
    await run(
      "process-due",
      async () => {
        const result = await apiPost<{ count: number }>("/publishing/process-due");
        setNotice(
          result.count > 0
            ? `${faNumber(result.count)} پست تلگرام ارسال شد.`
            : "هیچ کاری در صف سررسید ندارد.",
        );
      },
      "صف پردازش شد.",
    );
  }

  async function enqueue(candidate: Candidate, scheduledAt?: string) {
    await run(
      `enqueue:${candidate.id}`,
      async () => {
        await apiPost(`/publishing/items/${candidate.id}/enqueue`, {
          actor,
          scheduled_at: scheduledAt ?? null,
        });
      },
      `«${candidate.topic_title}» در صف انتشار قرار گرفت.`,
    );
  }

  async function markPublished() {
    if (!manualItem) return;
    if (manualReference.trim().length < 3) {
      setError("مرجع انتشار باید حداقل ۳ نویسه باشد.");
      return;
    }
    await run(
      `manual:${manualItem.id}`,
      async () => {
        await apiPost(`/publishing/items/${manualItem.id}/mark-published`, {
          channel: manualItem.channel,
          reference: manualReference.trim(),
          actor,
          note: manualNote.trim() || null,
        });
      },
      `تحویل دستی «${manualItem.topic_title}» با مرجع ثبت شد.`,
    );
    setManualItem(null);
    setManualReference("");
    setManualNote("");
  }

  async function jobAction(job: PublishingJob, action: string, label: string) {
    await run(
      `${action}:${job.id}`,
      async () => {
        await apiPost(`/publishing/jobs/${job.id}/${action}`, { actor });
        if (selectedJob === job.id) setSelectedJob(job.id);
      },
      label,
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="انتشار"
        title="مدیریت انتشار تلگرام و بلاگ"
        subtitle="سیاست انتشار هر دسته را تعیین کنید، محتوای تأییدشده را پیش‌نمایش و در صف ارسال قرار دهید؛ هر ارسال با شناسه پیام ثبت می‌شود. وضعیت بلاگ هم در همین صفحه است."
        actions={
          canManagePolicy ? (
            <div className="button-row">
              <button type="button" className="button button-ghost" onClick={processDue} disabled={busy !== null}>
                پردازش صف سررسیده
              </button>
            </div>
          ) : null
        }
      />

      {overview.data ? (
        <div className="stat-grid stat-grid-5">
          <StatCard
            label="کارهای تلگرام"
            value={overview.data.totals.telegram_jobs ?? 0}
            hint={`${faNumber(overview.data.totals.telegram_open ?? 0)} در صف`}
            tone="sky"
          />
          <StatCard
            label="ارسال‌شده"
            value={overview.data.totals.telegram_sent ?? 0}
            hint={`${faNumber(overview.data.totals.telegram_failed ?? 0)} ناموفق`}
            tone="green"
          />
          <StatCard
            label="تلاش‌ها"
            value={overview.data.totals.attempts ?? 0}
            hint="مجموع تلاش‌های ارسال"
            tone="amber"
          />
          <StatCard
            label="مقالات بلاگ"
            value={overview.data.totals.blog_articles ?? 0}
            hint={`${faNumber(overview.data.totals.blog_open ?? 0)} در جریان`}
            tone="violet"
          />
          <StatCard
            label="منتشرشده در بلاگ"
            value={overview.data.totals.blog_published ?? 0}
            hint="پس از تأیید نهایی"
            tone="green"
          />
        </div>
      ) : null}

      {overview.data && overview.data.blog_articles.length > 0 ? (
        <SectionCard
          title="مقالات بلاگ"
          description="همان جریان تأیید بلاگ؛ ویرایش و انتشار در استودیو بلاگ انجام می‌شود."
          action={
            <Link className="button button-small button-ghost" href="/blog/studio">
              استودیو بلاگ
            </Link>
          }
        >
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>عنوان</th>
                  <th>دسته</th>
                  <th>وضعیت</th>
                  <th>زمان انتشار</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {overview.data.blog_articles.map((article) => (
                  <tr key={article.id}>
                    <td>
                      <Link className="table-link" href={`/blog/${article.slug}`}>
                        {article.title}
                      </Link>
                    </td>
                    <td className="small">{article.category_slug}</td>
                    <td>
                      <Badge tone={BLOG_STATUS_TONES[article.status] ?? "neutral"}>
                        {BLOG_STATUS_LABELS[article.status] ?? article.status}
                      </Badge>
                    </td>
                    <td className="small">{article.published_at ? faDate(article.published_at) : "—"}</td>
                    <td>
                      <Link className="button button-small button-ghost" href={`/blog/studio/${article.id}`}>
                        استودیو
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionCard>
      ) : null}

      <SectionCard
        title="کانال‌های انتشار"
        description="این جدول مرز واقعی هر کانال را نشان می‌دهد: تلگرام و بلاگ ارسال/انتشار واقعی دارند؛ اینستاگرام و یوتیوب فقط با ثبت تحویل انسانی ثبت می‌شوند."
      >
        {capabilities.loading ? <LoadingBlock label="در حال خواندن کانال‌ها…" /> : null}
        {capabilities.error ? <ErrorState message={capabilities.error} retry={capabilities.reload} /> : null}
        {capabilities.data ? (
          <div className="channel-grid">
            {capabilities.data.map((item) => (
              <Card as="article" key={item.channel} className="channel-card">
                <div className="inline-between">
                  <strong>{item.label_fa}</strong>
                  <Badge
                    tone={
                      item.delivery === "automatic"
                        ? "green"
                        : item.delivery === "editorial"
                          ? "sky"
                          : "violet"
                    }
                  >
                    {item.delivery === "automatic"
                      ? "ارسال خودکار"
                      : item.delivery === "editorial"
                        ? "انتشار تحریریه"
                        : "تحویل دستی"}
                  </Badge>
                </div>
                <p className="small muted">{item.description}</p>
                {overview.data?.channels?.[item.channel] ? (
                  <p className="tiny muted">
                    {faNumber(overview.data.channels[item.channel]?.total ?? 0)} رکورد ·{" "}
                    {faNumber(overview.data.channels[item.channel]?.by_status?.sent ?? 0)} تحویل‌شده
                  </p>
                ) : null}
              </Card>
            ))}
          </div>
        ) : null}
      </SectionCard>

      {manualCapabilities.length > 0 ? (
        <SectionCard
          title="تحویل دستی اینستاگرام و یوتیوب"
          description="این کانال‌ها در این استقرار API ارسال ندارند. پس از انتشار واقعی در ابزار بیرونی، مرجع را ثبت کنید تا محتوا «منتشرشده» شود؛ هیچ ارسال ساختگی انجام نمی‌شود."
        >
          {manualCandidates.loading ? <LoadingBlock label="در حال خواندن موارد آماده…" /> : null}
          {manualCandidates.error ? (
            <ErrorState message={manualCandidates.error} retry={manualCandidates.reload} />
          ) : null}
          {!manualCandidates.loading && (manualCandidates.data?.length ?? 0) === 0 ? (
            <EmptyState
              title="مورد تأییدشده‌ای برای این کانال‌ها نیست"
              description="محتوای ریلز یا یوتیوب پس از تأیید نهایی اینجا برای ثبت تحویل ظاهر می‌شود."
            />
          ) : null}
          {(manualCandidates.data?.length ?? 0) > 0 ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>محتوا</th>
                    <th>کانال</th>
                    <th>دسته</th>
                    <th>به‌روزرسانی</th>
                    <th>اقدام</th>
                  </tr>
                </thead>
                <tbody>
                  {manualCandidates.data?.map((candidate) => (
                    <tr key={candidate.id}>
                      <td>
                        <span className="strong-link">{candidate.title ?? candidate.topic_title}</span>
                      </td>
                      <td>
                        <Badge tone={candidate.channel === "youtube" ? "violet" : "rose"}>
                          {candidate.channel === "youtube" ? "یوتیوب" : "اینستاگرام"}
                        </Badge>
                      </td>
                      <td>{candidate.category_name || candidate.category_slug}</td>
                      <td className="muted small">{faDate(candidate.updated_at)}</td>
                      <td>
                        <button
                          type="button"
                          className="button button-small"
                          disabled={busy !== null || !canManualPublish}
                          onClick={() => {
                            setManualItem(candidate);
                            setManualChannel(candidate.channel);
                            setManualReference("");
                            setManualNote("");
                          }}
                        >
                          ثبت تحویل
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {manualItem ? (
            <Card as="article" className="stack">
              <div className="inline-between">
                <strong>ثبت تحویل: {manualItem.title ?? manualItem.topic_title}</strong>
                <Badge tone={manualChannel === "youtube" ? "violet" : "rose"}>
                  {manualChannel === "youtube" ? "یوتیوب" : "اینستاگرام"}
                </Badge>
              </div>
              <Field label="مرجع انتشار" hint="نشانی پست/ویدیو یا شناسه انتشار در ابزار بیرونی (حداقل ۳ نویسه).">
                <input
                  value={manualReference}
                  onChange={(event) => setManualReference(event.target.value)}
                  placeholder="https://… یا شناسه انتشار"
                  dir="ltr"
                />
              </Field>
              <Field label="یادداشت (اختیاری)" hint="توضیح کوتاه برای تحریریه.">
                <textarea
                  value={manualNote}
                  onChange={(event) => setManualNote(event.target.value)}
                  rows={2}
                  maxLength={2000}
                />
              </Field>
              <div className="button-row">
                <button
                  type="button"
                  className="button"
                  onClick={markPublished}
                  disabled={busy !== null || manualReference.trim().length < 3}
                >
                  ثبت انتشار دستی
                </button>
                <button
                  type="button"
                  className="button button-ghost"
                  onClick={() => {
                    setManualItem(null);
                    setManualReference("");
                    setManualNote("");
                  }}
                >
                  انصراف
                </button>
              </div>
            </Card>
          ) : null}
        </SectionCard>
      ) : null}

      {!canEnqueue && !canSend ? (
        <InlineAlert tone="info" title="دسترسی فقط‌خواندنی">
          صف کردن، ارسال فوری و ثبت تحویل دستی نیازمند نقش ویرایشگر یا بازبین است. وضعیت، پیش‌نمایش و
          تاریخچه برای شما قابل مشاهده است.
        </InlineAlert>
      ) : null}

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
      {detail.data && detail.data.status === "failed" && detail.data.last_error ? (
        <InlineAlert tone="warning" title="آخرین خطای ارسال">
          {detail.data.last_error}
        </InlineAlert>
      ) : null}

      <SectionCard
        title="سیاست انتشار هر دسته"
        description="بدون سیاست، انتشار دستی و فقط پس از تأیید نهایی است. «انتشار خودکار» فقط کار صف‌کردن را خودکار می‌کند و گate تأیید را دور نمی‌زند."
      >
        {policies.loading ? <LoadingBlock label="در حال خواندن سیاست‌ها…" /> : null}
        {policies.error ? <ErrorState message={policies.error} retry={policies.reload} /> : null}
        {!policies.loading && !policies.error ? (
          <PolicyMatrix
            policies={policies.data ?? []}
            actor={actor}
            busy={busy !== null}
            readOnly={!canManagePolicy}
            onSaved={(done) => {
              setNotice(done);
              reloadAll();
            }}
            onError={setError}
            onBusy={setBusy}
          />
        ) : null}
      </SectionCard>

      <SectionCard
        title="آماده ارسال"
        description="محتوای تلگرامِ تأییدشده که هنوز در صف انتشار نیست."
        action={
          candidates.loading ? null : <Badge tone="sky">{faNumber(candidates.data?.length ?? 0)} مورد</Badge>
        }
      >
        {candidates.loading ? <LoadingBlock label="در حال خواندن موارد آماده…" /> : null}
        {candidates.error ? <ErrorState message={candidates.error} retry={candidates.reload} /> : null}
        {!candidates.loading && !candidates.error && (candidates.data?.length ?? 0) === 0 ? (
          <EmptyState
            title="مورد آماده‌ای نیست"
            description="پس از تأیید محتوای تلگرام در چرخه تولید، اینجا ظاهر می‌شود."
          />
        ) : null}
        {!candidates.loading && !candidates.error && (candidates.data?.length ?? 0) > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>موضوع</th>
                  <th>دسته</th>
                  <th>آخرین به‌روزرسانی</th>
                  <th>اقدام</th>
                </tr>
              </thead>
              <tbody>
                {(candidates.data ?? []).map((candidate) => (
                  <tr key={candidate.id}>
                    <td>
                      <span className="strong-link">{candidate.title ?? candidate.topic_title}</span>
                    </td>
                    <td>{candidate.category_name || candidate.category_slug}</td>
                    <td className="muted small">{faDate(candidate.updated_at)}</td>
                    <td>
                      <div className="button-row">
                        <button
                          type="button"
                          className="button button-ghost button-small"
                          disabled={busy !== null}
                          onClick={() =>
                            run(
                              `preview:${candidate.id}`,
                              async () => {
                                const preview = await apiGet<PublishingPreview>(
                                  `/publishing/items/${candidate.id}/preview`,
                                );
                                setSelectedJob(null);
                                setNotice(
                                  preview.eligible
                                    ? `پیش‌نمایش آماده است: ${preview.kind === "photo" ? "پست تصویری" : "پیام متنی"} با ${faNumber(preview.character_count)} نویسه.`
                                    : preview.reason ?? "این مورد آماده ارسال نیست.",
                                );
                              },
                              "پیش‌نمایش ساخته شد.",
                            )
                          }
                        >
                          پیش‌نمایش
                        </button>
                        <button
                          type="button"
                          className="button button-small"
                          disabled={busy !== null || !canEnqueue}
                          onClick={() => enqueue(candidate)}
                        >
                          صف کردن
                        </button>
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
        title="کارهای انتشار"
        description="تاریخچه صف با وضعیت، تلاش‌ها و شناسه پیام‌های ارسال‌شده."
        action={jobs.loading ? null : <Badge tone="neutral">{faNumber(jobs.data?.total ?? 0)} کار</Badge>}
      >
        <Card className="filters">
          <Field label="وضعیت">
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              <option value="">همه وضعیت‌ها</option>
              {Object.entries(PUBLISHING_JOB_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
        </Card>

        {jobs.loading ? <LoadingBlock label="در حال خواندن کارها…" /> : null}
        {jobs.error ? <ErrorState message={jobs.error} retry={jobs.reload} /> : null}
        {!jobs.loading && !jobs.error && (jobs.data?.items.length ?? 0) === 0 ? (
          <EmptyState title="کاری با این وضعیت نیست" description="از بخش «آماده ارسال» محتوا را صف کنید." />
        ) : null}
        {!jobs.loading && !jobs.error && (jobs.data?.items.length ?? 0) > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>محتوا</th>
                  <th>دسته</th>
                  <th>وضعیت</th>
                  <th>تلاش‌ها</th>
                  <th>اقدام</th>
                </tr>
              </thead>
              <tbody>
                {(jobs.data?.items ?? []).map((job) => (
                  <tr key={job.id}>
                    <td>
                      <span className="strong-link">{job.title ?? job.topic_title}</span>
                      {job.message_id ? (
                        <div className="muted small mono" dir="ltr">
                          message {job.message_id}
                        </div>
                      ) : null}
                    </td>
                    <td>{job.category_name || job.category_slug}</td>
                    <td>
                      <Badge tone={JOB_TONES[job.status] ?? "neutral"}>
                        {PUBLISHING_JOB_LABELS[job.status] ?? job.status}
                      </Badge>
                      {job.scheduled_at && job.status === "scheduled" ? (
                        <div className="muted small">زمان ارسال: {faDate(job.scheduled_at)}</div>
                      ) : null}
                      {job.next_attempt_at && job.status === "pending" ? (
                        <div className="muted small">تلاش بعدی: {faDate(job.next_attempt_at)}</div>
                      ) : null}
                      {job.sent_at ? <div className="muted small">ارسال: {faDate(job.sent_at)}</div> : null}
                      {job.publication_mode === "manual" ? (
                        <div className="tiny muted">
                          {PUBLICATION_MODE_LABELS.manual}
                          {job.external_reference ? ` · ${job.external_reference}` : ""}
                        </div>
                      ) : null}
                    </td>
                    <td className="muted small">
                      {faNumber(job.attempts)} از {faNumber(job.max_attempts)}
                    </td>
                    <td>
                      <div className="button-row">
                        <button
                          type="button"
                          className="button button-ghost button-small"
                          onClick={() => setSelectedJob(selectedJob === job.id ? null : job.id)}
                        >
                          جزئیات
                        </button>
                        {job.status !== "sent" && job.status !== "running" && canSend ? (
                          <button
                            type="button"
                            className="button button-success button-small"
                            disabled={busy !== null}
                            onClick={() => jobAction(job, "send-now", "پست تلگرام ارسال شد.")}
                          >
                            ارسال فوری
                          </button>
                        ) : null}
                        {job.status === "failed" && canEnqueue ? (
                          <button
                            type="button"
                            className="button button-small"
                            disabled={busy !== null}
                            onClick={() => jobAction(job, "retry", "کار برای تلاش مجدد آماده شد.")}
                          >
                            تلاش مجدد
                          </button>
                        ) : null}
                        {(job.status === "pending" || job.status === "scheduled") && canEnqueue ? (
                          <button
                            type="button"
                            className="button button-warning button-small"
                            disabled={busy !== null}
                            onClick={() => jobAction(job, "cancel", "کار لغو شد.")}
                          >
                            لغو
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

        {selectedJob && detail.data ? <JobDetailPanel detail={detail.data} /> : null}
      </SectionCard>

      <SectionCard
        title="رکوردهای تحویل دستی"
        description="این‌ها ارسال خودکار نیستند: ویرایشگر مرجع انتشار واقعی در اینستاگرام/یوتیوب را ثبت کرده است."
        action={
          overview.data ? (
            <Badge tone="violet">{faNumber(overview.data.manual_jobs?.length ?? 0)} رکورد</Badge>
          ) : null
        }
      >
        {!overview.data || (overview.data.manual_jobs?.length ?? 0) === 0 ? (
          <p className="muted small">هنوز تحویل دستی ثبت نشده است.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>محتوا</th>
                  <th>کانال</th>
                  <th>مرجع</th>
                  <th>ثبت‌کننده</th>
                  <th>زمان</th>
                </tr>
              </thead>
              <tbody>
                {overview.data.manual_jobs.map((job) => (
                  <tr key={job.id}>
                    <td>
                      <span className="strong-link">{job.title ?? job.topic_title}</span>
                      {job.note ? <div className="tiny muted">{job.note}</div> : null}
                    </td>
                    <td>
                      <Badge tone={job.channel === "youtube" ? "violet" : "rose"}>
                        {job.channel === "youtube" ? "یوتیوب" : "اینستاگرام"}
                      </Badge>
                    </td>
                    <td className="mono small" dir="ltr">
                      {job.external_reference ?? "—"}
                    </td>
                    <td className="small">{job.published_by ?? job.created_by ?? "—"}</td>
                    <td className="small">{faDate(job.sent_at ?? job.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
    </>
  );
}

function JobDetailPanel({ detail }: { detail: PublishingJobDetail }) {
  return (
    <div className="grid-sidebar">
      <div className="stack">
        <SectionCard title="تاریخچه تلاش‌ها" description="هر تلاش با کد خطا و مدت‌زمان ثبت می‌شود.">
          {detail.attempts_log.length === 0 ? (
            <p className="muted small">هنوز تلاشی ثبت نشده است.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>وضعیت</th>
                    <th>خطا</th>
                    <th>مدت</th>
                    <th>زمان</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.attempts_log.map((attempt) => (
                    <tr key={attempt.id}>
                      <td>{faNumber(attempt.attempt_number)}</td>
                      <td>
                        <Badge tone={attempt.status === "success" ? "green" : "red"}>
                          {attempt.status === "success" ? "موفق" : "ناموفق"}
                        </Badge>
                      </td>
                      <td className="muted small">{attempt.error_message ?? "—"}</td>
                      <td className="muted small">{attempt.duration_ms ? `${faNumber(attempt.duration_ms)} میلی‌ثانیه` : "—"}</td>
                      <td className="muted small">{faDate(attempt.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>
        <SectionCard title="پیام‌های ارسال‌شده" description="شناسه پیام تلگرام برای هر بخش از محتوا.">
          {detail.messages.length === 0 ? (
            <p className="muted small">هنوز پیامی ارسال نشده است.</p>
          ) : (
            <ul className="mini-table">
              {detail.messages.map((message) => (
                <li className="mini-row" key={message.id}>
                  <span>
                    <Badge tone={message.kind === "photo" ? "violet" : "sky"}>
                      {message.kind === "photo" ? "تصویر" : "متن"}
                    </Badge>
                  </span>
                  <span className="mono small" dir="ltr">
                    {message.chat_username}:{message.message_id}
                  </span>
                  <span className="muted small">{faDate(message.sent_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>
      <div className="stack">
        <SectionCard title="پیش‌نمایش محتوا" description="همان متنی که به تلگرام ارسال می‌شود.">
          <PayloadPreview payload={detail.payload} />
        </SectionCard>
      </div>
    </div>
  );
}

function PayloadPreview({ payload }: { payload: Record<string, unknown> }) {
  const kind = String(payload.kind ?? "");
  if (kind === "photo") {
    const caption = String(payload.caption ?? "");
    const remainder = Array.isArray(payload.remainder) ? (payload.remainder as string[]) : [];
    return (
      <div className="stack">
        <p className="badge tone-violet">پست تصویری + {faNumber(remainder.length)} پیام پیرو</p>
        <div className="blog-prose">{caption}</div>
        {remainder.map((chunk, index) => (
          <div className="blog-prose" key={index}>
            {chunk}
          </div>
        ))}
      </div>
    );
  }
  const chunks = Array.isArray(payload.chunks) ? (payload.chunks as string[]) : [];
  if (chunks.length === 0) {
    return <p className="muted small">محتوایی برای نمایش نیست.</p>;
  }
  return (
    <div className="stack">
      <p className="badge tone-sky">{faNumber(chunks.length)} پیام متنی</p>
      {chunks.map((chunk, index) => (
        <div className="blog-prose" key={index}>
          {chunk}
        </div>
      ))}
    </div>
  );
}

function PolicyMatrix({
  policies,
  actor,
  busy,
  readOnly,
  onSaved,
  onError,
  onBusy,
}: {
  policies: PublishingPolicy[];
  actor: string;
  busy: boolean;
  readOnly: boolean;
  onSaved: (message: string) => void;
  onError: (message: string) => void;
  onBusy: (key: string | null) => void;
}) {
  const [targets, setTargets] = useState<Record<string, string>>({});

  async function save(policy: PublishingPolicy, enabled: boolean, autoPublish: boolean) {
    onBusy(`policy:${policy.category_id}`);
    onError("");
    try {
      await apiPut(`/publishing/policies/${policy.category_id}`, {
        enabled,
        auto_publish: autoPublish,
        target_channel: targets[policy.category_id] ?? policy.target_channel ?? "",
        actor,
      });
      onSaved(`سیاست «${policy.category_name}» ذخیره شد.`);
    } catch (caught) {
      onError(errorMessage(caught));
    } finally {
      onBusy(null);
    }
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>دسته</th>
            <th>فعال</th>
            <th>انتشار خودکار پس از تأیید</th>
            <th>کانال مقصد</th>
            <th>اقدام</th>
          </tr>
        </thead>
        <tbody>
          {policies.map((policy) => {
            const autoKey = `auto:${policy.category_id}`;
            const enabledKey = `enabled:${policy.category_id}`;
            return (
              <PolicyRow
                key={policy.category_id}
                policy={policy}
                busy={busy}
                actor={actor}
                readOnly={readOnly}
                targets={targets}
                setTargets={setTargets}
                onSaved={onSaved}
                onError={onError}
                onBusy={onBusy}
                autoKey={autoKey}
                enabledKey={enabledKey}
                save={save}
              />
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function PolicyRow({
  policy,
  busy,
  readOnly,
  targets,
  setTargets,
  onSaved,
  onError,
  onBusy,
  save,
}: {
  policy: PublishingPolicy;
  busy: boolean;
  readOnly: boolean;
  actor: string;
  targets: Record<string, string>;
  setTargets: (next: Record<string, string>) => void;
  onSaved: (message: string) => void;
  onError: (message: string) => void;
  onBusy: (key: string | null) => void;
  autoKey: string;
  enabledKey: string;
  save: (policy: PublishingPolicy, enabled: boolean, autoPublish: boolean) => Promise<void>;
}) {
  const [enabled, setEnabled] = useState(policy.enabled);
  const [auto, setAuto] = useState(policy.auto_publish);

  return (
    <tr>
      <td>
        <span className="strong-link">{policy.category_name}</span>
        {!policy.configured ? <div className="muted small">پیش‌فرض: دستی + تأیید نهایی</div> : null}
      </td>
      <td>
        <label className="inline-between">
          <input
            type="checkbox"
            checked={enabled}
            disabled={readOnly}
            onChange={(event) => setEnabled(event.target.checked)}
            aria-label={`فعال بودن انتشار برای ${policy.category_name}`}
          />
        </label>
      </td>
      <td>
        <label className="inline-between">
          <input
            type="checkbox"
            checked={auto}
            disabled={readOnly}
            onChange={(event) => setAuto(event.target.checked)}
            aria-label={`انتشار خودکار برای ${policy.category_name}`}
          />
        </label>
      </td>
      <td>
        <input
          value={targets[policy.category_id] ?? policy.target_channel ?? ""}
          disabled={readOnly}
          onChange={(event) => setTargets({ ...targets, [policy.category_id]: event.target.value })}
          placeholder="@channel"
          dir="ltr"
          aria-label={`کانال مقصد ${policy.category_name}`}
        />
      </td>
      <td>
        {readOnly ? (
          <span className="muted small">فقط مشاهده</span>
        ) : (
          <button
            type="button"
            className="button button-small"
            disabled={busy}
            onClick={() => save(policy, enabled, auto)}
          >
            ذخیره
          </button>
        )}
      </td>
    </tr>
  );
}
