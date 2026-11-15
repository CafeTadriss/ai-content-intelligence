"use client";

import { useEffect, useRef, useState } from "react";

import { Badge, Field, InlineAlert, SectionCard, StatCard } from "@/components/ui";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { isTerminalRunStatus, readDiscoveryStats } from "@/lib/discovery";
import {
  DISCOVERY_SOURCE_LABELS,
  DISCOVERY_SOURCE_ORDER,
  faDate,
  faNumber,
  labelOf,
  STATUS_LABELS,
  statusTone,
  TRIGGER_LABELS,
} from "@/lib/format";
import type { DiscoveryRun, DiscoverySettings } from "@/lib/types";

const POLL_INTERVAL_MS = 3000;

function initialSources(): Record<string, boolean> {
  const sources: Record<string, boolean> = {};
  for (const key of DISCOVERY_SOURCE_ORDER) sources[key] = true;
  return sources;
}

export function RunPanel({
  categories,
  onRunSettled,
}: {
  categories: DiscoverySettings[];
  onRunSettled: () => void;
}) {
  const [categoryId, setCategoryId] = useState("");
  const [sources, setSources] = useState<Record<string, boolean>>(initialSources);
  const [run, setRun] = useState<DiscoveryRun | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);

  const settledRef = useRef(onRunSettled);
  settledRef.current = onRunSettled;

  const selectedSources = DISCOVERY_SOURCE_ORDER.filter((key) => sources[key]);
  const hasSources = selectedSources.length > 0;
  const running = run !== null && !isTerminalRunStatus(run.status);

  const runId = run?.id ?? null;

  useEffect(() => {
    if (!runId || !running) return undefined;

    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    async function poll() {
      if (cancelled) return;
      try {
        const latest = await apiGet<DiscoveryRun>(`/discovery/runs/${runId}`);
        if (cancelled) return;
        setRun(latest);
        if (isTerminalRunStatus(latest.status)) {
          setPollError(null);
          settledRef.current();
          return;
        }
      } catch (caught) {
        if (cancelled) return;
        setPollError(errorMessage(caught));
        return;
      }
      if (cancelled) return;
      timer = setTimeout(poll, POLL_INTERVAL_MS);
    }

    timer = setTimeout(poll, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      if (timer !== null) clearTimeout(timer);
    };
  }, [runId, running]);

  async function submit() {
    if (!hasSources || submitting || running) return;
    setSubmitting(true);
    setSubmitError(null);
    setPollError(null);
    try {
      const created = await apiPost<DiscoveryRun>("/discovery/runs", {
        category_ids: categoryId ? [categoryId] : [],
        sources: [...selectedSources],
        trigger: "manual",
      });
      setRun(created);
      if (isTerminalRunStatus(created.status)) settledRef.current();
    } catch (caught) {
      setSubmitError(errorMessage(caught));
    } finally {
      setSubmitting(false);
    }
  }

  function resetLivePanel() {
    setRun(null);
    setPollError(null);
    setSubmitError(null);
  }

  const stats = run ? readDiscoveryStats(run.stats) : null;

  return (
    <SectionCard
      title="اجرای کشف"
      description="اجرای دستی برای همه دسته‌های فعال یا یک دسته مشخص"
      action={
        run ? (
          <Badge tone={statusTone(run.status)}>{labelOf(STATUS_LABELS, run.status)}</Badge>
        ) : undefined
      }
    >
      <div aria-busy={running} className="stack">
        <Field label="دسته" hint="با انتخاب «همه دسته‌های فعال»، تنظیمات هر دسته جداگانه اعمال می‌شود.">
          <select value={categoryId} onChange={(event) => setCategoryId(event.target.value)}>
            <option value="">همه دسته‌های فعال</option>
            {categories.map((category) => (
              <option key={category.category_id} value={category.category_id}>
                {category.category_name}
                {category.enabled ? "" : " (کشف غیرفعال)"}
              </option>
            ))}
          </select>
        </Field>

        <fieldset className="source-set">
          <legend>منابع این اجرا</legend>
          <div className="check-grid">
            {DISCOVERY_SOURCE_ORDER.map((key) => (
              <label className="check-row" key={key}>
                <input
                  type="checkbox"
                  checked={sources[key] ?? true}
                  onChange={(event) =>
                    setSources((current) => ({ ...current, [key]: event.target.checked }))
                  }
                />
                <span>{DISCOVERY_SOURCE_LABELS[key] ?? key}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {hasSources ? null : <p className="muted small">حداقل یک منبع را انتخاب کنید.</p>}

        <div className="button-row">
          <button
            type="button"
            className="button"
            onClick={submit}
            disabled={!hasSources || submitting || running}
          >
            {submitting ? "در حال شروع…" : "شروع کشف"}
          </button>
          {run && !running ? (
            <button type="button" className="button button-ghost" onClick={resetLivePanel}>
              اجرای جدید
            </button>
          ) : null}
        </div>

        <div aria-live="polite" className="stack">
          {submitError ? (
            <InlineAlert tone="error" title="شروع کشف انجام نشد">
              {submitError}
            </InlineAlert>
          ) : null}
          {pollError ? (
            <InlineAlert tone="error" title="تازه‌سازی وضعیت اجرا متوقف شد">
              {pollError}
              <p className="small">ممکن است اجرا هنوز در سرور در جریان باشد؛ صفحه را دوباره بارگذاری کنید.</p>
            </InlineAlert>
          ) : null}
          {run ? (
            <div className="stack">
              <div className="inline-between">
                <span className="mono small">{run.label}</span>
                <div className="header-actions">
                  <Badge tone={statusTone(run.status)}>{labelOf(STATUS_LABELS, run.status)}</Badge>
                  <Badge tone="neutral">{labelOf(TRIGGER_LABELS, run.trigger)}</Badge>
                </div>
              </div>
              {stats ? (
                <>
                  <div className="stat-grid stat-grid-3">
                    <StatCard label="ساخته‌شده" value={stats.totals.created} tone="green" />
                    <StatCard label="تکراری" value={stats.totals.duplicates} tone="neutral" />
                    <StatCard
                      label="ناموفق"
                      value={stats.totals.failed}
                      tone={stats.totals.failed > 0 ? "red" : "neutral"}
                    />
                  </div>
                  <div className="inline-stats">
                    <span>واحد سهمیه: {faNumber(stats.quotaUnits)}</span>
                    <span>غنی‌سازی موفق: {faNumber(stats.enrichmentUsed)}</span>
                    <span>غنی‌سازی ناموفق: {faNumber(stats.enrichmentFailed)}</span>
                  </div>
                </>
              ) : null}
              <div className="inline-stats">
                <span>شروع: {faDate(run.started_at)}</span>
                <span>پایان: {faDate(run.completed_at)}</span>
              </div>
              {running ? <p className="muted small">در حال به‌روزرسانی هر ۳ ثانیه…</p> : null}
            </div>
          ) : null}
        </div>
      </div>
    </SectionCard>
  );
}
