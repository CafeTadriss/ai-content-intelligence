"use client";

import { useState } from "react";

import { Badge, EmptyState, ErrorState, InlineAlert, LoadingBlock, SectionCard } from "@/components/ui";
import { apiPost, errorMessage } from "@/lib/api";
import { readSkipReason } from "@/lib/discovery";
import {
  faDate,
  faNumber,
  labelOf,
  SKIP_REASON_LABELS,
  STATUS_LABELS,
  statusTone,
} from "@/lib/format";
import type { RunDueResponse, ScheduleOverview } from "@/lib/types";

function textField(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

export function SchedulePanel({
  schedule,
  loading,
  error,
  reload,
  onAfterRunDue,
}: {
  schedule: ScheduleOverview | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
  onAfterRunDue: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<RunDueResponse | null>(null);
  const [runError, setRunError] = useState<string | null>(null);

  async function runDue() {
    setBusy(true);
    setRunError(null);
    try {
      const response = await apiPost<RunDueResponse>("/discovery/schedule/run-due");
      setResult(response);
      onAfterRunDue();
    } catch (caught) {
      setRunError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function skippedName(skip: Record<string, unknown>): string {
    const categoryId = textField(skip.category_id);
    const name = categoryId
      ? schedule?.categories.find((category) => category.category_id === categoryId)?.category_name
      : null;
    return name ?? textField(skip.category_slug) ?? "—";
  }

  return (
    <SectionCard
      title="زمان‌بندی"
      description="وضعیت سررسید دسته‌ها بر اساس آخرین اجرا و فاصله تنظیم‌شده"
      action={
        <button type="button" className="button button-small" onClick={runDue} disabled={busy}>
          {busy ? "در حال اجرا…" : "اجرای موارد سررسید"}
        </button>
      }
    >
      {loading ? <LoadingBlock label="در حال خواندن زمان‌بندی…" /> : null}
      {error ? <ErrorState message={error} retry={reload} /> : null}

      {!loading && !error && schedule && schedule.categories.length === 0 ? (
        <EmptyState title="دسته فعالی وجود ندارد" description="برای زمان‌بندی کشف، ابتدا یک دسته فعال بسازید." />
      ) : null}

      {schedule && schedule.categories.length > 0 ? (
        <div className="table-wrap">
          <table className="data-table" aria-label="زمان‌بندی کشف خودکار">
            <thead>
              <tr>
                <th>دسته</th>
                <th>وضعیت</th>
                <th>آخرین اجرا</th>
                <th>اجرای بعدی</th>
                <th>سررسید</th>
                <th>اجرای فعال</th>
              </tr>
            </thead>
            <tbody>
              {schedule.categories.map((category) => (
                <tr key={category.category_id}>
                  <td>
                    <strong>{category.category_name}</strong>
                  </td>
                  <td>
                    <Badge tone={category.enabled ? "green" : "neutral"}>
                      {category.enabled ? "فعال" : "غیرفعال"}
                    </Badge>
                  </td>
                  <td className="small">{faDate(category.last_run_at)}</td>
                  <td className="small">{faDate(category.next_run_at)}</td>
                  <td>
                    <Badge tone={category.due ? "amber" : "neutral"}>
                      {category.due ? "سررسید" : "سررسید نشده"}
                    </Badge>
                  </td>
                  <td>
                    {category.active_run_id ? (
                      <Badge tone="sky">در حال اجرا</Badge>
                    ) : (
                      <span className="muted small">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <div aria-live="polite" className="stack">
        {runError ? (
          <InlineAlert tone="error" title="اجرای موارد سررسید انجام نشد">
            {runError}
          </InlineAlert>
        ) : null}
        {result ? (
          <InlineAlert
            tone={result.runs.length > 0 ? "success" : "info"}
            title="نتیجه اجرای موارد سررسید"
          >
            <p>
              {result.runs.length > 0
                ? `${faNumber(result.runs.length)} اجرا شروع شد.`
                : "هیچ دسته‌ای برای اجرا انتخاب نشد."}
            </p>
            {result.runs.length > 0 ? (
              <ul>
                {result.runs.map((run) => (
                  <li key={run.id}>
                    <span className="mono">{run.label}</span>{" "}
                    <Badge tone={statusTone(run.status)}>{labelOf(STATUS_LABELS, run.status)}</Badge>
                  </li>
                ))}
              </ul>
            ) : null}
            {result.skipped.length > 0 ? (
              <ul>
                {result.skipped.map((skip, index) => {
                  const reason = readSkipReason(skip.reason);
                  return (
                    <li key={`${textField(skip.category_id) ?? "skip"}-${index}`}>
                      {skippedName(skip)} — {reason ? labelOf(SKIP_REASON_LABELS, reason) : "دلیل نامشخص"}
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </InlineAlert>
        ) : null}
      </div>

      <p className="muted small">
        زمان‌بندی خودکار در سرور به‌صورت اختیاری فعال می‌شود؛ این دکمه اجرای دستی موارد سررسید است.
      </p>
    </SectionCard>
  );
}
