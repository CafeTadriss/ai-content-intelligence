"use client";

import Link from "next/link";
import { useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, LoadingBlock, PageHeader, SectionCard, InlineAlert } from "@/components/ui";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { faDate, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { Cycle, Page, WorkflowStartResponse } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function CyclesPage() {
  const cycles = useResource<Page<Cycle>>("cycles:all", () => apiGet<Page<Cycle>>("/cycles", { limit: 50 }));
  const [title, setTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function createCycle() {
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await apiPost<Cycle>("/cycles", { target_ai_count: 30, target_academic_count: 30 });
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
        subtitle="هر چرخه یک هفته تولید است: کشف ۶۰ کاندید، تأیید ۳۰ موضوع و تولید ۷۲ خروجی."
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <div className="grid-sidebar">
        <SectionCard title="ساخت چرخه تازه" description="هدف پیش‌فرض: ۳۰ هوش مصنوعی + ۳۰ آکادمیک">
          <Field label="نام یا یادداشت چرخه (اختیاری)" hint="فقط برای شناسایی در ذهن شما؛ در پایگاه داده ذخیره نمی‌شود.">
            <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="مثلاً هفته اول آذر" />
          </Field>
          <button type="button" className="button" onClick={createCycle} disabled={creating}>
            {creating ? "در حال ساخت…" : "ساخت چرخه ۳۰/۳۰"}
          </button>
          <p className="muted small">
            {title.trim() ? `یادداشت: ${title.trim()}` : "چرخه با تنظیمات استاندارد ساخته می‌شود."}
          </p>
        </SectionCard>

        <SectionCard title="راهنمای گام‌ها" description="ترتیب اجرای چرخه">
          <ol className="steps">
            <li><span>۱</span> کشف موضوع از کلیدواژه‌ها</li>
            <li><span>۲</span> تأیید دقیقاً ۱۵ + ۱۵ موضوع</li>
            <li><span>۳</span> انتخاب مستقل ۷ + ۷ ریلز و ۷ + ۷ بلندمدت</li>
            <li><span>۴</span> ساخت بریف پژوهشی برای ۳۰ موضوع</li>
            <li><span>۵</span> تولید ۷۲ خروجی فارسی</li>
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
