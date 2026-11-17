"use client";

import { useState } from "react";

import { Badge, EmptyState, ErrorState, LoadingBlock, SectionCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { faDate, faNumber, TOOL_HEALTH_LABELS, toolHealthTone } from "@/lib/format";
import type { ToolHealthItem, ToolHealthResponse } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export function ToolHealthPanel() {
  const [live, setLive] = useState(false);
  const health = useResource<ToolHealthResponse>(`tool-health:${live ? "live" : "config"}`, () =>
    apiGet<ToolHealthResponse>("/tools/health", { live }),
  );

  const summary = health.data?.summary;

  return (
    <SectionCard
      title="سلامت ابزارها"
      description="بررسی تنظیمات و اتصال ابزارهای بیرونی؛ بررسی زنده یک درخواست کوچک به هر سرویس می‌فرستد."
      action={
        <div className="header-actions">
          <Badge tone={live ? "amber" : "neutral"}>{live ? "بررسی زنده" : "بررسی تنظیمات"}</Badge>
          <button
            type="button"
            className="button button-small button-ghost"
            onClick={() => setLive((current) => !current)}
            disabled={health.loading}
          >
            {health.loading ? "در حال بررسی…" : live ? "بررسی سریع تنظیمات" : "بررسی زنده"}
          </button>
        </div>
      }
    >
      {health.loading ? <LoadingBlock label="در حال خواندن سلامت ابزارها…" /> : null}
      {health.error ? <ErrorState message={health.error} retry={health.reload} /> : null}
      {!health.loading && !health.error && health.data && health.data.tools.length === 0 ? (
        <EmptyState title="ابزاری ثبت نشده" />
      ) : null}

      {summary ? (
        <div className="health-summary">
          <span className="health-pill tone-green">{faNumber(summary.ok)} سالم</span>
          <span className="health-pill tone-amber">{faNumber(summary.degraded)} ناقص</span>
          <span className="health-pill tone-violet">{faNumber(summary.not_configured)} تنظیم‌نشده</span>
          <span className="health-pill tone-red">{faNumber(summary.unavailable)} در دسترس نیست</span>
        </div>
      ) : null}

      {health.data ? (
        <div className="tool-health-grid">
          {health.data.tools.map((tool) => (
            <ToolHealthCard key={tool.key} tool={tool} />
          ))}
        </div>
      ) : null}

      {health.data ? (
        <p className="muted tiny">آخرین بررسی: {faDate(health.data.generated_at)}</p>
      ) : null}
    </SectionCard>
  );
}

function ToolHealthCard({ tool }: { tool: ToolHealthItem }) {
  const metaEntries = Object.entries(tool.metadata).filter(([, value]) => value !== null && value !== undefined && value !== "");
  return (
    <article className={`tool-health-card tone-${toolHealthTone(tool.status)}`}>
      <div className="tool-health-head">
        <span className="tool-health-dot" aria-hidden="true" />
        <strong>{tool.name}</strong>
        <Badge tone={toolHealthTone(tool.status)}>{TOOL_HEALTH_LABELS[tool.status] ?? tool.status}</Badge>
      </div>
      <p className="muted small">{tool.detail}</p>
      <div className="tool-health-meta">
        {tool.latency_ms !== null ? <span className="mono tiny">{faNumber(tool.latency_ms)} ms</span> : null}
        {metaEntries.slice(0, 3).map(([key, value]) => (
          <span className="mono tiny" key={key}>
            {key}: {formatMeta(value)}
          </span>
        ))}
      </div>
    </article>
  );
}

function formatMeta(value: unknown): string {
  if (Array.isArray(value)) return value.map(String).join("، ");
  if (typeof value === "boolean") return value ? "بله" : "خیر";
  if (typeof value === "object" && value !== null) return JSON.stringify(value);
  return String(value);
}
