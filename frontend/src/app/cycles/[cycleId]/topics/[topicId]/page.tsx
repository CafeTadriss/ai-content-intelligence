"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { OriginBadge, topicOrigin } from "@/components/origin-badge";
import {
  channelsLabel,
  TopicChannelPicker,
  TopicDecisionButtons,
} from "@/components/topic-decisions";
import {
  Badge,
  Card,
  ErrorState,
  KeyValue,
  LoadingBlock,
  PageHeader,
  ProgressBar,
  SectionCard,
} from "@/components/ui";
import { apiGet } from "@/lib/api";
import {
  CATEGORY_LABELS,
  CHANNEL_LABELS,
  faDate,
  faNumber,
  faPercent,
  labelOf,
  LONG_FORM_LABELS,
  STATUS_LABELS,
  statusTone,
  VALIDATION_STATUS_LABELS,
} from "@/lib/format";
import type { ResearchBrief, Topic } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const SCORE_LABELS: Record<string, string> = {
  trend: "روند و تازگی",
  relevance: "ارتباط موضوعی",
  educational: "ارزش آموزشی",
  audience: "علاقه مخاطب",
  course: "ارتباط با دوره‌های کافه‌تدریس",
  long_form: "مناسب‌بودن نسخه بلند",
};

function suggestedChannels(topic: Topic): string[] {
  if (topic.long_form_suitability === "high") {
    return ["telegram", "instagram_reels", "blog", "youtube"];
  }
  if (topic.long_form_suitability === "medium") {
    return ["telegram", "instagram_reels"];
  }
  return ["telegram"];
}

export default function TopicDetailPage() {
  const params = useParams<{ cycleId: string; topicId: string }>();
  const { cycleId, topicId } = params;
  const topic = useResource<Topic>(`topic:${topicId}`, () => apiGet<Topic>(`/topics/${topicId}`));
  const brief = useResource<ResearchBrief>(`topic-brief:${topicId}`, () =>
    apiGet<ResearchBrief>(`/topics/${topicId}/research-brief`),
  );

  if (topic.loading) return <LoadingBlock label="در حال خواندن موضوع…" />;
  if (topic.error) return <ErrorState message={topic.error} retry={topic.reload} />;
  if (!topic.data) return null;

  const data = topic.data;
  const scoreEntries = Object.entries(data.scores ?? {});
  const suggestion = suggestedChannels(data);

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
              بازگشت به مدیریت موضوعات
            </Link>
          </div>
        }
      />

      <div className="grid-two">
        <SectionCard title="امتیازها و نمودار ارزیابی" description="شاخص‌ها از داده ذخیره‌شده موضوع خوانده می‌شوند.">
          <div className="score-hero">
            <span className="score-number">{faNumber(data.overall_score.toFixed(1))}</span>
            <span className="muted">امتیاز کل از ۱۰۰</span>
          </div>
          <div className="score-list">
            {scoreEntries.length === 0 ? <p className="muted small">امتیاز تفصیلی ثبت نشده است.</p> : null}
            {scoreEntries.map(([key, value]) => (
              <div className="score-row" key={key}>
                <span>{SCORE_LABELS[key] ?? key}</span>
                <div className="score-bar">
                  <ProgressBar current={Number(value)} total={100} compact />
                </div>
                <span className="mono small">{faNumber(Number(value).toFixed(1))}</span>
              </div>
            ))}
          </div>
          <div className="key-grid">
            <KeyValue label="ارتباط با دسته محتوایی" value={labelOf(CATEGORY_LABELS, data.category_slug)} />
            <KeyValue label="ارزش آموزشی (امتیاز)" value={faNumber(Number(data.scores?.educational ?? 0).toFixed(1))} />
            <KeyValue label="علاقه مخاطب (امتیاز)" value={faNumber(Number(data.scores?.audience ?? 0).toFixed(1))} />
            <KeyValue
              label="ارتباط با دوره‌های کافه‌تدریس"
              value={faNumber(Number(data.scores?.course ?? 0).toFixed(1))}
            />
            <KeyValue label="مناسب‌بودن بلندمدت" value={labelOf(LONG_FORM_LABELS, data.long_form_suitability)} />
            <KeyValue label="امتیاز بلندمدت" value={faNumber(data.long_form_score.toFixed(1))} />
            <KeyValue label="کلیدواژه مبدأ" value={data.original_keyword ?? "—"} />
            <KeyValue label="آخرین به‌روزرسانی" value={faDate(data.updated_at)} />
          </div>
        </SectionCard>

        <SectionCard
          title="تصمیم و کانال‌های انتشار"
          description="هر تصمیم روی پایگاه داده ثبت می‌شود و تولید محتوا از همین کانال‌ها تبعیت می‌کند."
        >
          <div className="key-grid">
            <KeyValue label="وضعیت فعلی" value={labelOf(STATUS_LABELS, data.status)} />
            <KeyValue label="کانال‌های انتخاب‌شده" value={channelsLabel(data.selected_channels)} />
            <KeyValue label="پیشنهاد سیستم" value={channelsLabel(suggestion)} />
          </div>
          <p className="muted small">
            پیشنهاد سیستم از مناسب‌بودن نسخه بلند و داده ذخیره‌شده ساخته می‌شود؛ انتخاب دستی شما بر آن اولویت دارد.
          </p>
          <TopicChannelPicker cycleId={cycleId} topic={data} onSaved={topic.reload} />
          <TopicDecisionButtons cycleId={cycleId} topic={data} onChanged={topic.reload} />
        </SectionCard>
      </div>

      <div className="grid-two">
        <SectionCard title="تحلیل تحریریه" description="دلیل پیشنهاد و زاویه پیشنهادی محتوا">
          <div className="prose-block">
            <h3>دلیل پیشنهاد سیستم</h3>
            <p>{data.recommendation_reason ?? "—"}</p>
            <h3>زاویه محتوایی</h3>
            <p>{data.content_angle ?? "—"}</p>
            <h3>توضیحات کامل موضوع</h3>
            <p>{data.description ?? "—"}</p>
          </div>
          <div className="key-grid">
            <KeyValue label="امتیاز کل" value={faPercent(data.overall_score, 100)} />
            <KeyValue label="تعداد منابع" value={faNumber(data.sources.length)} />
            <KeyValue label="ارتباط با کافه‌تدریس" value={labelOf(CATEGORY_LABELS, data.category_slug)} />
          </div>
        </SectionCard>

        <SectionCard
          title="خلاصه تحقیق"
          description="خلاصه Research Brief ذخیره‌شده؛ تا زمانی که پژوهش اجرا نشود، متنی ساخته نمی‌شود."
        >
          {brief.loading ? <LoadingBlock label="در حال خواندن خلاصه تحقیق…" /> : null}
          {!brief.loading && brief.error ? (
            <p className="muted">خلاصه تحقیق برای این موضوع هنوز آماده نیست. ابتدا پژوهش چرخه را اجرا کنید.</p>
          ) : null}
          {brief.data ? (
            <div className="prose-block">
              <p>{brief.data.summary}</p>
              {brief.data.why_matters ? (
                <>
                  <h3>چرا مهم است</h3>
                  <p>{brief.data.why_matters}</p>
                </>
              ) : null}
              <div className="key-grid">
                <KeyValue label="نسخه خلاصه" value={faNumber(brief.data.version)} />
                <KeyValue
                  label="وضعیت اعتبارسنجی"
                  value={labelOf(VALIDATION_STATUS_LABELS, brief.data.validation_status)}
                />
                <KeyValue label="تعداد منابع" value={faNumber(brief.data.sources.length)} />
                <KeyValue label="تاریخ تولید" value={faDate(brief.data.created_at)} />
              </div>
              {brief.data.key_facts.length > 0 ? (
                <>
                  <h3>نکات کلیدی مستند</h3>
                  <ul className="prose-list">
                    {brief.data.key_facts.slice(0, 5).map((fact, index) => (
                      <li key={`${fact.statement}-${index}`}>{fact.statement}</li>
                    ))}
                  </ul>
                </>
              ) : null}
            </div>
          ) : null}
        </SectionCard>
      </div>

      <SectionCard
        title="منابع پشتیبان"
        description="هر منبع با نشانی اصلی ذخیره شده است؛ نشانی جعلی ساخته نمی‌شود."
      >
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

      <Card>
        <p className="muted small">
          کانال‌های قابل انتخاب: {Object.values(CHANNEL_LABELS).join("، ")}. انتخاب دستی روی تولید واقعی محتوا اثر
          می‌گذارد؛ اگر فقط تلگرام انتخاب شود، محتوای بلاگ، یوتیوب و ریلز برای این موضوع تولید نمی‌شود.
        </p>
      </Card>
    </>
  );
}
