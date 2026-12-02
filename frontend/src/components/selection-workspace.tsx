"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, InlineAlert, LoadingBlock, PageHeader, ProgressBar, SectionCard } from "@/components/ui";
import { apiGet, apiPost, apiPut, errorMessage } from "@/lib/api";
import { faNumber, faPercent, labelOf, LONG_FORM_LABELS, STATUS_LABELS, statusTone, CATEGORY_LABELS } from "@/lib/format";
import type { Page, Selection, SelectionValidation, Topic } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export function SelectionWorkspace({
  cycleId,
  selectionType,
  title,
  subtitle,
  noticeText,
  otherHref,
  otherLabel,
}: {
  cycleId: string;
  selectionType: "reels" | "long_form";
  title: string;
  subtitle: string;
  noticeText: string;
  otherHref: string;
  otherLabel: string;
}) {
  const topics = useResource<Page<Topic>>(`selection-topics:${cycleId}`, () =>
    apiGet<Page<Topic>>(`/cycles/${cycleId}/topics`, { status: "approved", limit: 500 }),
  );
  const selection = useResource<Selection>(`selection:${cycleId}:${selectionType}`, () =>
    apiGet<Selection>(`/cycles/${cycleId}/selections/${selectionType}`),
  );

  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [initialized, setInitialized] = useState(false);
  const [reviewer, setReviewer] = useState("editor");
  const [validation, setValidation] = useState<SelectionValidation | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!selection.data || initialized) return;
    setSelected(new Set(selection.data.topics.map((topic) => topic.id)));
    setInitialized(true);
  }, [selection.data, initialized]);

  const topicById = useMemo(() => {
    const map = new Map<string, Topic>();
    for (const topic of topics.data?.items ?? []) map.set(topic.id, topic);
    return map;
  }, [topics.data]);

  const categoryNames = useMemo(() => {
    const map = new Map<string, string>();
    for (const topic of topics.data?.items ?? []) {
      if (!map.has(topic.category_slug)) {
        map.set(topic.category_slug, CATEGORY_LABELS[topic.category_slug] ?? topic.category_name);
      }
    }
    return map;
  }, [topics.data]);

  const categoryLabel = (slug: string) => categoryNames.get(slug) ?? CATEGORY_LABELS[slug] ?? slug;

  const required = selection.data?.required ?? {};
  const requiredSlugs = Object.keys(required);
  const requiredTotal = Object.values(required).reduce((sum, value) => sum + value, 0);
  const selectedCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const id of selected) {
      const slug = topicById.get(id)?.category_slug;
      if (slug) counts[slug] = (counts[slug] ?? 0) + 1;
    }
    return counts;
  }, [selected, topicById]);
  const visibleSlugs = Array.from(
    new Set([...requiredSlugs, ...(topics.data?.items ?? []).map((topic) => topic.category_slug)]),
  );
  // Targets are editorial goals, not hard gates: any non-empty batch can be
  // submitted and the backend returns warnings for target mismatches.
  const isComplete = selected.size > 0;
  const locked = Boolean(selection.data?.submitted);

  function toggle(topic: Topic) {
    if (locked) return;
    setValidation(null);
    setNotice(null);
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(topic.id)) next.delete(topic.id);
      else {
        const categoryCount = [...next].filter((id) => topicById.get(id)?.category_slug === topic.category_slug).length;
        const categoryLimit = required[topic.category_slug] ?? 0;
        if (categoryLimit > 0 && categoryCount >= categoryLimit) return current;
        next.add(topic.id);
      }
      return next;
    });
  }

  async function saveDraft() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPut<Selection>(`/cycles/${cycleId}/selections/${selectionType}`, { topic_ids: [...selected] });
      setNotice("پیش‌نویس ذخیره شد.");
      selection.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function validateSelection() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await apiPost<SelectionValidation>(`/cycles/${cycleId}/selections/${selectionType}/validate`, {
        topic_ids: [...selected],
      });
      setValidation(result);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function submitSelection() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPost<Selection>(`/cycles/${cycleId}/selections/${selectionType}/submit`, {
        reviewer_id: reviewer.trim() || "editor",
        topic_ids: [...selected],
      });
      setNotice("انتخاب نهایی ثبت شد و برای تولید محتوا قفل شد.");
      selection.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title={title}
        subtitle={subtitle}
        actions={
          <div className="header-actions">
            <Badge tone={locked ? "green" : "amber"}>{locked ? "ثبت‌شده" : "پیش‌نویس"}</Badge>
            <Link className="button button-ghost" href={otherHref}>
              {otherLabel}
            </Link>
          </div>
        }
      />

      <InlineAlert tone="info" title="قاعده انتخاب">
        {noticeText}
      </InlineAlert>

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}
      {validation ? (
        <InlineAlert tone={validation.valid ? "success" : "warning"} title={validation.valid ? "انتخاب معتبر است" : "انتخاب معتبر نیست"}>
          <p>
            انتخاب‌شده:{" "}
            {Object.entries(validation.selected)
              .map(([slug, count]) => `${categoryLabel(slug)} ${faNumber(count)}`)
              .join(" · ") || "—"}
          </p>
          {validation.errors.length > 0 ? <ul>{validation.errors.map((item) => <li key={item}>{item}</li>)}</ul> : null}
          {validation.warnings.length > 0 ? <ul>{validation.warnings.map((item) => <li key={item}>{item}</li>)}</ul> : null}
        </InlineAlert>
      ) : null}

      <div className="approval-bar">
        <div className="approval-counts">
          {requiredSlugs.map((slug) => {
            const done = (selectedCounts[slug] ?? 0) >= (required[slug] ?? 0) && (required[slug] ?? 0) > 0;
            return (
              <div className={done ? "approval-count is-done" : "approval-count"} key={slug}>
                <span>{categoryLabel(slug)}</span>
                <strong>
                  {faNumber(selectedCounts[slug] ?? 0)} / {faNumber(required[slug] ?? 0)}
                </strong>
              </div>
            );
          })}
          <div className="approval-count">
            <span>مجموع</span>
            <strong>{faNumber(selected.size)} / {faNumber(requiredTotal)}</strong>
          </div>
        </div>
        <div className="approval-actions">
          <Field label="شناسه ثبت‌کننده">
            <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} />
          </Field>
          <button type="button" className="button button-ghost" onClick={saveDraft} disabled={busy || locked}>
            ذخیره پیش‌نویس
          </button>
          <button type="button" className="button button-ghost" onClick={validateSelection} disabled={busy}>
            اعتبارسنجی
          </button>
          <button type="button" className="button" onClick={submitSelection} disabled={busy || locked || !isComplete}>
            ثبت نهایی
          </button>
        </div>
      </div>

      {topics.loading || selection.loading ? <LoadingBlock label="در حال خواندن موضوعات تأییدشده…" /> : null}
      {topics.error ? <ErrorState message={topics.error} retry={topics.reload} /> : null}

      {!topics.loading && (topics.data?.items.length ?? 0) === 0 ? (
        <EmptyState
          title="موضوع تأییدشده‌ای وجود ندارد"
          description="ابتدا موضوعات را در صفحه تأیید نهایی کنید تا انتخاب‌ها فعال شوند."
          action={<Link className="button" href={`/cycles/${cycleId}/approvals`}>رفتن به تأیید موضوعات</Link>}
        />
      ) : null}

      {topics.data && topics.data.items.length > 0 ? (
        <div className="approval-columns">
          {visibleSlugs.map((slug, index) => (
            <SelectionColumn
              key={slug}
              title={categoryLabel(slug)}
              topics={(topics.data?.items ?? []).filter((topic) => topic.category_slug === slug)}
              selected={selected}
              onToggle={toggle}
              disabled={locked}
              tone={index % 2 === 0 ? "violet" : "green"}
              required={required[slug] ?? 0}
            />
          ))}
        </div>
      ) : null}

      <SectionCard title="وضعیت انتخاب" description="پس از ثبت نهایی، انتخاب برای تولید Blog/YouTube قفل می‌شود.">
        <div className="selection-status">
          <div>
            <span className="muted small">وضعیت ثبت</span>
            <Badge tone={locked ? "green" : "neutral"}>{locked ? "ثبت‌شده" : "قابل ویرایش"}</Badge>
          </div>
          <div>
            <span className="muted small">پیشرفت</span>
            {requiredTotal > 0 ? (
              <ProgressBar current={selected.size} total={requiredTotal} tone={isComplete ? "green" : "amber"} />
            ) : (
              <span className="muted small">هدف انتخاب در تنظیمات نویسنده ثبت نشده است.</span>
            )}
          </div>
          <div>
            <span className="muted small">درصد تکمیل</span>
            <strong>{requiredTotal > 0 ? faPercent(selected.size, requiredTotal) : "تنظیم نشده"}</strong>
          </div>
        </div>
      </SectionCard>
    </>
  );
}

function SelectionColumn({
  title,
  topics,
  selected,
  onToggle,
  disabled,
  tone,
  required,
}: {
  title: string;
  topics: Topic[];
  selected: Set<string>;
  onToggle: (topic: Topic) => void;
  disabled: boolean;
  tone: "violet" | "green";
  required: number;
}) {
  const count = topics.filter((topic) => selected.has(topic.id)).length;
  return (
    <SectionCard
      title={`${title} (${faNumber(count)})`}
      description={`تا ${faNumber(required)} موضوع`}
      action={<Badge tone={tone}>{faNumber(topics.length)} گزینه</Badge>}
    >
      <div className="approval-list">
        {topics.map((topic) => {
          const active = selected.has(topic.id);
          return (
            <label key={topic.id} className={`${active ? "approval-item is-selected" : "approval-item"} ${disabled ? "is-disabled" : ""}`}>
              <input type="checkbox" checked={active} onChange={() => onToggle(topic)} disabled={disabled} />
              <span className="approval-body">
                <span className="approval-title">{topic.title}</span>
                <span className="approval-meta">
                  <span className="mono">امتیاز {faNumber(topic.overall_score.toFixed(1))}</span>
                  <span>بلندمدت: {labelOf(LONG_FORM_LABELS, topic.long_form_suitability)}</span>
                </span>
              </span>
              <Badge tone={statusTone(topic.status)}>{labelOf(STATUS_LABELS, topic.status)}</Badge>
            </label>
          );
        })}
      </div>
      <div className="approval-foot">
        {required > 0 ? (
          <ProgressBar current={count} total={required} tone={count === required ? "green" : "amber"} />
        ) : (
          <span className="muted small">هدف این دسته تنظیم نشده است.</span>
        )}
      </div>
    </SectionCard>
  );
}
