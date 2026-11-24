"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { OriginBadge, topicOrigin } from "@/components/origin-badge";
import { Badge, Card, EmptyState, ErrorState, LoadingBlock, PageHeader, SectionCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { Page, Topic } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function TopicsPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");

  const topics = useResource<Page<Topic>>(
    `topics:${cycleId}:${category}:${status}:${search}`,
    () =>
      apiGet<Page<Topic>>(`/cycles/${cycleId}/topics`, {
        category_id: undefined,
        status: status || undefined,
        search: search || undefined,
        limit: 500,
      }),
  );

  const filtered = (topics.data?.items ?? []).filter((topic) => !category || topic.category_slug === category);
  const categories = Array.from(
    new Map((topics.data?.items ?? []).map((topic) => [topic.category_slug, topic.category_name])).entries(),
  );
  const categoryCounts = filtered.reduce<Record<string, number>>((counts, topic) => {
    counts[topic.category_slug] = (counts[topic.category_slug] ?? 0) + 1;
    return counts;
  }, {});

  return (
    <>
      <PageHeader
        title="موضوعات کشف‌شده"
        subtitle="امتیازها، دلیل پیشنهاد، مناسب‌بودن برای محتوای بلند و منابع هر کاندید."
        actions={
          <Link className="button button-ghost" href={`/cycles/${cycleId}/approvals`}>
            رفتن به تأیید موضوعات
          </Link>
        }
      />

      <Card className="filter-card">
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
              <option value="">همه وضعیت‌ها</option>
              <option value="discovered">کشف‌شده</option>
              <option value="scored">امتیازدهی‌شده</option>
              <option value="pending_approval">در انتظار تأیید</option>
              <option value="approved">تأییدشده</option>
              <option value="rejected">ردشده</option>
            </select>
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
                جست‌وجو
              </button>
            </div>
          </label>
        </div>
      </Card>

      <div className="inline-stats">
        <span>{faNumber(filtered.length)} موضوع</span>
        {categories.map(([slug, name]) => (
          <span key={slug}>
            {name}: {faNumber(categoryCounts[slug] ?? 0)}
          </span>
        ))}
      </div>

      <SectionCard title="فهرست موضوعات" description="برای دیدن جزئیات و منابع، روی هر ردیف کلیک کنید.">
        {topics.loading ? <LoadingBlock /> : null}
        {topics.error ? <ErrorState message={topics.error} retry={topics.reload} /> : null}
        {!topics.loading && filtered.length === 0 ? (
          <EmptyState title="موضوعی پیدا نشد" description="فیلترها را تغییر دهید یا ابتدا کشف موضوع را اجرا کنید." />
        ) : null}
        {filtered.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>موضوع</th>
                  <th>دسته</th>
                  <th>منبع</th>
                  <th>امتیاز</th>
                  <th>بلندمدت</th>
                  <th>منابع</th>
                  <th>وضعیت</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((topic) => (
                  <tr key={topic.id}>
                    <td>
                      <Link className="table-link" href={`/cycles/${cycleId}/topics/${topic.id}`}>
                        {topic.title}
                      </Link>
                      <p className="muted small clamp-1">{topic.recommendation_reason ?? "—"}</p>
                    </td>
                    <td>
                      <Badge tone={topic.category_slug === "ai" ? "violet" : "green"}>
                        {topic.category_name}
                      </Badge>
                    </td>
                    <td>
                      <OriginBadge provider={topicOrigin(topic)} />
                    </td>
                    <td>
                      <span className="mono">{faNumber(topic.overall_score.toFixed(1))}</span>
                    </td>
                    <td>
                      <span className="mono small">{topic.long_form_suitability}</span>
                      <span className="muted small"> / {faNumber(topic.long_form_score.toFixed(1))}</span>
                    </td>
                    <td>{faNumber(topic.sources.length)}</td>
                    <td>
                      <Badge tone={statusTone(topic.status)}>{labelOf(STATUS_LABELS, topic.status)}</Badge>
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
