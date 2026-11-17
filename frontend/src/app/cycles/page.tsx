"use client";

import Link from "next/link";
import { useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, LoadingBlock, PageHeader, SectionCard, InlineAlert } from "@/components/ui";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { faDate, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { Cycle, Page, RuntimeLimits, WorkflowStartResponse } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function CyclesPage() {
  const cycles = useResource<Page<Cycle>>("cycles:all", () => apiGet<Page<Cycle>>("/cycles", { limit: 50 }));
  const limits = useResource<RuntimeLimits>("runtime-limits", () => apiGet<RuntimeLimits>("/writer-config/limits"));
  const values = limits.data?.values ?? {};
  const discoveryAi = values.discovery_target_ai ?? 0;
  const discoveryAcademic = values.discovery_target_academic ?? 0;
  const approvalAi = values.approval_target_ai ?? 0;
  const approvalAcademic = values.approval_target_academic ?? 0;
  const reelsAi = values.reels_target_ai ?? 0;
  const reelsAcademic = values.reels_target_academic ?? 0;
  const longAi = values.long_form_target_ai ?? 0;
  const longAcademic = values.long_form_target_academic ?? 0;
  const hasLimits = limits.data !== null;
  const [title, setTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function createCycle() {
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      // An empty body lets the backend copy the current runtime targets, so a
      // cycle created after editing writer limits never falls back to 30/30.
      const created = await apiPost<Cycle>("/cycles", {});
      setNotice(`چرخه ${created.id.slice(0, 8)} ساخته شد.`);
      setTitle("");
      cycles.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setCreating(false);
    }
  }

  async function startDiscovery(cycle: Cycle) {
    setError(null);
    setNotice(null);
    try {
      const started = await apiPost<WorkflowStartResponse>(`/cycles/${cycle.id}/discovery/start`);
      setNotice(`کشف موضوع آغاز شد (وضعیت: ${started.status}).`);
      cycles.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <>
      <PageHeader
        title="چرخه‌های محتوا"
        subtitle={
          hasLimits
            ? `هر چرخه با هدف‌های فعلی ساخته می‌شود: کشف ${faNumber(discoveryAi)} + ${faNumber(discoveryAcademic)}، تأیید ${faNumber(approvalAi)} + ${faNumber(approvalAcademic)}.`
            : "هر چرخه یک هفته تولید است؛ هدف‌ها از تنظیمات نویسنده خوانده می‌شوند."
        }
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <div className="grid-sidebar">
        <SectionCard
          title="ساخت چرخه تازه"
          description={
            hasLimits
              ? `هدف فعلی: ${faNumber(discoveryAi)} هوش مصنوعی + ${faNumber(discoveryAcademic)} آکادمیک`
              : "هدف‌ها از تنظیمات نویسنده خوانده می‌شوند."
          }
        >
          <Field label="نام یا یادداشت چرخه (اختیاری)" hint="فقط برای شناسایی در ذهن شما؛ در پایگاه داده ذخیره نمی‌شود.">
            <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="مثلاً هفته اول آذر" />
          </Field>
          <button type="button" className="button" onClick={createCycle} disabled={creating}>
            {creating ? "در حال ساخت…" : "ساخت چرخه با هدف‌های فعلی"}
          </button>
          <p className="muted small">
            {title.trim() ? `یادداشت: ${title.trim()}` : "چرخه با تنظیمات فعلی نویسنده ساخته می‌شود."}
          </p>
        </SectionCard>

        <SectionCard title="راهنمای گام‌ها" description="ترتیب اجرای چرخه">
          <ol className="steps">
            <li><span>۱</span> کشف {faNumber(discoveryAi)} + {faNumber(discoveryAcademic)} کاندید موضوع</li>
            <li><span>۲</span> تأیید {faNumber(approvalAi)} + {faNumber(approvalAcademic)} موضوع</li>
            <li><span>۳</span> انتخاب {faNumber(reelsAi)} + {faNumber(reelsAcademic)} ریلز و {faNumber(longAi)} + {faNumber(longAcademic)} بلندمدت</li>
            <li><span>۴</span> ساخت بریف پژوهشی برای موضوعات تأییدشده</li>
            <li><span>۵</span> تولید خروجی فارسی کانال‌ها</li>
            <li><span>۶</span> کنترل کیفیت، بازبینی و خروجی</li>
          </ol>
        </SectionCard>
      </div>

      <SectionCard title="همه چرخه‌ها" description="وضعیت هر چرخه و دسترسی سریع به مراحل">
        {cycles.loading ? <LoadingBlock /> : null}
        {cycles.error ? <ErrorState message={cycles.error} retry={cycles.reload} /> : null}
        {cycles.data && cycles.data.items.length === 0 ? (
          <EmptyState title="چرخه‌ای وجود ندارد" description="از فرم بالا اولین چرخه را بسازید." />
        ) : null}
        {cycles.data && cycles.data.items.length > 0 ? (
          <div className="cycle-list">
            {cycles.data.items.map((cycle) => (
              <Card key={cycle.id} className="cycle-card">
                <div className="cycle-card-head">
                  <div>
                    <span className="mono muted small">#{cycle.id.slice(0, 8)}</span>
                    <h3>چرخه {faDate(cycle.created_at)}</h3>
                  </div>
                  <Badge tone={statusTone(cycle.status)}>{labelOf(STATUS_LABELS, cycle.status)}</Badge>
                </div>
                <div className="cycle-meta">
                  <span>هدف: {faNumber(cycle.target_ai_count)} + {faNumber(cycle.target_academic_count)}</span>
                  <span>شروع: {faDate(cycle.started_at)}</span>
                  {cycle.error_message ? <span className="tone-red">{cycle.error_message}</span> : null}
                </div>
                <div className="cycle-actions">
                  <Link className="button button-ghost" href={`/cycles/${cycle.id}/discovery`}>
                    کشف موضوع
                  </Link>
                  <Link className="button button-ghost" href={`/cycles/${cycle.id}/topics`}>
                    موضوعات
                  </Link>
                  <button
                    type="button"
                    className="button button-small"
                    onClick={() => startDiscovery(cycle)}
                    disabled={cycle.status === "running"}
                  >
                    {cycle.status === "running" ? "در حال اجرا" : "شروع کشف"}
                  </button>
                </div>
              </Card>
            ))}
          </div>
        ) : null}
      </SectionCard>
    </>
  );
}
