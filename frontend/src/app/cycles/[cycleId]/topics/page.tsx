"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  Layers,
  Search,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";

import { OriginBadge, topicOrigin } from "@/components/origin-badge";
import { channelsLabel, TopicDecisionButtons } from "@/components/topic-decisions";
import {
  Badge,
  EmptyState,
  ErrorState,
  LoadingBlock,
  PageHeader,
  ProgressBar,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiGet } from "@/lib/api";
import { CATEGORY_LABELS, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { Page, Topic } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const STATUS_OPTIONS = [
  ["", "همه وضعیت‌ها"],
  ["discovered", "کشف‌شده"],
  ["scored", "امتیازدهی‌شده"],
  ["pending_approval", "در انتظار تأیید"],
  ["approved", "تأییدشده"],
  ["rejected", "ردشده"],
  ["needs_review", "نیازمند بازبینی"],
  ["deferred", "به تعویق افتاده"],
] as const;

const LONG_FORM_OPTIONS = [
  ["", "همه موضوعات"],
  ["high", "مناسب بلندمدت"],
  ["medium", "تا حدی مناسب"],
  ["low", "نامناسب بلندمدت"],
] as const;

const SCORE_LABELS: Record<string, string> = {
  trend: "روند و تازگی",
  relevance: "ارتباط با مخاطب",
  educational: "ارزش آموزشی",
  audience: "جذابیت مخاطب",
  course: "پیوند با دوره",
};

export default function TopicsPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [longForm, setLongForm] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");

  const topics = useResource<Page<Topic>>(
    `topics:${cycleId}:${status}:${search}`,
    () =>
      apiGet<Page<Topic>>(`/cycles/${cycleId}/topics`, {
        status: status || undefined,
        search: search || undefined,
        limit: 500,
      }),
  );

  const items = topics.data?.items ?? [];
  const categories = useMemo(
    () =>
      Array.from(
        new Map(
          items.map((topic) => [
            topic.category_slug,
            CATEGORY_LABELS[topic.category_slug] ?? topic.category_name,
          ]),
        ).entries(),
      ),
    [items],
  );

  const filtered = useMemo(
    () =>
      items.filter((topic) => {
        if (category && topic.category_slug !== category) return false;
        if (longForm && topic.long_form_suitability !== longForm) return false;
        if (minScore > 0 && topic.overall_score < minScore) return false;
        return true;
      }),
    [items, category, longForm, minScore],
  );

  const summary = useMemo(
    () => ({
      total: items.length,
      approved: items.filter((topic) => topic.status === "approved").length,
      pending: items.filter((topic) =>
        ["discovered", "scored", "pending_approval", "needs_review"].includes(topic.status),
      ).length,
      longForm: items.filter((topic) => topic.long_form_suitability === "high").length,
    }),
    [items],
  );

  return (
    <>
      <PageHeader
        eyebrow="موضوعات کشف‌شده"
        title="موضوعات کشف‌شده"
        subtitle="امتیاز تفصیلی، دلیل پیشنهاد، مناسب‌بودن برای محتوای بلند و منابع هر کاندید — همه از داده ذخیره‌شده."
        actions={
          <div className="header-actions">
            <Link className="button button-ghost button-small" href={`/cycles/${cycleId}/opportunities`}>
              فرصت‌های محتوا
            </Link>
            <Link className="button button-small" href={`/cycles/${cycleId}/approvals`}>
              تأیید موضوعات
              <ArrowLeft size={14} aria-hidden="true" />
            </Link>
          </div>
        }
      />

      <div className="stat-grid stat-grid-4">
        <StatCard label="کل موضوعات" value={summary.total} hint="کشف‌شده در این چرخه" tone="sky" />
        <StatCard label="تأییدشده" value={summary.approved} hint="آماده پژوهش" tone="green" />
        <StatCard label="در انتظار تصمیم" value={summary.pending} hint="نیازمند بازبینی انسانی" tone={summary.pending > 0 ? "amber" : "neutral"} />
        <StatCard label="مناسب بلندمدت" value={summary.longForm} hint="قابل استفاده برای بلاگ و یوتیوب" tone="violet" />
      </div>

      <SectionCard title="فیلترها" description="فیلترها روی همان فهرست واقعی چرخه اعمال می‌شوند.">
        <div className="filters">
          <label className="field">
            <span className="field-label">دسته</span>
            <select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="">همه دسته‌ها</option>
              {categories.map(([slug, name]) => (
                <option key={slug} value={slug}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">وضعیت</span>
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              {STATUS_OPTIONS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">مناسب بلندمدت</span>
            <select value={longForm} onChange={(event) => setLongForm(event.target.value)}>
              {LONG_FORM_OPTIONS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">حداقل امتیاز</span>
            <input
              type="number"
              min={0}
              max={100}
              value={minScore}
              onChange={(event) => setMinScore(Number(event.target.value))}
            />
          </label>
          <label className="field field-grow">
            <span className="field-label">جست‌وجو</span>
            <div className="input-with-button">
              <input
                value={searchDraft}
                onChange={(event) => setSearchDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") setSearch(searchDraft.trim());
                }}
                placeholder="بخشی از عنوان موضوع"
              />
              <button type="button" className="button button-small" onClick={() => setSearch(searchDraft.trim())}>
                <Search size={14} aria-hidden="true" />
                جست‌وجو
              </button>
            </div>
          </label>
          <button
            type="button"
            className="button button-ghost button-small"
            onClick={() => {
              setCategory("");
              setStatus("");
              setLongForm("");
              setMinScore(0);
              setSearchDraft("");
              setSearch("");
            }}
          >
            پاک‌کردن
          </button>
        </div>
      </SectionCard>

      {topics.loading && !topics.data ? <LoadingBlock label="در حال خواندن موضوعات…" /> : null}
      {topics.error ? <ErrorState message={topics.error} retry={topics.reload} /> : null}
      {topics.data && items.length === 0 ? (
        <EmptyState
          title="موضوعی کشف نشده است"
          description="ابتدا منابع را وارد کنید و کشف موضوع را اجرا کنید."
          action={
            <Link className="button button-ghost" href={`/cycles/${cycleId}/discovery`}>
              رفتن به کشف موضوع
            </Link>
          }
        />
      ) : null}
      {topics.data && items.length > 0 && filtered.length === 0 ? (
        <EmptyState title="موضوعی با این فیلتر پیدا نشد" description="فیلترها یا عبارت جست‌وجو را تغییر دهید." />
      ) : null}

      {filtered.length > 0 ? (
        <div className="topic-grid">
          {filtered.map((topic) => (
            <TopicCard key={topic.id} topic={topic} cycleId={cycleId} onChanged={topics.reload} />
          ))}
        </div>
      ) : null}
    </>
  );
}

function TopicCard({
  topic,
  cycleId,
  onChanged,
}: {
  topic: Topic;
  cycleId: string;
  onChanged?: () => void;
}) {
  const scores = Object.entries(topic.scores ?? {})
    .filter(([, value]) => Number.isFinite(Number(value)))
    .slice(0, 4);
  const approved = topic.status === "approved";

  return (
    <article className="topic-card">
      <div className="topic-head">
        <div className="topic-badges">
          <Badge tone={topic.category_slug === "ai" ? "violet" : "green"}>
            {CATEGORY_LABELS[topic.category_slug] ?? topic.category_name}
          </Badge>
          <Badge tone={statusTone(topic.status)}>{labelOf(STATUS_LABELS, topic.status)}</Badge>
          {topic.long_form_suitability === "high" ? (
            <Badge tone="sky">
              <TrendingUp size={11} aria-hidden="true" /> مناسب بلندمدت
            </Badge>
          ) : null}
        </div>
        <div className="topic-score" aria-label={`امتیاز ${Math.round(topic.overall_score)}`}>
          <strong>{faNumber(Math.round(topic.overall_score))}</strong>
          <small>از ۱۰۰</small>
        </div>
      </div>

      <h3>
        <Link href={`/cycles/${cycleId}/topics/${topic.id}`}>{topic.title}</Link>
      </h3>

      {topic.recommendation_reason ? (
        <p className="topic-reason">{topic.recommendation_reason}</p>
      ) : (
        <p className="topic-reason muted">دلیل پیشنهاد ثبت نشده است.</p>
      )}

      {scores.length > 0 ? (
        <div className="topic-scores">
          {scores.map(([key, value]) => (
            <div className="topic-score-row" key={key}>
              <span>{SCORE_LABELS[key] ?? key}</span>
              <ProgressBar current={Number(value)} total={100} compact />
              <span className="mono tiny">{faNumber(Math.round(Number(value)))}</span>
            </div>
          ))}
        </div>
      ) : null}

      <div className="topic-meta">
        <OriginBadge provider={topicOrigin(topic)} />
        <span>
          <Layers size={12} aria-hidden="true" /> {faNumber(topic.sources.length)} منبع
        </span>
        {topic.original_keyword ? <span className="tiny muted">کلیدواژه: {topic.original_keyword}</span> : null}
        <span className="tiny muted">کانال‌ها: {channelsLabel(topic.selected_channels)}</span>
        {approved ? (
          <span className="tone-green tiny">
            <CheckCircle2 size={12} aria-hidden="true" /> تأییدشده
          </span>
        ) : (
          <span className="tone-amber tiny">
            <ShieldCheck size={12} aria-hidden="true" /> نیازمند تصمیم
          </span>
        )}
      </div>

      <div className="topic-actions">
        <Link className="button button-ghost button-small" href={`/cycles/${cycleId}/topics/${topic.id}`}>
          جزئیات، منابع و انتخاب کانال
          <ArrowLeft size={13} aria-hidden="true" />
        </Link>
      </div>

      <TopicDecisionButtons cycleId={cycleId} topic={topic} onChanged={onChanged} compact />
    </article>
  );
}
