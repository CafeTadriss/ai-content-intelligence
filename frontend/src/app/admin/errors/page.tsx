"use client";

import Link from "next/link";

import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  EmptyState,
  ErrorState,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiGet } from "@/lib/api";
import { roleLabel } from "@/lib/auth";
import { CHANNEL_LABELS, faDate, faNumber, labelOf } from "@/lib/format";
import type { ErrorCenterPage as ErrorCenterData } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const WORKFLOW_TYPE_LABELS: Record<string, string> = {
  discovery: "کشف موضوع",
  research: "پژوهش",
  content_generation: "تولید محتوا",
  quality_check: "کنترل کیفیت",
};

export default function AdminErrorsPage() {
  const { user, authEnabled, loading } = useAuth();
  const errors = useResource<ErrorCenterData>("admin:errors", () => apiGet<ErrorCenterData>("/admin/errors"));

  if (loading) return <LoadingBlock label="در حال بررسی دسترسی…" />;

  if (authEnabled && !user?.is_admin) {
    return (
      <>
        <PageHeader title="مرکز خطاها" subtitle="این بخش فقط برای نقش مدیر ارشد در دسترس است." />
        <InlineAlert tone="error" title="دسترسی غیرمجاز">
          حساب شما نقش «{roleLabel(user?.role)}» دارد.
        </InlineAlert>
      </>
    );
  }

  const counts = errors.data?.counts;

  return (
    <>
      <PageHeader
        eyebrow="مدیریت سیستم"
        title="مرکز خطاها"
        subtitle="همه چیزهایی که شکست خورده‌اند در یک نگاه: گردش‌کارهای ناموفق، کارهای انتشار ناموفق و رویدادهای حسابرسی خطا — از جداول واقعی سیستم."
        actions={
          <Link className="button button-ghost" href="/admin">
            بازگشت به داشبورد مدیر
          </Link>
        }
      />

      {errors.loading ? <LoadingBlock label="در حال جمع‌آوری خطاها…" /> : null}
      {errors.error ? <ErrorState message={errors.error} retry={errors.reload} /> : null}

      {counts ? (
        <div className="stat-grid stat-grid-3">
          <StatCard
            label="گردش‌کار ناموفق"
            value={counts.failed_workflows}
            tone={counts.failed_workflows > 0 ? "red" : "green"}
            hint="از صف گردش‌کارها"
          />
          <StatCard
            label="کار انتشار ناموفق"
            value={counts.failed_jobs}
            tone={counts.failed_jobs > 0 ? "red" : "green"}
            hint="از صندوق خروجی تلگرام"
          />
          <StatCard
            label="رویداد خطا"
            value={counts.failure_events}
            tone={counts.failure_events > 0 ? "amber" : "green"}
            hint="از حسابرسی سیستم"
          />
        </div>
      ) : null}

      {errors.data ? (
        <>
          <SectionCard
            title="گردش‌کارهای ناموفق"
            description="اجرای گردش‌کار بعد از سقف تلاش‌ها متوقف شده است؛ پیام خطا و تعداد تلاش‌ها ثبت شده."
          >
            <ErrorsTable
              emptyText="هیچ گردش‌کاری شکست نخورده است."
              rows={errors.data.failed_workflows.map((run) => (
                <tr key={run.id}>
                  <td>
                    <strong>{WORKFLOW_TYPE_LABELS[run.workflow_type] ?? run.workflow_type}</strong>
                    <p className="muted tiny mono">{run.id.slice(0, 8)}</p>
                  </td>
                  <td>
                    <Badge tone="red">ناموفق</Badge>
                    <p className="muted tiny">
                      {faNumber(run.attempts)} از {faNumber(run.max_attempts)} تلاش
                    </p>
                  </td>
                  <td className="small">{run.error_message ?? "—"}</td>
                  <td className="tiny">{faDate(run.completed_at ?? run.created_at)}</td>
                </tr>
              ))}
              headers={
                <>
                  <th>گردش‌کار</th>
                  <th>وضعیت</th>
                  <th>خطا</th>
                  <th>زمان</th>
                </>
              }
            />
          </SectionCard>

          <SectionCard
            title="کارهای انتشار ناموفق"
            description="پست‌های تلگرامی که بعد از سقف تلاش ناموفق ماندند؛ از صفحه انتشار می‌توان دوباره تلاش کرد."
          >
            <ErrorsTable
              emptyText="هیچ کار انتشاری شکست نخورده است."
              rows={errors.data.failed_jobs.map((job) => (
                <tr key={job.id}>
                  <td>
                    <strong>{labelOf(CHANNEL_LABELS, job.channel)}</strong>
                    {job.target_channel ? (
                      <p className="muted tiny mono" dir="ltr">
                        {job.target_channel}
                      </p>
                    ) : null}
                    <p className="muted tiny mono">{job.id.slice(0, 8)}</p>
                  </td>
                  <td>
                    <Badge tone="red">ناموفق</Badge>
                    <p className="muted tiny">
                      {faNumber(job.attempts)} از {faNumber(job.max_attempts)} تلاش
                    </p>
                  </td>
                  <td className="small">{job.last_error ?? "—"}</td>
                  <td className="tiny">{faDate(job.updated_at)}</td>
                </tr>
              ))}
              headers={
                <>
                  <th>کار</th>
                  <th>وضعیت</th>
                  <th>خطا</th>
                  <th>آخرین تغییر</th>
                </>
              }
            />
          </SectionCard>

          <SectionCard title="رویدادهای خطای حسابرسی" description="هر رویدادی که در حسابرسی به‌عنوان خطا ثبت شده است.">
            <ErrorsTable
              emptyText="هیچ رویداد خطایی ثبت نشده است."
              rows={errors.data.failure_events.map((event) => (
                <tr key={event.id}>
                  <td>
                    <strong>{event.event_type}</strong>
                  </td>
                  <td>
                    <span className="mono">{event.entity_type}</span>
                    {event.entity_id ? <p className="muted tiny mono">{event.entity_id.slice(0, 8)}</p> : null}
                  </td>
                  <td>{event.actor}</td>
                  <td>
                    <code className="tiny">{JSON.stringify(event.details)}</code>
                  </td>
                  <td className="tiny">{faDate(event.created_at)}</td>
                </tr>
              ))}
              headers={
                <>
                  <th>رویداد</th>
                  <th>موجودیت</th>
                  <th>کنشگر</th>
                  <th>جزئیات</th>
                  <th>زمان</th>
                </>
              }
            />
          </SectionCard>
        </>
      ) : null}
    </>
  );
}

function ErrorsTable({
  headers,
  rows,
  emptyText,
}: {
  headers: React.ReactNode;
  rows: React.ReactNode[];
  emptyText: string;
}) {
  if (rows.length === 0) {
    return <EmptyState title={emptyText} description="وقتی خطای تازه‌ای ثبت شود اینجا ظاهر می‌شود." />;
  }
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>{headers}</tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  );
}
