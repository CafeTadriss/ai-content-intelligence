"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Library, Search } from "lucide-react";

import {
  Badge,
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
import {
  CHANNEL_LABELS,
  CHANNEL_ORDER,
  faDate,
  faNumber,
  labelOf,
  PUBLICATION_STATUS_LABELS,
  STATUS_LABELS,
  statusTone,
} from "@/lib/format";
import type { ContentItem, Cycle, Page, QualitySummary } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const STATUS_OPTIONS = [
  "generated",
  "review",
  "approved",
  "rejected",
  "failed",
  "changes_requested",
];

export default function LibraryPage() {
  const cycles = useResource<Page<Cycle>>("library:cycles", () =>
    apiGet<Page<Cycle>>("/cycles", { limit: 30 }),
  );

  if (cycles.loading) return <LoadingBlock />;
  if (cycles.error) return <ErrorState message={cycles.error} retry={cycles.reload} />;

  const cycle = cycles.data?.items[0];
  if (!cycle) {
    return (
      <>
        <PageHeader title="کتابخانه محتوا" subtitle="همه خروجی‌های تولیدشده در یک نما." />
        <Card>
          <EmptyState
            title="محتوایی وجود ندارد"
            description="پس از تولید اولین محتوا در یک چرخه، کتابخانه اینجا پر می‌شود."
            action={<Link className="button" href="/cycles">مدیریت چرخه‌ها</Link>}
          />
        </Card>
      </>
    );
  }

  return <LibraryWorkspace cycles={cycles.data?.items ?? []} cycle={cycle} />;
}

function LibraryWorkspace({ cycles, cycle }: { cycles: Cycle[]; cycle: Cycle }) {
  const [cycleId, setCycleId] = useState(cycle.id);
  const [channel, setChannel] = useState("");
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");

  const items = useResource<Page<ContentItem>>(
    `library:${cycleId}:${channel}:${status}:${category}`,
    () =>
      apiGet<Page<ContentItem>>(`/cycles/${cycleId}/content/items`, {
        channel: channel || undefined,
        status: status || undefined,
        category: category || undefined,
        limit: 500,
      }),
  );
  const quality = useResource<QualitySummary>(`library:quality:${cycleId}`, () =>
    apiGet<QualitySummary>(`/cycles/${cycleId}/quality`),
  );

  const filtered = useMemo(() => {
    const list = items.data?.items ?? [];
    const query = search.trim().toLowerCase();
    if (!query) return list;
    return list.filter((item) =>
      [item.title, item.topic_title, item.body].some((value) =>
        (value ?? "").toLowerCase().includes(query),
      ),
    );
  }, [items.data, search]);

  const generated = filtered.filter((item) => item.status === "generated").length;
  const inReview = filtered.filter((item) => item.status === "review").length;
  const approved = filtered.filter((item) => item.status === "approved").length;
  const failed = filtered.filter((item) => item.status === "failed").length;
  const byChannel = CHANNEL_ORDER.map((key) => ({
    key,
    count: filtered.filter((item) => item.channel === key).length,
  }));

  function resetFilters() {
    setChannel("");
    setStatus("");
    setCategory("");
    setSearch("");
  }

  return (
    <>
      <PageHeader
        eyebrow="کتابخانه محتوا"
        title="کتابخانه محتوا"
        subtitle="جست‌وجو، فیلتر و بازبینی همه خروجی‌های کانال‌ها در چرخه انتخاب‌شده."
        actions={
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
        }
      />

      <div className="stat-grid stat-grid-4">
        <StatCard label="کل خروجی‌ها" value={faNumber(filtered.length)} tone="sky" hint="مطابق فیلترهای فعلی" />
        <StatCard label="تولیدشده" value={faNumber(generated)} tone="violet" hint="آماده بازبینی" />
        <StatCard label="در بازبینی/تأییدشده" value={faNumber(inReview + approved)} tone="green" hint={`${faNumber(approved)} مورد تأیید نهایی`} />
        <StatCard label="ناموفق" value={faNumber(failed)} tone="red" hint="نیازمند تلاش دوباره" />
      </div>

      {quality.data ? (
        <InlineAlert tone="info" title="خلاصه کنترل کیفیت این چرخه">
          {faNumber(quality.data.passed)} قبول · {faNumber(quality.data.failed)} نیازمند اصلاح ·{" "}
          {faNumber(quality.data.not_checked)} بررسی‌نشده
        </InlineAlert>
      ) : null}

      <Card className="filter-card">
        <div className="filters">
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
            <span className="field-label">وضعیت</span>
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">همه</option>
              {STATUS_OPTIONS.map((key) => (
                <option key={key} value={key}>
                  {STATUS_LABELS[key] ?? key}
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
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="عنوان، موضوع یا متن…"
              />
              <span className="icon-button" aria-hidden="true">
                <Search size={15} />
              </span>
            </div>
          </label>
          <button type="button" className="button button-ghost button-small" onClick={resetFilters}>
            پاک‌کردن فیلترها
          </button>
        </div>
      </Card>

      <div className="inline-stats">
        {byChannel.map((row) => (
          <div key={row.key}>
            <strong>{faNumber(row.count)}</strong>
            <span className="muted small">{CHANNEL_LABELS[row.key]}</span>
          </div>
        ))}
      </div>

      <SectionCard
        title="خروجی‌های محتوا"
        description="برای ویرایش، بازبینی، کنترل کیفیت و استودیو تصویر، صفحه جزئیات هر مورد را باز کنید."
      >
        {items.loading ? <LoadingBlock label="در حال خواندن کتابخانه…" /> : null}
        {items.error ? <ErrorState message={items.error} retry={items.reload} /> : null}
        {!items.loading && filtered.length === 0 ? (
          <EmptyState
            title="موردی یافت نشد"
            description="فیلترها را تغییر دهید یا چرخه دیگری را انتخاب کنید."
            action={
              <button type="button" className="button button-ghost" onClick={resetFilters}>
                پاک‌کردن فیلترها
              </button>
            }
          />
        ) : null}
        {filtered.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>عنوان</th>
                  <th>موضوع</th>
                  <th>کانال</th>
                  <th>دسته</th>
                  <th>وضعیت</th>
                  <th>کیفیت</th>
                  <th>انتشار</th>
                  <th>به‌روزرسانی</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {filtered.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Link className="table-link" href={`/cycles/${cycleId}/content/${item.id}`}>
                        {item.title || item.topic_title}
                      </Link>
                      {item.error_message ? (
                        <p className="small muted clamp-1">{item.error_message}</p>
                      ) : null}
                    </td>
                    <td className="small clamp-1">{item.topic_title}</td>
                    <td>
                      <Badge tone={item.channel === "telegram" ? "sky" : item.channel === "blog" ? "amber" : "violet"}>
                        {CHANNEL_LABELS[item.channel] ?? item.channel}
                      </Badge>
                    </td>
                    <td className="small">{item.category_name}</td>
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
                    <td className="small">{labelOf(PUBLICATION_STATUS_LABELS, item.publication_status)}</td>
                    <td className="small">{faDate(item.updated_at)}</td>
                    <td>
                      <Link className="button button-small button-ghost" href={`/cycles/${cycleId}/content/${item.id}`}>
                        بازکردن
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {filtered.length > 0 ? (
          <p className="muted small">
            <Library size={14} aria-hidden="true" /> {faNumber(filtered.length)} مورد نمایش داده شده است.
          </p>
        ) : null}
      </SectionCard>
    </>
  );
}
