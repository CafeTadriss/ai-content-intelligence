"use client";

import { useState } from "react";

import { Badge, EmptyState, ErrorState, LoadingBlock, SectionCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { faDate, faNumber } from "@/lib/format";
import type { ToolDescriptor, ToolExecutionsPage } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const AREA_LABELS: Record<string, string> = {
  discovery: "کشف",
  research: "پژوهش",
  content: "محتوا",
  images: "تصویر",
  publishing: "انتشار",
  infra: "زیرساخت",
};

const TOOL_LABELS: Record<string, string> = {
  web_search: "جست‌وجوی وب",
  youtube_search: "جست‌وجوی یوتیوب",
  youtube_lookup: "اطلاعات یوتیوب",
  rss_fetch: "فید RSS",
  web_fetch: "دریافت صفحه",
  content_extract: "استخراج متن",
  llm_generate: "مدل زبانی",
  image_generate: "تولید تصویر",
  telegram_publish: "انتشار تلگرام",
};

const STATUS_FILTERS = [
  { value: "", label: "همه" },
  { value: "success", label: "موفق" },
  { value: "failed", label: "ناموفق" },
] as const;

const PAGE_SIZE = 20;

export function ToolRegistryPanel() {
  const registry = useResource<ToolDescriptor[]>("tools:registry", () => apiGet<ToolDescriptor[]>("/tools"));

  return (
    <SectionCard
      title="رجیستری ابزارها"
      description="هر ابزار بیرونی که چرخه استفاده می‌کند؛ ستون «تنظیم‌شده» نشان می‌دهد پیش‌نیاز آن (مثل کلید API) آماده است یا نه."
    >
      {registry.loading ? <LoadingBlock label="در حال خواندن رجیستری…" /> : null}
      {registry.error ? <ErrorState message={registry.error} retry={registry.reload} /> : null}
      {registry.data && registry.data.length === 0 ? <EmptyState title="ابزاری ثبت نشده" /> : null}
      {registry.data && registry.data.length > 0 ? (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>ابزار</th>
                <th>حوزه</th>
                <th>ارائه‌دهنده</th>
                <th>پیش‌نیاز</th>
                <th>وضعیت</th>
              </tr>
            </thead>
            <tbody>
              {registry.data.map((tool) => (
                <tr key={tool.key}>
                  <td>
                    <strong className="small">{tool.title}</strong>
                    <p className="mono tiny muted" dir="ltr">
                      {tool.key}
                    </p>
                  </td>
                  <td className="small">{AREA_LABELS[tool.area] ?? tool.area}</td>
                  <td className="small mono" dir="ltr">
                    {tool.provider ?? "—"}
                  </td>
                  <td className="small mono" dir="ltr">
                    {tool.requires_config ?? "—"}
                  </td>
                  <td>
                    <Badge tone={tool.configured ? "green" : "amber"}>
                      {tool.configured ? "آماده" : "تنظیم‌نشده"}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </SectionCard>
  );
}

export function ToolExecutionsPanel() {
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [toolFilter, setToolFilter] = useState<string>("");
  const [offset, setOffset] = useState(0);

  const registry = useResource<ToolDescriptor[]>("tools:registry:filters", () => apiGet<ToolDescriptor[]>("/tools"));
  const executions = useResource<ToolExecutionsPage>(
    `tools:executions:${statusFilter}:${toolFilter}:${offset}`,
    () =>
      apiGet<ToolExecutionsPage>("/tools/executions", {
        status: statusFilter || undefined,
        tool: toolFilter || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
  );

  const data = executions.data;
  const total = data?.total ?? 0;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);

  return (
    <SectionCard
      title="گزارش اجرای ابزارها"
      description="یک ردیف برای هر فراخوانی بیرونی؛ خلاصه‌ها محدود و بدون هیچ کلید یا محتوای خام ذخیره می‌شوند."
    >
      <div className="filters">
        <label className="field">
          <span className="field-label">ابزار</span>
          <select
            value={toolFilter}
            onChange={(event) => {
              setToolFilter(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">همه</option>
            {(registry.data ?? []).map((tool) => (
              <option key={tool.key} value={tool.key}>
                {TOOL_LABELS[tool.key] ?? tool.key}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field-label">وضعیت</span>
          <select
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value);
              setOffset(0);
            }}
          >
            {STATUS_FILTERS.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {executions.loading ? <LoadingBlock label="در حال خواندن گزارش…" /> : null}
      {executions.error ? <ErrorState message={executions.error} retry={executions.reload} /> : null}
      {data && data.items.length === 0 ? (
        <EmptyState
          title="فراخوانی‌ای ثبت نشده"
          description="با اجرای کشف یا پژوهش، گزارش‌ها این‌جا نمایش داده می‌شوند."
        />
      ) : null}
      {data && data.items.length > 0 ? (
        <>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>زمان</th>
                  <th>ابزار</th>
                  <th>ارائه‌دهنده</th>
                  <th>عامل</th>
                  <th>ورودی</th>
                  <th>مدت</th>
                  <th>وضعیت</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr key={row.id}>
                    <td className="small">{faDate(row.created_at)}</td>
                    <td>{TOOL_LABELS[row.tool] ?? row.tool}</td>
                    <td className="small mono" dir="ltr">
                      {row.provider ?? "—"}
                    </td>
                    <td className="small">{row.agent ?? "—"}</td>
                    <td className="small mono" dir="ltr">
                      {primaryInput(row.input_summary)}
                    </td>
                    <td className="small mono">
                      {row.duration_ms != null ? `${faNumber(Math.round(row.duration_ms))}ms` : "—"}
                    </td>
                    <td>
                      {row.status === "failed" ? (
                        <>
                          <Badge tone="red">ناموفق</Badge>
                          {row.error ? (
                            <p className="tiny muted" dir="ltr">
                              {row.error.slice(0, 120)}
                            </p>
                          ) : null}
                        </>
                      ) : (
                        <Badge tone="green">موفق</Badge>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="inline-between muted small">
            <span>
              {faNumber(offset + 1)}–{faNumber(pageEnd)} از {faNumber(total)}
            </span>
            <div className="button-row">
              <button
                type="button"
                className="button button-small button-ghost"
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0}
              >
                قبلی
              </button>
              <button
                type="button"
                className="button button-small button-ghost"
                onClick={() => setOffset(offset + PAGE_SIZE)}
                disabled={pageEnd >= total}
              >
                بعدی
              </button>
            </div>
          </div>
        </>
      ) : null}
    </SectionCard>
  );
}

function primaryInput(summary: Record<string, unknown>): string {
  const candidate =
    summary.query ??
    summary.url ??
    summary.feed_url ??
    (typeof summary.task === "string" ? summary.task : null);
  return typeof candidate === "string" && candidate ? candidate : "—";
}
