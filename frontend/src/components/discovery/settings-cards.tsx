"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Badge, Field, InlineAlert, SectionCard } from "@/components/ui";
import { apiPut, errorMessage } from "@/lib/api";
import { frequencyHours } from "@/lib/discovery";
import {
  DISCOVERY_SOURCE_LABELS,
  DISCOVERY_SOURCE_ORDER,
  faDate,
  faNumber,
  FREQUENCY_LABELS,
} from "@/lib/format";
import type { DiscoverySettings, DiscoverySettingsUpdate } from "@/lib/types";

type Frequency = "daily" | "weekly" | "monthly";

interface SettingsForm {
  enabled: boolean;
  languages: string;
  domains: string;
  sources: Record<string, boolean>;
  frequency: Frequency;
  intervalHours: string;
  maxResults: string;
  lookbackDays: string;
}

function readFrequency(value: string): Frequency {
  if (value === "daily" || value === "weekly" || value === "monthly") return value;
  return "weekly";
}

function parseList(value: string): string[] {
  const seen = new Set<string>();
  const items: string[] = [];
  for (const part of value.split(",")) {
    const item = part.trim();
    if (!item || seen.has(item)) continue;
    seen.add(item);
    items.push(item);
  }
  return items;
}

function toInt(value: string, fallback: number): number {
  const parsed = Number.parseInt(value, 10);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function formFromSetting(setting: DiscoverySettings): SettingsForm {
  const sources: Record<string, boolean> = {};
  for (const key of DISCOVERY_SOURCE_ORDER) {
    sources[key] = setting.sources[key]?.enabled ?? true;
  }
  return {
    enabled: setting.enabled,
    languages: setting.languages.join(", "),
    domains: setting.domains.join(", "),
    sources,
    frequency: readFrequency(setting.schedule.frequency),
    intervalHours: String(setting.schedule.interval_hours),
    maxResults: String(setting.max_results),
    lookbackDays: String(setting.lookback_days),
  };
}

export function SettingsCards({ settings }: { settings: DiscoverySettings[] }) {
  if (settings.length === 0) {
    return (
      <SectionCard title="تنظیمات کشف" description="هر دسته فعال یک کارت تنظیمات دارد.">
        <p className="muted small">دسته فعالی برای تنظیم کشف وجود ندارد.</p>
      </SectionCard>
    );
  }

  return (
    <div className="stack">
      {settings.map((setting) => (
        <SettingsCard key={setting.category_id} setting={setting} />
      ))}
    </div>
  );
}

function SettingsCard({ setting }: { setting: DiscoverySettings }) {
  const [form, setForm] = useState<SettingsForm>(() => formFromSetting(setting));
  // The PUT response is authoritative until the resource reloads.
  const [saved, setSaved] = useState<DiscoverySettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setForm(formFromSetting(setting));
    setSaved(null);
    setNotice(null);
    setError(null);
  }, [setting]);

  const display = saved ?? setting;

  function update(patch: Partial<SettingsForm>) {
    setForm((current) => ({ ...current, ...patch }));
    setNotice(null);
    setError(null);
  }

  function updateSource(key: string, enabled: boolean) {
    setForm((current) => ({ ...current, sources: { ...current.sources, [key]: enabled } }));
    setNotice(null);
    setError(null);
  }

  async function save() {
    setSaving(true);
    setNotice(null);
    setError(null);

    const payload: DiscoverySettingsUpdate = {
      enabled: form.enabled,
      languages: parseList(form.languages),
      sources: Object.fromEntries(
        DISCOVERY_SOURCE_ORDER.map((key) => [key, { enabled: form.sources[key] ?? true }]),
      ),
      domains: parseList(form.domains),
      schedule_frequency: form.frequency,
      schedule_interval_hours: toInt(form.intervalHours, display.schedule.interval_hours),
      max_results: toInt(form.maxResults, display.max_results),
      lookback_days: toInt(form.lookbackDays, display.lookback_days),
    };

    try {
      const updated = await apiPut<DiscoverySettings>(`/discovery/settings/${setting.category_id}`, payload);
      setForm(formFromSetting(updated));
      setSaved(updated);
      setNotice("saved");
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SectionCard
      title={display.category_name}
      action={
        <div className="header-actions">
          {display.schedule.due ? <Badge tone="amber">سررسید</Badge> : null}
          <Badge tone={form.enabled ? "green" : "neutral"}>{form.enabled ? "فعال" : "غیرفعال"}</Badge>
        </div>
      }
    >
      <label className="check-row">
        <input
          type="checkbox"
          checked={form.enabled}
          onChange={(event) => update({ enabled: event.target.checked })}
        />
        <span>کشف برای این دسته فعال باشد</span>
      </label>

      <fieldset className="source-set">
        <legend>منابع کشف</legend>
        <div className="check-grid">
          {DISCOVERY_SOURCE_ORDER.map((key) => (
            <label className="check-row" key={key}>
              <input
                type="checkbox"
                checked={form.sources[key] ?? true}
                onChange={(event) => updateSource(key, event.target.checked)}
              />
              <span>{DISCOVERY_SOURCE_LABELS[key] ?? key}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="number-grid">
        <Field label="زبان‌ها" hint="کدهای دوحرفی، مثل fa, en">
          <input
            value={form.languages}
            onChange={(event) => update({ languages: event.target.value })}
            placeholder="fa, en"
            dir="ltr"
          />
        </Field>
        <Field label="دامنه‌های ترجیحی" hint="اختیاری؛ دامنه‌های ترجیحی جست‌وجوی وب">
          <input
            value={form.domains}
            onChange={(event) => update({ domains: event.target.value })}
            placeholder="example.com, otra.ir"
            dir="ltr"
          />
        </Field>
      </div>

      <div className="number-grid">
        <Field label="حداکثر نتیجه" hint="۱ تا ۱۰۰">
          <input
            type="number"
            min={1}
            max={100}
            value={form.maxResults}
            onChange={(event) => update({ maxResults: event.target.value })}
            dir="ltr"
          />
        </Field>
        <Field label="بازه بازگشت (روز)" hint="۱ تا ۳۶۵">
          <input
            type="number"
            min={1}
            max={365}
            value={form.lookbackDays}
            onChange={(event) => update({ lookbackDays: event.target.value })}
            dir="ltr"
          />
        </Field>
      </div>

      <div className="number-grid">
        <Field label="تواتر زمان‌بندی">
          <select
            value={form.frequency}
            onChange={(event) => {
              const frequency = readFrequency(event.target.value);
              update({ frequency, intervalHours: String(frequencyHours(frequency)) });
            }}
          >
            {Object.entries(FREQUENCY_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="فاصله اجرا (ساعت)" hint={`پیش‌فرض این تواتر: ${faNumber(frequencyHours(form.frequency))} ساعت`}>
          <input
            type="number"
            min={1}
            max={8760}
            value={form.intervalHours}
            onChange={(event) => update({ intervalHours: event.target.value })}
            dir="ltr"
          />
        </Field>
      </div>

      <div className="inline-stats">
        <span>آخرین اجرا: {faDate(display.schedule.last_run_at)}</span>
        <span>اجرای بعدی: {faDate(display.schedule.next_run_at)}</span>
      </div>

      <div className="stack">
        <div className="inline-between">
          <span className="field-label">کلیدواژه‌ها ({faNumber(display.keywords.length)})</span>
          <Link className="text-link" href="/keywords">
            مدیریت کلیدواژه‌ها
          </Link>
        </div>
        {display.keywords.length === 0 ? (
          <p className="muted small">برای این دسته کلیدواژه‌ای ثبت نشده است.</p>
        ) : (
          <>
            <div className="header-actions" dir="ltr">
              {display.keywords.slice(0, 12).map((keyword) => (
                <Badge
                  key={keyword.id}
                  tone={keyword.is_active ? "violet" : "neutral"}
                >
                  <span title={`${keyword.keyword} — ${keyword.target_source}`}>
                    {keyword.keyword}
                    <span className="mono tiny muted"> {keyword.target_source}</span>
                  </span>
                </Badge>
              ))}
            </div>
            {display.keywords.length > 12 ? (
              <details>
                <summary className="text-link">
                  نمایش {faNumber(display.keywords.length - 12)} کلیدواژه دیگر
                </summary>
                <div className="header-actions" dir="ltr">
                  {display.keywords.slice(12).map((keyword) => (
                    <Badge key={keyword.id} tone={keyword.is_active ? "violet" : "neutral"}>
                      <span title={`${keyword.keyword} — ${keyword.target_source}`}>
                        {keyword.keyword}
                        <span className="mono tiny muted"> {keyword.target_source}</span>
                      </span>
                    </Badge>
                  ))}
                </div>
              </details>
            ) : null}
          </>
        )}
      </div>

      <div className="button-row">
        <button type="button" className="button" onClick={save} disabled={saving}>
          {saving ? "در حال ذخیره…" : "ذخیره تنظیمات"}
        </button>
      </div>

      <div aria-live="polite">
        {notice === "saved" ? <InlineAlert tone="success">تنظیمات ذخیره شد.</InlineAlert> : null}
        {error ? (
          <InlineAlert tone="error" title="ذخیره انجام نشد">
            {error}
          </InlineAlert>
        ) : null}
      </div>
    </SectionCard>
  );
}
