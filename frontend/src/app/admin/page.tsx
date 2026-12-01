"use client";

import Link from "next/link";
import { useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { AutomationPolicyPanel } from "@/components/automation-policy-panel";
import { ImageProvidersPanel } from "@/components/image-providers-panel";
import { ToolExecutionsPanel, ToolRegistryPanel } from "@/components/tool-registry-panel";
import {
  Card,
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
import { faDate, faNumber } from "@/lib/format";
import type {
  AdminOverview,
  AuditPage,
  CountBucket,
  LLMUsagePage,
} from "@/lib/types";
import { useResource } from "@/lib/use-api";
import { UserManagement } from "@/components/user-management";

const PAGE_SIZE = 20;

const TABS = [
  { key: "overview", label: "نمای کلی" },
  { key: "automation", label: "خودکارسازی" },
  { key: "images", label: "تصاویر" },
  { key: "audit", label: "رویدادهای حسابرسی" },
  { key: "llm", label: "مصرف مدل‌ها" },
  { key: "tools", label: "ابزارها" },
  { key: "users", label: "کاربران" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

export default function AdminPage() {
  const { user, authEnabled, loading } = useAuth();

  if (loading) return <LoadingBlock label="در حال بررسی دسترسی…" />;

  if (authEnabled && !user?.is_admin) {
    return (
      <>
        <PageHeader title="داشبورد مدیر ارشد" subtitle="این بخش فقط برای نقش مدیر ارشد در دسترس است." />
        <InlineAlert tone="error" title="دسترسی غیرمجاز">
          حساب شما نقش «{roleLabel(user?.role)}» دارد. برای مشاهده این داشبورد با مدیر ارشد تماس بگیرید.
        </InlineAlert>
      </>
    );
  }

  return <AdminWorkspace />;
}

function AdminWorkspace() {
  const [tab, setTab] = useState<TabKey>("overview");

  return (
    <>
      <PageHeader
        eyebrow="مدیریت سیستم"
        title="داشبورد مدیر ارشد"
        subtitle="نمای یکپارچه از وضعیت سیستم، حسابرسی، مصرف مدل‌ها و مدیریت کاربران — همه از داده واقعی."
        actions={
          <div className="button-row">
            <Link className="button button-ghost" href="/admin/errors">
              مرکز خطاها
            </Link>
            <Link className="button button-ghost" href="/manage">
              میزکار دسته‌ها
            </Link>
          </div>
        }
      />

      <div className="cycle-tabs" role="tablist" aria-label="بخش‌های داشبورد مدیر">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={tab === item.key}
            className={tab === item.key ? "cycle-tab is-active" : "cycle-tab"}
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "overview" ? <OverviewTab /> : null}
      {tab === "automation" ? <AutomationTab /> : null}
      {tab === "images" ? <ImagesTab /> : null}
      {tab === "audit" ? <AuditTab /> : null}
      {tab === "llm" ? <LLMTab /> : null}
      {tab === "tools" ? <ToolsTab /> : null}
      {tab === "users" ? <UsersTab /> : null}
    </>
  );
}

function AutomationTab() {
  return <AutomationPolicyPanel />;
}

function ImagesTab() {
  return <ImageProvidersPanel />;
}

function ToolsTab() {
  return (
    <>
      <ToolRegistryPanel />
      <ToolExecutionsPanel />
    </>
  );
}

function OverviewTab() {
  const overview = useResource<AdminOverview>("admin:overview", () => apiGet<AdminOverview>("/admin/overview"));

  if (overview.loading) return <LoadingBlock label="در حال جمع‌آوری آمار سیستم…" />;
  if (overview.error) return <ErrorState message={overview.error} retry={overview.reload} />;
  if (!overview.data) return <EmptyState title="آماری برای نمایش نیست." />;

  const data = overview.data;
  const users = sum(data.users);
  const cycles = sum(data.cycles);
  const topics = sum(data.topics);
  const items = sum(data.content_items);
  const published = data.publications.find((bucket) => bucket.key === "published")?.count ?? 0;

  return (
    <>
      <div className="stat-grid stat-grid-4">
        <StatCard label="کاربران" value={users} tone="violet" hint={`${faNumber(data.users.length)} نقش فعال`} />
        <StatCard label="چرخه‌های تولید" value={cycles} tone="sky" hint={`${faNumber(data.workflows.length)} وضعیت گردش‌کار`} />
        <StatCard label="موضوعات کشف‌شده" value={topics} tone="green" hint={`${faNumber(data.research_briefs)} بریف پژوهشی`} />
        <StatCard label="آیتم‌های محتوا" value={items} tone="amber" hint={`${faNumber(published)} منتشرشده`} />
      </div>

      <div className="stat-grid stat-grid-4">
        <StatCard
          label="درخواست‌های مدل"
          value={data.llm_usage.requests}
          tone="sky"
          hint={`${faNumber(data.llm_usage.input_tokens)} توکن ورودی`}
        />
        <StatCard
          label="توکن خروجی"
          value={data.llm_usage.output_tokens}
          tone="violet"
          hint={`${faNumber(data.llm_usage.duration_ms_total)} میلی‌ثانیه پردازش`}
        />
        <StatCard
          label="هزینه تخمینی"
          value={`${data.llm_usage.estimated_cost_usd.toFixed(4)} $`}
          tone="amber"
          hint="بر پایه نرخ ثبت‌شده در جدول مصرف"
        />
        <StatCard
          label="در صف اجرا"
          value={data.llm_usage.queue_pending}
          tone={data.llm_usage.queue_pending > 0 ? "red" : "green"}
          hint="گردش‌کارهای در انتظار"
        />
      </div>

      <div className="grid-two">
        <BucketCard title="کاربران بر اساس نقش" buckets={data.users} labels={roleLabel} />
        <BucketCard title="وضعیت چرخه‌ها" buckets={data.cycles} />
        <BucketCard title="وضعیت موضوعات" buckets={data.topics} />
        <BucketCard title="وضعیت محتوا" buckets={data.content_items} />
        <BucketCard title="تصمیم‌های تأیید" buckets={data.approvals} />
        <BucketCard title="انتخاب‌ها" buckets={data.selections} />
        <BucketCard title="اجرای پژوهش" buckets={data.research_runs} />
        <BucketCard title="وضعیت انتشار" buckets={data.publications} />
      </div>

      <Card>
        <div className="inline-between">
          <div>
            <h3>آرشیو محتوای منتشرشده</h3>
            <p className="muted small">نمایه‌های امبدینگ ساخته‌شده برای محتوای منتشرشده</p>
          </div>
          <strong className="big-number">{faNumber(data.published_archive)}</strong>
        </div>
      </Card>
    </>
  );
}

function BucketCard({
  title,
  buckets,
  labels,
}: {
  title: string;
  buckets: CountBucket[];
  labels?: (value: string) => string;
}) {
  const total = sum(buckets);
  return (
    <SectionCard title={title} description={`${faNumber(total)} رکورد`}>
      {buckets.length === 0 ? (
        <p className="muted small">داده‌ای ثبت نشده است.</p>
      ) : (
        <div className="bucket-list">
          {buckets.map((bucket) => (
            <div className="bucket-row" key={bucket.key}>
              <span>{labels ? labels(bucket.key) : bucket.key}</span>
              <div className="bucket-bar" aria-hidden="true">
                <span style={{ width: `${total > 0 ? Math.round((bucket.count / total) * 100) : 0}%` }} />
              </div>
              <strong>{faNumber(bucket.count)}</strong>
            </div>
          ))}
        </div>
      )}
    </SectionCard>
  );
}

function AuditTab() {
  const [eventType, setEventType] = useState("");
  const [entityType, setEntityType] = useState("");
  const [applied, setApplied] = useState({ event: "", entity: "" });
  const [offset, setOffset] = useState(0);

  const audit = useResource<AuditPage>(`admin:audit:${applied.event}:${applied.entity}:${offset}`, () =>
    apiGet<AuditPage>("/admin/audit-events", {
      event_type: applied.event || undefined,
      entity_type: applied.entity || undefined,
      limit: PAGE_SIZE,
      offset,
    }),
  );

  return (
    <SectionCard
      title="رویدادهای حسابرسی"
      description="تغییرات حساس سیستم همراه با کنشگر و زمان — قابل فیلتر"
      action={
        <div className="button-row">
          <input
            value={eventType}
            onChange={(event) => setEventType(event.target.value)}
            placeholder="نوع رویداد"
            aria-label="نوع رویداد"
            dir="ltr"
          />
          <input
            value={entityType}
            onChange={(event) => setEntityType(event.target.value)}
            placeholder="نوع موجودیت"
            aria-label="نوع موجودیت"
            dir="ltr"
          />
          <button
            type="button"
            className="button button-small"
            onClick={() => {
              setOffset(0);
              setApplied({ event: eventType.trim(), entity: entityType.trim() });
            }}
          >
            اعمال فیلتر
          </button>
        </div>
      }
    >
      {audit.loading ? <LoadingBlock /> : null}
      {audit.error ? <ErrorState message={audit.error} retry={audit.reload} /> : null}
      {audit.data ? (
        audit.data.items.length === 0 ? (
          <EmptyState title="رویدادی یافت نشد." description="با تغییر فیلترها دوباره تلاش کنید." />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>رویداد</th>
                    <th>موجودیت</th>
                    <th>کنشگر</th>
                    <th>جزئیات</th>
                    <th>زمان</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.data.items.map((event) => (
                    <tr key={event.id}>
                      <td>
                        <strong>{event.event_type}</strong>
                      </td>
                      <td>
                        <span className="mono">{event.entity_type}</span>
                        {event.entity_id ? (
                          <p className="muted tiny mono">{event.entity_id.slice(0, 8)}</p>
                        ) : null}
                      </td>
                      <td>{event.actor}</td>
                      <td>
                        <code className="tiny">{JSON.stringify(event.details)}</code>
                      </td>
                      <td className="tiny">{faDate(event.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager total={audit.data.total} offset={offset} onOffsetChange={setOffset} />
          </>
        )
      ) : null}
    </SectionCard>
  );
}

function LLMTab() {
  const [offset, setOffset] = useState(0);
  const usage = useResource<LLMUsagePage>(`admin:llm:${offset}`, () =>
    apiGet<LLMUsagePage>("/admin/llm-usage", { limit: PAGE_SIZE, offset }),
  );

  return (
    <>
      <div className="stat-grid stat-grid-3">
        <StatCard label="توکن ورودی" value={usage.data?.totals.input_tokens ?? 0} tone="sky" />
        <StatCard label="توکن خروجی" value={usage.data?.totals.output_tokens ?? 0} tone="violet" />
        <StatCard
          label="هزینه تخمینی"
          value={`${(usage.data?.totals.estimated_cost_usd ?? 0).toFixed(4)} $`}
          tone="amber"
        />
      </div>

      <SectionCard title="آخرین درخواست‌های مدل" description="هر ردیف یک فراخوانی واقعی مدل با مصرف توکن است">
        {usage.loading ? <LoadingBlock /> : null}
        {usage.error ? <ErrorState message={usage.error} retry={usage.reload} /> : null}
        {usage.data ? (
          usage.data.items.length === 0 ? (
            <EmptyState title="هنوز درخواستی ثبت نشده است." />
          ) : (
            <>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>ارائه‌دهنده / مدل</th>
                      <th>پرامپت</th>
                      <th>ورودی</th>
                      <th>خروجی</th>
                      <th>مدت</th>
                      <th>هزینه</th>
                      <th>زمان</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usage.data.items.map((row) => (
                      <tr key={row.id}>
                        <td>
                          <strong dir="ltr">{row.model}</strong>
                          <p className="muted tiny" dir="ltr">{row.provider}</p>
                        </td>
                        <td>
                          {row.prompt_name ?? "—"}
                          {row.prompt_version ? <span className="muted tiny"> v{row.prompt_version}</span> : null}
                        </td>
                        <td>{faNumber(row.input_tokens ?? 0)}</td>
                        <td>{faNumber(row.output_tokens ?? 0)}</td>
                        <td>{row.request_duration_ms ? `${faNumber(row.request_duration_ms)} ms` : "—"}</td>
                        <td>{row.estimated_cost_usd ? `$${row.estimated_cost_usd.toFixed(5)}` : "—"}</td>
                        <td className="tiny">{faDate(row.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager total={usage.data.total} offset={offset} onOffsetChange={setOffset} />
            </>
          )
        ) : null}
      </SectionCard>
    </>
  );
}

function UsersTab() {
  return <UserManagement />;
}

function Pager({
  total,
  offset,
  onOffsetChange,
}: {
  total: number;
  offset: number;
  onOffsetChange: (offset: number) => void;
}) {
  if (total <= PAGE_SIZE) {
    return <p className="muted small">{faNumber(total)} رکورد</p>;
  }
  return (
    <div className="pager">
      <span className="muted small">
        {faNumber(offset + 1)}–{faNumber(Math.min(offset + PAGE_SIZE, total))} از {faNumber(total)}
      </span>
      <div className="button-row">
        <button
          type="button"
          className="button button-ghost button-small"
          disabled={offset === 0}
          onClick={() => onOffsetChange(Math.max(0, offset - PAGE_SIZE))}
        >
          قبلی
        </button>
        <button
          type="button"
          className="button button-ghost button-small"
          disabled={offset + PAGE_SIZE >= total}
          onClick={() => onOffsetChange(offset + PAGE_SIZE)}
        >
          بعدی
        </button>
      </div>
    </div>
  );
}

function sum(buckets: CountBucket[]): number {
  return buckets.reduce((total, bucket) => total + bucket.count, 0);
}
