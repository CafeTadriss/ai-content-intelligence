import type { ReactNode } from "react";

import { faNumber } from "@/lib/format";

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  eyebrow?: string;
}) {
  return (
    <header className="page-header">
      <div>
        {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
        <h1>{title}</h1>
        {subtitle ? <p className="page-subtitle">{subtitle}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </header>
  );
}

export function Card({
  children,
  className = "",
  as: Tag = "section",
}: {
  children: ReactNode;
  className?: string;
  as?: "section" | "article" | "div";
}) {
  return <Tag className={`card ${className}`.trim()}>{children}</Tag>;
}

export function SectionCard({
  title,
  description,
  action,
  children,
  className = "",
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <Card className={className}>
      <div className="card-head">
        <div>
          <h2>{title}</h2>
          {description ? <p className="muted small">{description}</p> : null}
        </div>
        {action ? <div>{action}</div> : null}
      </div>
      <div className="card-body">{children}</div>
    </Card>
  );
}

export function StatCard({
  label,
  value,
  hint,
  tone = "neutral",
  progress,
}: {
  label: string;
  value: string | number;
  hint?: string;
  tone?: "neutral" | "green" | "amber" | "red" | "sky" | "rose" | "violet";
  progress?: { current: number; total: number };
}) {
  return (
    <div className={`stat-card tone-${tone}`}>
      <p className="stat-label">{label}</p>
      <p className="stat-value">{typeof value === "number" ? faNumber(value) : value}</p>
      {progress ? <ProgressBar current={progress.current} total={progress.total} compact /> : null}
      {hint ? <p className="stat-hint">{hint}</p> : null}
    </div>
  );
}

export function ProgressBar({
  current,
  total,
  compact = false,
  tone = "accent",
}: {
  current: number;
  total: number;
  compact?: boolean;
  tone?: "accent" | "green" | "amber" | "red" | "sky";
}) {
  const percent = total > 0 ? Math.min(100, Math.round((current / total) * 100)) : 0;
  return (
    <div className={`progress ${compact ? "is-compact" : ""}`.trim()}>
      <div
        className={`progress-fill tone-${tone}`}
        style={{ width: `${percent}%` }}
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={current}
        aria-label={`${faNumber(current)} از ${faNumber(total)}`}
      />
    </div>
  );
}

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "green" | "amber" | "red" | "sky" | "rose" | "violet";
}) {
  return <span className={`badge tone-${tone}`}>{children}</span>;
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-mark" aria-hidden="true">
        ◌
      </span>
      <h3>{title}</h3>
      {description ? <p>{description}</p> : null}
      {action}
    </div>
  );
}

export function Skeleton({ lines = 3, className = "" }: { lines?: number; className?: string }) {
  const widths = ["w-45", "w-90", "w-70", "w-90", "w-30"];
  return (
    <div className={`skeleton-stack ${className}`.trim()} aria-hidden="true">
      {Array.from({ length: lines }, (_, index) => (
        <span key={index} className={`skeleton skeleton-line ${widths[index % widths.length]}`} />
      ))}
    </div>
  );
}

export function LoadingBlock({ label = "در حال بارگذاری…" }: { label?: string }) {
  return (
    <div className="loading-block" role="status" aria-live="polite">
      <Skeleton lines={3} />
      <span className="muted small">{label}</span>
    </div>
  );
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="error-state" role="alert">
      <strong>بارگذاری انجام نشد</strong>
      <p>{message}</p>
      {retry ? (
        <button type="button" className="button button-ghost" onClick={retry}>
          تلاش دوباره
        </button>
      ) : null}
    </div>
  );
}

export function InlineAlert({
  tone = "info",
  title,
  children,
}: {
  tone?: "info" | "success" | "warning" | "error";
  title?: string;
  children: ReactNode;
}) {
  return (
    <div className={`inline-alert tone-${tone}`} role={tone === "error" ? "alert" : "status"}>
      {title ? <strong>{title}</strong> : null}
      <div>{children}</div>
    </div>
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

export function KeyValue({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="key-value">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
