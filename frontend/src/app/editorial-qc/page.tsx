"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Play, Save, Search, ShieldCheck, Sparkles } from "lucide-react";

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
import { useToast } from "@/components/toast";
import { apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import {
  CHANNEL_LABELS,
  CHANNEL_ORDER,
  DECISION_LABELS,
  faDate,
  faNumber,
  labelOf,
  PUBLICATION_STATUS_LABELS,
  STATUS_LABELS,
  statusTone,
} from "@/lib/format";
import type { ContentItem, Cycle, Page, QualityCheck, QualitySummary } from "@/lib/types";
import { useResource } from "@/lib/use-api";

type QueueTab = "needs" | "approved" | "all";

const QUEUE_TABS: Array<{ key: QueueTab; label: string }> = [
  { key: "needs", label: "نیازمند بازبینی" },
  { key: "approved", label: "تأییدشده" },
  { key: "all", label: "همه" },
];

export default function EditorialQcPage() {
  const cycles = useResource<Page<Cycle>>("qc:cycles", () =>
    apiGet<Page<Cycle>>("/cycles", { limit: 30 }),
  );

  if (cycles.loading) return <LoadingBlock />;
  if (cycles.error) return <ErrorState message={cycles.error} retry={cycles.reload} />;

  const cycle = cycles.data?.items[0];
  if (!cycle) {
    return (
      <>
        <PageHeader title="بازبینی و کنترل کیفیت" subtitle="صف تصمیم‌های تحریریه و ارزیابی قطعی محتوا." />
        <Card>
          <EmptyState
            title="محتوایی برای بازبینی وجود ندارد"
            description="پس از تولید محتوا در یک چرخه، صف بازبینی اینجا پر می‌شود."
            action={<Link className="button" href="/cycles">مدیریت چرخه‌ها</Link>}
          />
        </Card>
      </>
    );
  }

  return <QcWorkspace cycles={cycles.data?.items ?? []} cycle={cycle} />;
}

function QcWorkspace({ cycles, cycle }: { cycles: Cycle[]; cycle: Cycle }) {
  const { can } = useAuth();
  const { push } = useToast();
  const [cycleId, setCycleId] = useState(cycle.id);
  const [queueTab, setQueueTab] = useState<QueueTab>("needs");
  const [channel, setChannel] = useState("");
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const items = useResource<Page<ContentItem>>(`qc:items:${cycleId}`, () =>
    apiGet<Page<ContentItem>>(`/cycles/${cycleId}/content/items`, { limit: 500 }),
  );
  const summary = useResource<QualitySummary>(`qc:summary:${cycleId}`, () =>
    apiGet<QualitySummary>(`/cycles/${cycleId}/quality`),
  );

  const filtered = useMemo(() => {
    const list = items.data?.items ?? [];
    const query = search.trim();
    return list.filter((item) => {
      if (channel && item.channel !== channel) return false;
      if (category && item.category_slug !== category) return false;
      if (query && !`${item.title ?? ""} ${item.topic_title}`.includes(query)) return false;
      if (queueTab === "approved") return item.status === "approved";
      if (queueTab === "needs") {
        return (
          item.status === "review" ||
          item.status === "generated" ||
          item.status === "failed" ||
          item.latest_quality?.status === "failed"
        );
      }
      return true;
    });
  }, [items.data, channel, category, search, queueTab]);

  const selected = items.data?.items.find((item) => item.id === selectedId) ?? null;

  async function startCycleQuality() {
    if (!can("content.manage")) return;
    setBusy(true);
    setActionError(null);
    try {
      await apiPost(`/cycles/${cycleId}/quality/start`);
      push({ title: "کنترل کیفیت چرخه در صف اجرا قرار گرفت", tone: "success" });
      summary.reload();
      items.reload();
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const total = items.data?.total ?? 0;
  const needs = (items.data?.items ?? []).filter(
    (item) =>
      item.status === "review" ||
      item.status === "generated" ||
      item.status === "failed" ||
      item.latest_quality?.status === "failed",
  ).length;

  return (
    <>
      <PageHeader
        eyebrow="بازبینی تحریریه"
        title="بازبینی و کنترل کیفیت"
        subtitle="صف تصمیم تحریریه، اجرای ارزیابی قطعی و درخواست اصلاح مستند."
        actions={
          <div className="header-actions">
            <label className="cycle-select">
              <span className="tiny muted">چرخه</span>
              <select value={cycleId} onChange={(event) => setCycleId(event.target.value)} aria-label="انتخاب چرخه">
                {cycles.map((item) => (
                  <option key={item.id} value={item.id}>
                    {faDate(item.created_at)} · {labelOf(STATUS_LABELS, item.status)}
                  </option>
                ))}
              </select>
            </label>
            {can("content.manage") ? (
              <button type="button" className="button" onClick={startCycleQuality} disabled={busy}>
                <Play size={15} aria-hidden="true" />
                {busy ? "در حال شروع…" : "اجرای کنترل کیفیت چرخه"}
              </button>
            ) : null}
          </div>
        }
      />

      {actionError ? (
        <InlineAlert tone="error" title="عملیات انجام نشد">
          {actionError}
        </InlineAlert>
      ) : null}

      <div className="stat-grid stat-grid-4">
        <StatCard label="کل خروجی‌ها" value={faNumber(total)} tone="sky" />
        <StatCard label="در صف بازبینی" value={faNumber(needs)} tone="amber" hint="شامل موارد ناموفق کیفیت" />
        <StatCard label="قبول کیفیت" value={faNumber(summary.data?.passed ?? 0)} tone="green" />
        <StatCard label="بررسی‌نشده" value={faNumber(summary.data?.not_checked ?? 0)} tone="red" />
      </div>

      <Card className="filter-card">
        <div className="filters">
          <label className="field">
            <span className="field-label">صف</span>
            <select value={queueTab} onChange={(event) => setQueueTab(event.target.value as QueueTab)}>
              {QUEUE_TABS.map((tab) => (
                <option key={tab.key} value={tab.key}>
                  {tab.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">کانال</span>
            <select value={channel} onChange={(event) => setChannel(event.target.value)}>
              <option value="">همه</option>
              {CHANNEL_ORDER.map((key) => (
                <option key={key} value={key}>
                  {CHANNEL_LABELS[key]}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">دسته</span>
            <select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="">همه</option>
              <option value="ai">هوش مصنوعی</option>
              <option value="academic">آکادمیک</option>
            </select>
          </label>
          <label className="field field-grow">
            <span className="field-label">جست‌وجو</span>
            <div className="input-with-button">
              <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="عنوان یا موضوع…" />
              <span className="icon-button" aria-hidden="true">
                <Search size={15} />
              </span>
            </div>
          </label>
        </div>
      </Card>

      <div className="grid-sidebar">
        <SectionCard
          title="صف بازبینی"
          description={`${faNumber(filtered.length)} مورد مطابق فیلتر`}
          action={
            <Link className="text-link" href={`/cycles/${cycleId}/quality`}>
              نمای کیفیت چرخه
            </Link>
          }
        >
          {items.loading ? <LoadingBlock label="در حال خواندن صف…" /> : null}
          {items.error ? <ErrorState message={items.error} retry={items.reload} /> : null}
          {!items.loading && filtered.length === 0 ? (
            <EmptyState
              title="صف خالی است"
              description="در این فیلتر موردی برای بازبینی وجود ندارد."
            />
          ) : null}
          {filtered.length > 0 ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>محتوا</th>
                    <th>کانال</th>
                    <th>وضعیت</th>
                    <th>کیفیت</th>
                    <th>به‌روزرسانی</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((item) => (
                    <tr key={item.id} className={item.id === selectedId ? "is-selected" : undefined}>
                      <td>
                        <button type="button" className="link-button text-start" onClick={() => setSelectedId(item.id)}>
                          {item.title || item.topic_title}
                        </button>
                        <p className="tiny muted clamp-1">{item.topic_title}</p>
                      </td>
                      <td>
                        <Badge tone="sky">{CHANNEL_LABELS[item.channel] ?? item.channel}</Badge>
                      </td>
                      <td>
                        <Badge tone={statusTone(item.status)}>{labelOf(STATUS_LABELS, item.status)}</Badge>
                      </td>
                      <td>
                        {item.latest_quality ? (
                          <Badge tone={statusTone(item.latest_quality.status)}>
                            {labelOf(STATUS_LABELS, item.latest_quality.status)}
                          </Badge>
                        ) : (
                          <span className="muted small">بررسی‌نشده</span>
                        )}
                      </td>
                      <td className="small">{faDate(item.updated_at)}</td>
                      <td>
                        <button type="button" className="button button-small button-ghost" onClick={() => setSelectedId(item.id)}>
                          بازبینی
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </SectionCard>

        {selected ? (
          <ReviewPanel
            key={selected.id}
            item={selected}
            canReview={can("content.approve")}
            canCheck={can("content.manage")}
            onChanged={() => {
              items.reload();
              summary.reload();
            }}
          />
        ) : (
          <SectionCard title="پنل بازبینی" description="یک مورد را از صف انتخاب کنید.">
            <EmptyState
              title="موردی انتخاب نشده"
              description="برای مشاهده متن، نتایج کیفیت و ثبت تصمیم، یک ردیف را باز کنید."
            />
          </SectionCard>
        )}
      </div>
    </>
  );
}

function ReviewPanel({
  item,
  canReview,
  canCheck,
  onChanged,
}: {
  item: ContentItem;
  canReview: boolean;
  canCheck: boolean;
  onChanged: () => void;
}) {
  const { user } = useAuth();
  const { push } = useToast();
  const [note, setNote] = useState("");
  const [distinctness, setDistinctness] = useState("");
  const [feedback, setFeedback] = useState("");
  const [selectedIssues, setSelectedIssues] = useState<string[]>([]);
  const [titleDraft, setTitleDraft] = useState(item.title ?? "");
  const [bodyDraft, setBodyDraft] = useState(item.body ?? "");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const detail = useResource<ContentItem>(`qc:item:${item.id}`, () =>
    apiGet<ContentItem>(`/content/items/${item.id}`),
  );
  const checks = useResource<QualityCheck[]>(`qc:checks:${item.id}`, () =>
    apiGet<QualityCheck[]>(`/content/items/${item.id}/quality-checks`),
  );

  const current = detail.data ?? item;
  const final = current.status === "approved" || current.status === "rejected";
  const reviewer = user?.username ?? "editor";
  const latestCheck = checks.data?.[0] ?? current.latest_quality ?? null;

  useEffect(() => {
    setTitleDraft(current.title ?? "");
    setBodyDraft(current.body ?? "");
  }, [current.id, current.title, current.body]);

  const issueOptions = useMemo(() => {
    if (!latestCheck) return [];
    return latestCheck.checks
      .filter((entry) => entry.status !== "passed")
      .map((entry) => ({
        id: entry.id,
        label: entry.label,
        detail: entry.details,
      }));
  }, [latestCheck]);

  const composedFeedback = useMemo(() => {
    const selected = issueOptions
      .filter((option) => selectedIssues.includes(option.id))
      .map((option) => `• ${option.label}${option.detail ? `: ${option.detail}` : ""}`);
    const free = feedback.trim();
    if (selected.length === 0) return free;
    return [`اصلاح موارد کنترل کیفیت:`, ...selected, free].filter(Boolean).join("\n");
  }, [issueOptions, selectedIssues, feedback]);

  function toggleIssue(id: string) {
    setSelectedIssues((current) =>
      current.includes(id) ? current.filter((entry) => entry !== id) : [...current, id],
    );
  }

  function useSuggestedCorrections() {
    const corrections = latestCheck?.suggested_corrections ?? [];
    if (corrections.length === 0) return;
    setFeedback((current) => {
      const prefix = current.trim() ? `${current.trim()}\n` : "";
      return `${prefix}${corrections.map((item) => `• ${item}`).join("\n")}`;
    });
  }

  async function act(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError(null);
    try {
      await action();
      push({ title: success, tone: "success" });
      detail.reload();
      checks.reload();
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function runCheck() {
    await act(() => apiPost<QualityCheck>(`/content/items/${item.id}/quality-check`), "کنترل کیفیت اجرا شد");
  }

  async function review(decision: "approved" | "rejected" | "changes_requested") {
    await act(
      () =>
        apiPost<ContentItem>(`/content/items/${item.id}/review`, {
          reviewer_id: reviewer,
          decision,
          review_note: note.trim() || null,
          distinctness_note: distinctness.trim() || null,
        }),
      `تصمیم «${DECISION_LABELS[decision] ?? decision}» ثبت شد`,
    );
  }

  async function requestRevision() {
    if (!composedFeedback.trim()) {
      setError("متن بازخورد اصلاح الزامی است: یک یا چند مورد را انتخاب کنید یا توضیح بنویسید.");
      return;
    }
    await act(
      () =>
        apiPost<ContentItem>(`/content/items/${item.id}/revisions`, {
          reviewer_id: reviewer,
          feedback: composedFeedback.trim(),
        }),
      "درخواست اصلاح ثبت شد",
    );
    setFeedback("");
    setSelectedIssues([]);
  }

  async function saveManualEdit() {
    if (!titleDraft.trim() || !bodyDraft.trim()) {
      setError("عنوان و متن نباید خالی باشند.");
      return;
    }
    setEditing(true);
    await act(
      () =>
        apiPatch<ContentItem>(`/content/items/${item.id}`, {
          title: titleDraft.trim(),
          body: bodyDraft,
        }),
      "ویرایش دستی ذخیره شد و محتوا برای بازبینی دوباره به‌روزرسانی شد",
    );
    setEditing(false);
  }

  return (
    <SectionCard
      title={current.title || current.topic_title}
      description={`${current.category_name} · ${CHANNEL_LABELS[current.channel] ?? current.channel}`}
      action={
        <Link className="button button-ghost button-small" href={`/cycles/${current.discovery_cycle_id}/content/${current.id}`}>
          صفحه کامل
        </Link>
      }
    >
      {error ? (
        <InlineAlert tone="error" title="عملیات انجام نشد">
          {error}
        </InlineAlert>
      ) : null}

      <div className="header-actions">
        <Badge tone={statusTone(current.status)}>{labelOf(STATUS_LABELS, current.status)}</Badge>
        <span className="muted small">{faDate(current.updated_at)}</span>
        <span className="muted small">نسخه {faNumber(current.revision_count)}</span>
        {current.publication_status ? (
          <span className="muted small">انتشار: {labelOf(PUBLICATION_STATUS_LABELS, current.publication_status)}</span>
        ) : null}
      </div>

      {current.error_message ? (
        <InlineAlert tone="error" title="خطای تولید">
          {current.error_message}
        </InlineAlert>
      ) : null}

      {canCheck && !final ? (
        <div className="stack">
          <div className="inline-between">
            <h3>ویرایش دستی متن</h3>
            <button
              type="button"
              className="button button-ghost button-small"
              onClick={() => {
                setTitleDraft(current.title ?? "");
                setBodyDraft(current.body ?? "");
              }}
              disabled={busy}
            >
              بازگرداندن متن فعلی
            </button>
          </div>
          <Field label="عنوان" hint="پس از ذخیره، وضعیت محتوا «تولیدشده» می‌شود و باید دوباره بازبینی شود.">
            <input
              value={titleDraft}
              onChange={(event) => setTitleDraft(event.target.value)}
              maxLength={500}
            />
          </Field>
          <Field label="متن کامل">
            <textarea
              value={bodyDraft}
              onChange={(event) => setBodyDraft(event.target.value)}
              rows={16}
              className="review-editor"
            />
          </Field>
          <div className="button-row">
            <button
              type="button"
              className="button"
              onClick={saveManualEdit}
              disabled={busy || editing || !titleDraft.trim() || !bodyDraft.trim()}
            >
              <Save size={15} aria-hidden="true" />
              {editing ? "در حال ذخیره…" : "ذخیره ویرایش دستی"}
            </button>
            <span className="tiny muted">
              ویرایش دستی نسخه فعلی را جایگزین می‌کند؛ تاریخچه اصلاح‌ها حفظ نمی‌شود.
            </span>
          </div>
        </div>
      ) : (
        <div className="prose-block review-body">
          <p>{current.body ? `${current.body.slice(0, 1200)}${current.body.length > 1200 ? "…" : ""}` : "متنی تولید نشده است."}</p>
        </div>
      )}

      <div className="inline-between">
        <h3>نتایج کنترل کیفیت</h3>
        {canCheck ? (
          <button type="button" className="button button-ghost button-small" onClick={runCheck} disabled={busy}>
            <ShieldCheck size={15} aria-hidden="true" />
            اجرای ارزیابی
          </button>
        ) : null}
      </div>

      {checks.loading ? <LoadingBlock label="در حال خواندن نتایج…" /> : null}
      {checks.error ? (
        <InlineAlert tone="warning" title="نتایج کیفیت در دسترس نیست">
          {checks.error}
        </InlineAlert>
      ) : null}
      {(checks.data ?? []).length === 0 ? (
        <p className="muted small">هنوز ارزیابی کیفیتی برای این مورد ثبت نشده است.</p>
      ) : (
        <div className="stack">
          {checks.data?.slice(0, 3).map((check) => (
            <div key={check.id} className="detail-panel">
              <div className="inline-between">
                <Badge tone={statusTone(check.status)}>{labelOf(STATUS_LABELS, check.status)}</Badge>
                <span className="muted small">{faDate(check.created_at)}</span>
              </div>
              {check.explanation ? <p className="small">{check.explanation}</p> : null}
              {check.checks.length > 0 ? (
                <ul className="check-list">
                  {check.checks.map((entry) => (
                    <li key={entry.id}>
                      <span className={`check-dot ${entry.status === "passed" ? "is-ok" : "is-bad"}`} aria-hidden="true" />
                      <div>
                        <strong className="small">{entry.label}</strong>
                        {entry.details ? <p className="tiny muted">{entry.details}</p> : null}
                      </div>
                    </li>
                  ))}
                </ul>
              ) : null}
              {check.suggested_corrections.length > 0 ? (
                <div className="correction-box">
                  <h4>اصلاحات پیشنهادی</h4>
                  <ul>
                    {check.suggested_corrections.map((correction) => (
                      <li key={correction}>{correction}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ))}
        </div>
      )}

      {canReview && !final ? (
        <div className="stack">
          <Field label="یادداشت بازبینی" hint="اختیاری؛ همراه تصمیم ذخیره می‌شود.">
            <textarea value={note} onChange={(event) => setNote(event.target.value)} rows={3} maxLength={4000} />
          </Field>
          <Field
            label="یادداشت تمایز"
            hint="در صورت تشابه موضوعی با محتوای قبلی، تفاوت این نسخه را توضیح دهید."
          >
            <textarea
              value={distinctness}
              onChange={(event) => setDistinctness(event.target.value)}
              rows={2}
              maxLength={2000}
            />
          </Field>
          <div className="button-row">
            <button type="button" className="button button-success" onClick={() => review("approved")} disabled={busy}>
              تأیید نهایی
            </button>
            <button type="button" className="button button-warning" onClick={() => review("changes_requested")} disabled={busy}>
              درخواست اصلاح
            </button>
            <button type="button" className="button button-danger" onClick={() => review("rejected")} disabled={busy}>
              رد محتوا
            </button>
          </div>

          <div className="detail-panel">
            <div className="inline-between">
              <h3>درخواست اصلاح هدفمند</h3>
              {latestCheck?.suggested_corrections.length ? (
                <button type="button" className="link-button small" onClick={useSuggestedCorrections} disabled={busy}>
                  <Sparkles size={13} aria-hidden="true" /> افزودن اصلاحات پیشنهادی
                </button>
              ) : null}
            </div>
            <p className="tiny muted">
              موارد ناموفق کنترل کیفیت را انتخاب کنید؛ بازخورد به‌صورت خودکار ساخته می‌شود و به بازتولید
              هدایت می‌شود.
            </p>
            {issueOptions.length === 0 ? (
              <p className="muted small">مورد ناموفقی در آخرین ارزیابی ثبت نشده است.</p>
            ) : (
              <ul className="issue-checklist">
                {issueOptions.map((option) => (
                  <li key={option.id}>
                    <label>
                      <input
                        type="checkbox"
                        checked={selectedIssues.includes(option.id)}
                        onChange={() => toggleIssue(option.id)}
                      />
                      <span>
                        <strong className="small">{option.label}</strong>
                        {option.detail ? <span className="tiny muted"> — {option.detail}</span> : null}
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
            <Field label="توضیح تکمیلی (اختیاری)" hint="در صورت نیاز، بازخورد دستی به موارد انتخابی اضافه می‌شود.">
              <textarea value={feedback} onChange={(event) => setFeedback(event.target.value)} rows={3} maxLength={4000} />
            </Field>
            {composedFeedback ? (
              <div className="correction-box">
                <h4>بازخورد نهایی</h4>
                <pre className="feedback-preview">{composedFeedback}</pre>
              </div>
            ) : null}
            <div className="button-row">
              <button
                type="button"
                className="button button-ghost"
                onClick={requestRevision}
                disabled={busy || !composedFeedback.trim()}
              >
                ثبت درخواست اصلاح و بازتولید
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {final ? (
        <InlineAlert tone={current.status === "approved" ? "success" : "warning"} title="تصمیم نهایی ثبت شده">
          این محتوا وضعیت «{labelOf(STATUS_LABELS, current.status)}» دارد و بازبینی مجدد روی آن ممکن نیست.
        </InlineAlert>
      ) : null}
    </SectionCard>
  );
}
