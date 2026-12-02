"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { OriginBadge, topicOrigin } from "@/components/origin-badge";
import { Badge, Card, ErrorState, KeyValue, LoadingBlock, PageHeader, ProgressBar, SectionCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { CATEGORY_LABELS, faDate, faNumber, faPercent, labelOf, LONG_FORM_LABELS, STATUS_LABELS, statusTone } from "@/lib/format";
import type { Topic } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function TopicDetailPage() {
  const params = useParams<{ cycleId: string; topicId: string }>();
  const { cycleId, topicId } = params;
  const topic = useResource<Topic>(`topic:${topicId}`, () => apiGet<Topic>(`/topics/${topicId}`));

  if (topic.loading) return <LoadingBlock label="در حال خواندن موضوع…" />;
  if (topic.error) return <ErrorState message={topic.error} retry={topic.reload} />;
  if (!topic.data) return null;

  const data = topic.data;
  const scoreEntries = Object.entries(data.scores);

  return (
    <>
      <PageHeader
        eyebrow={labelOf(CATEGORY_LABELS, data.category_slug)}
        title={data.title}
        subtitle={data.description ?? "توضیحی برای این موضوع ثبت نشده است."}
        actions={
          <div className="header-actions">
            <OriginBadge provider={topicOrigin(data)} prefix="منبع" />
            <Badge tone={statusTone(data.status)}>{labelOf(STATUS_LABELS, data.status)}</Badge>
            <Link className="button button-ghost" href={`/cycles/${cycleId}/topics`}>
              بازگشت به فهرست
            </Link>
          </div>
        }
      />

      <div className="grid-two">
        <SectionCard title="امتیازدهی شفاف" description="وزن‌ها از تنظیمات مرکزی خوانده می‌شوند.">
          <div className="score-hero">
            <span className="score-number">{faNumber(data.overall_score.toFixed(1))}</span>
            <span className="muted">امتیاز کل از ۱۰۰</span>
          </div>
          <div className="score-list">
            {scoreEntries.length === 0 ? <p className="muted small">امتیاز تفصیلی ثبت نشده است.</p> : null}
            {scoreEntries.map(([key, value]) => (
              <div className="score-row" key={key}>
                <span>{scoreLabel(key)}</span>
                <div className="score-bar">
                  <ProgressBar current={Number(value)} total={100} compact />
                </div>
                <span className="mono small">{faNumber(Number(value).toFixed(1))}</span>
              </div>
            ))}
          </div>
          <div className="key-grid">
            <KeyValue label="مناسب‌بودن بلندمدت" value={labelOf(LONG_FORM_LABELS, data.long_form_suitability)} />
            <KeyValue label="امتیاز بلندمدت" value={faNumber(data.long_form_score.toFixed(1))} />
            <KeyValue label="کلیدواژه مبدأ" value={data.original_keyword ?? "—"} />
            <KeyValue label="آخرین به‌روزرسانی" value={faDate(data.updated_at)} />
          </div>
        </SectionCard>

        <SectionCard title="تحلیل تحریریه" description="دلیل پیشنهاد و زاویه پیشنهادی محتوا">
          <div className="prose-block">
            <h3>دلیل پیشنهاد</h3>
            <p>{data.recommendation_reason ?? "—"}</p>
            <h3>زاویه محتوایی</h3>
            <p>{data.content_angle ?? "—"}</p>
          </div>
          <div className="key-grid">
            <KeyValue label="امتیاز کل" value={faPercent(data.overall_score, 100)} />
            <KeyValue label="تعداد منابع" value={faNumber(data.sources.length)} />
          </div>
          <div className="button-row">
            <Link className="button" href={`/cycles/${cycleId}/approvals`}>
              رفتن به تأیید موضوعات
            </Link>
          </div>
        </SectionCard>
      </div>

      <SectionCard title="منابع کشف‌شده" description="هر منبع با نشانی اصلی ذخیره شده است؛ نشانی جعلی ساخته نمی‌شود.">
        {data.sources.length === 0 ? (
          <p className="muted">منبعی برای این موضوع ثبت نشده است.</p>
        ) : (
          <div className="source-list">
            {data.sources.map((source) => (
              <Card key={source.id} className="source-card">
                <div className="source-head">
                  <a href={source.url} target="_blank" rel="noreferrer noopener" className="table-link">
                    {source.title ?? source.url}
                  </a>
                  <OriginBadge provider={source.provider} />
                </div>
                {source.snippet ? <p className="muted small">{source.snippet}</p> : null}
                <span className="mono tiny">{source.url}</span>
              </Card>
            ))}
          </div>
        )}
      </SectionCard>
    </>
  );
}

function scoreLabel(key: string): string {
  const labels: Record<string, string> = {
    trend: "روند و تازگی",
    relevance: "ارتباط با مخاطب",
    educational: "ارزش آموزشی",
    audience: "تناسب با جامعه هدف",
    course: "پیوند با دوره",
  };
  return labels[key] ?? key;
}
