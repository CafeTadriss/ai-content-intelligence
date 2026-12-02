"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, InlineAlert, LoadingBlock, PageHeader, ProgressBar, SectionCard } from "@/components/ui";
import { OriginBadge, topicOrigin } from "@/components/origin-badge";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { faNumber, faPercent, labelOf, LONG_FORM_LABELS, STATUS_LABELS, statusTone, CATEGORY_LABELS } from "@/lib/format";
import type { ApprovalStatus, ApprovalSubmitResponse, ApprovalValidation, Page, Topic } from "@/lib/types";
import { useResource } from "@/lib/use-api";

interface DecisionInput {
  topic_id: string;
  decision: "approved" | "rejected";
  review_note?: string;
}

export default function ApprovalsPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const topics = useResource<Page<Topic>>(`approval-topics:${cycleId}`, () =>
    apiGet<Page<Topic>>(`/cycles/${cycleId}/topics`, { limit: 500 }),
  );
  const status = useResource<ApprovalStatus>(`approval-status:${cycleId}`, () =>
    apiGet<ApprovalStatus>(`/cycles/${cycleId}/approvals`),
  );

  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [initialized, setInitialized] = useState(false);
  const [reviewer, setReviewer] = useState("editor");
  const [search, setSearch] = useState("");
  const [validation, setValidation] = useState<ApprovalValidation | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!status.data || initialized) return;
    setSelected(new Set(status.data.approvals.filter((item) => item.decision === "approved").map((item) => item.topic_id)));
    setInitialized(true);
  }, [status.data, initialized]);

  const topicById = useMemo(() => {
    const map = new Map<string, Topic>();
    for (const topic of topics.data?.items ?? []) map.set(topic.id, topic);
    return map;
  }, [topics.data]);

  const visibleTopics = useMemo(() => {
    const query = search.trim().toLowerCase();
    return (topics.data?.items ?? []).filter((topic) => !query || topic.title.toLowerCase().includes(query));
  }, [topics.data, search]);

  const categoryNames = useMemo(() => {
    const map = new Map<string, string>();
    for (const topic of topics.data?.items ?? []) {
      if (!map.has(topic.category_slug)) {
        map.set(topic.category_slug, CATEGORY_LABELS[topic.category_slug] ?? topic.category_name);
      }
    }
    return map;
  }, [topics.data]);

  // Targets can name a category that has no discovered topic yet, so fall back
  // to the shared Persian labels before ever showing a raw slug.
  const categoryLabel = (slug: string) => categoryNames.get(slug) ?? CATEGORY_LABELS[slug] ?? slug;

  const required = status.data?.required ?? {};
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
    new Set([...requiredSlugs, ...visibleTopics.map((topic) => topic.category_slug)]),
  );
  // Targets are editorial goals, not hard gates: the backend accepts any
  // non-empty batch. The UI only requires at least one approved topic.
  const isValid = selected.size > 0;

  function toggle(topic: Topic) {
    setValidation(null);
    setNotice(null);
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(topic.id)) next.delete(topic.id);
      else next.add(topic.id);
      return next;
    });
  }

  function buildDecisions(): DecisionInput[] {
    const decisions: DecisionInput[] = [...selected].map((topicId) => ({
      topic_id: topicId,
      decision: "approved",
    }));
    const previouslyApproved = new Set(
      status.data?.approvals.filter((item) => item.decision === "approved").map((item) => item.topic_id) ?? [],
    );
    for (const topicId of previouslyApproved) {
      if (!selected.has(topicId)) {
        decisions.push({ topic_id: topicId, decision: "rejected", review_note: "حذف از فهرست تأیید در این بازبینی." });
      }
    }
    return decisions;
  }

  async function validateSelection() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await apiPost<ApprovalValidation>(`/cycles/${cycleId}/approvals/validate`, {
        reviewer_id: reviewer.trim() || "editor",
        decisions: buildDecisions(),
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
      const result = await apiPost<ApprovalSubmitResponse>(`/cycles/${cycleId}/approvals`, {
        reviewer_id: reviewer.trim() || "editor",
        decisions: buildDecisions(),
      });
      if (result.advanced) {
        setNotice(
          "تصمیم‌های تأیید ثبت شد و پژوهش به‌صورت خودکار آغاز شد. می‌توانید در صفحه پژوهش پیشرفت را ببینید.",
        );
      } else {
        setNotice("تصمیم‌های تأیید ثبت شد. اکنون می‌توانید انتخاب ریلز و بلندمدت را انجام دهید.");
      }
      status.reload();
      topics.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="تأیید موضوعات"
        subtitle={
          requiredTotal > 0
            ? `هدف تأیید هر دسته: ${requiredSlugs
                .map((slug) => `${categoryLabel(slug)} ${faNumber(required[slug] ?? 0)}`)
                .join(" · ")}. اهداف راهنمای تحریریه‌اند؛ حداقل یک موضوع برای ثبت لازم است.`
            : "تعداد هدف تأیید از تنظیمات خوانده می‌شود."
        }
        actions={
          <Link className="button button-ghost" href={`/cycles/${cycleId}/topics`}>
            مشاهده همه موضوعات
          </Link>
        }
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="ثبت شد">{notice}</InlineAlert> : null}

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
          <Field label="شناسه بازبین">
            <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} />
          </Field>
          <button type="button" className="button button-ghost" onClick={validateSelection} disabled={busy}>
            اعتبارسنجی
          </button>
          <button type="button" className="button" onClick={submitSelection} disabled={busy || !isValid}>
            ثبت تأیید نهایی
          </button>
        </div>
      </div>

      {validation ? (
        <InlineAlert tone={validation.valid ? "success" : "warning"} title={validation.valid ? "توزیع معتبر است" : "توزیع معتبر نیست"}>
          <p>
            تأییدشده:{" "}
            {Object.entries(validation.approved)
              .map(([slug, count]) => `${categoryLabel(slug)} ${faNumber(count)}`)
              .join(" · ") || "—"}
          </p>
          {validation.errors.length > 0 ? (
            <ul>{validation.errors.map((item) => <li key={item}>{item}</li>)}</ul>
          ) : null}
          {validation.warnings.length > 0 ? (
            <ul>{validation.warnings.map((item) => <li key={item}>{item}</li>)}</ul>
          ) : null}
        </InlineAlert>
      ) : null}

      <Card className="filter-card">
        <div className="filters">
          <label className="field field-grow">
            <span className="field-label">جست‌وجوی موضوع</span>
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="عنوان موضوع…" />
          </label>
          <div className="filter-note">
            <span className="muted small">انتخاب‌شده‌ها با رنگ سبز مشخص می‌شوند.</span>
            {requiredTotal > 0 ? (
              <ProgressBar current={selected.size} total={requiredTotal} tone={isValid ? "green" : "amber"} />
            ) : (
              <span className="muted small">هدف تأیید در تنظیمات نویسنده ثبت نشده است.</span>
            )}
          </div>
        </div>
      </Card>

      {topics.loading || status.loading ? <LoadingBlock label="در حال خواندن موضوعات…" /> : null}
      {topics.error ? <ErrorState message={topics.error} retry={topics.reload} /> : null}

      {!topics.loading && (topics.data?.items.length ?? 0) === 0 ? (
        <EmptyState
          title="موضوعی برای تأیید وجود ندارد"
          description="ابتدا کشف موضوع را اجرا کنید تا کاندیدها ساخته شوند."
          action={<Link className="button" href={`/cycles/${cycleId}/discovery`}>رفتن به کشف موضوع</Link>}
        />
      ) : null}

      {topics.data && topics.data.items.length > 0 ? (
        <div className="approval-columns">
          {visibleSlugs.map((slug, index) => {
            const slugTopics = visibleTopics.filter((topic) => topic.category_slug === slug);
            return (
              <ApprovalColumn
                key={slug}
                title={categoryLabel(slug)}
                description={`${faNumber(required[slug] ?? 0)} موضوع هدف`}
                topics={slugTopics}
                selected={selected}
                onToggle={toggle}
                tone={index % 2 === 0 ? "violet" : "green"}
                required={required[slug] ?? 0}
              />
            );
          })}
        </div>
      ) : null}
    </>
  );
}

function ApprovalColumn({
  title,
  description,
  topics,
  selected,
  onToggle,
  tone,
  required,
}: {
  title: string;
  description: string;
  topics: Topic[];
  selected: Set<string>;
  onToggle: (topic: Topic) => void;
  tone: "violet" | "green";
  required: number;
}) {
  const selectedCount = topics.filter((topic) => selected.has(topic.id)).length;
  return (
    <SectionCard
      title={`${title} (${faNumber(selectedCount)})`}
      description={description}
      action={<Badge tone={tone}>{faNumber(topics.length)} کاندید</Badge>}
    >
      {topics.length === 0 ? <p className="muted small">کاندیدی در این فیلتر وجود ندارد.</p> : null}
      <div className="approval-list">
        {topics.map((topic) => {
          const active = selected.has(topic.id);
          return (
            <label key={topic.id} className={active ? "approval-item is-selected" : "approval-item"}>
              <input type="checkbox" checked={active} onChange={() => onToggle(topic)} />
              <span className="approval-body">
                <span className="approval-title">{topic.title}</span>
                <span className="approval-meta">
                  <span className="mono">امتیاز {faNumber(topic.overall_score.toFixed(1))}</span>
                  <span>بلندمدت: {labelOf(LONG_FORM_LABELS, topic.long_form_suitability)}</span>
                  <OriginBadge provider={topicOrigin(topic)} />
                  <Link
                    href={`/cycles/${topic.discovery_cycle_id}/topics/${topic.id}`}
                    className="text-link"
                    onClick={(event) => event.stopPropagation()}
                  >
                    جزئیات و منابع
                  </Link>
                </span>
                <span className="muted small clamp-2">{topic.recommendation_reason ?? "—"}</span>
              </span>
              <Badge tone={statusTone(topic.status)}>{labelOf(STATUS_LABELS, topic.status)}</Badge>
            </label>
          );
        })}
      </div>
      <div className="approval-foot">
        {required > 0 ? (
          <ProgressBar current={selectedCount} total={required} tone={selectedCount === required ? "green" : "amber"} />
        ) : (
          <span className="muted small">هدف این دسته تنظیم نشده است.</span>
        )}
        <span className="muted small">
          {required > 0 ? `${faPercent(selectedCount, required)} از هدف تأیید` : "بدون هدف تعیین‌شده"}
        </span>
      </div>
    </SectionCard>
  );
}
