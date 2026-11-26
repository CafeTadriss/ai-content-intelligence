"use client";

import { useState } from "react";

import { Badge, EmptyState, InlineAlert, LoadingBlock, SectionCard } from "@/components/ui";
import { apiDelete, apiGet, apiPost, apiPut, errorMessage } from "@/lib/api";
import { faDate, faNumber } from "@/lib/format";
import type { ImageProviderConfig, ImageProviderModelsResult, ImageProviderTestResult } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const PROVIDER_TYPES = [
  { value: "mock", label: "محلی (تست)" },
  { value: "openai_images", label: "سازگار با OpenAI" },
  { value: "openrouter_images", label: "OpenRouter" },
] as const;

const BASE = "/settings/image-providers";

const EMPTY_FORM = {
  name: "",
  provider_type: "mock",
  base_url: "",
  model_name: "",
  api_key_env_var: "",
  models: "",
  is_active: false,
  is_default: false,
};

/**
 * Phase 7: Super-Admin image provider administration.
 *
 * The API key never appears here — only the *name* of the environment
 * variable holding it plus a boolean saying whether it is currently set.
 * Test connection probes the provider live; "default" chooses which row
 * generation uses (fallback: any active row, then the environment).
 */
export function ImageProvidersPanel() {
  const resource = useResource<ImageProviderConfig[]>("image-providers", () =>
    apiGet<ImageProviderConfig[]>(BASE),
  );
  const [form, setForm] = useState({ ...EMPTY_FORM });
  const [editingId, setEditingId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, ImageProviderTestResult>>({});
  const [modelLists, setModelLists] = useState<Record<string, ImageProviderModelsResult>>({});

  function startEdit(row: ImageProviderConfig) {
    setEditingId(row.id);
    setForm({
      name: row.name,
      provider_type: row.provider_type,
      base_url: row.base_url,
      model_name: row.model_name,
      api_key_env_var: row.api_key_env_var,
      models: (row.models ?? []).join(", "),
      is_active: row.is_active,
      is_default: row.is_default,
    });
  }

  function resetForm() {
    setEditingId(null);
    setForm({ ...EMPTY_FORM });
  }

  async function save() {
    setBusy(true);
    setError(null);
    setNotice(null);
    const payload = {
      name: form.name.trim(),
      provider_type: form.provider_type,
      base_url: form.base_url.trim(),
      model_name: form.model_name.trim(),
      api_key_env_var: form.api_key_env_var.trim(),
      models: form.models.split(",").map((item) => item.trim()).filter(Boolean),
      is_active: form.is_active,
      is_default: form.is_default,
    };
    try {
      if (editingId) {
        await apiPut<ImageProviderConfig>(`${BASE}/${editingId}`, payload);
        setNotice("پیکربندی به‌روزرسانی شد.");
      } else {
        await apiPost<ImageProviderConfig>(BASE, payload);
        setNotice("پیکربندی ثبت شد.");
      }
      resetForm();
      resource.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function test(row: ImageProviderConfig) {
    setBusy(true);
    setError(null);
    try {
      const result = await apiPost<ImageProviderTestResult>(`${BASE}/${row.id}/test`, {});
      setTestResults((prev) => ({ ...prev, [row.id]: result }));
      resource.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function fetchModels(row: ImageProviderConfig) {
    setBusy(true);
    setError(null);
    try {
      const result = await apiGet<ImageProviderModelsResult>(`${BASE}/${row.id}/models`);
      setModelLists((prev) => ({ ...prev, [row.id]: result }));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function makeDefault(row: ImageProviderConfig) {
    setBusy(true);
    setError(null);
    try {
      await apiPost<ImageProviderConfig>(`${BASE}/${row.id}/default`, {});
      setNotice(`«${row.name}» پیش‌فرض شد.`);
      resource.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function remove(row: ImageProviderConfig) {
    setBusy(true);
    setError(null);
    try {
      await apiDelete(`${BASE}/${row.id}`);
      setNotice(`«${row.name}» حذف شد.`);
      if (editingId === row.id) resetForm();
      resource.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <SectionCard
        title="ارائه‌دهندگان تصویر"
        description="فقط نام متغیر محیطی کلید ذخیره می‌شود؛ خودِ کلید هرگز در پایگاه‌داده یا پاسخ API نیست. ردیف «پیش‌فرض» برای تولید تصویر استفاده می‌شود."
      >
        {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
        {notice ? <InlineAlert tone="success" title="ثبت شد">{notice}</InlineAlert> : null}
        {resource.loading ? <LoadingBlock label="در حال خواندن پیکربندی‌ها…" /> : null}
        {resource.error ? <InlineAlert tone="error" title="خطا در خواندن">{resource.error}</InlineAlert> : null}
        {resource.data && resource.data.length === 0 ? (
          <EmptyState title="پیکربندی‌ای ثبت نشده" description="تولید تصویر با IMAGE_API_KEY در محیط هم کار می‌کند؛ برای مدیریت درون‌سایتی یک ردیف بسازید." />
        ) : null}
        {resource.data && resource.data.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">نام</th>
                  <th scope="col">نوع</th>
                  <th scope="col">مدل</th>
                  <th scope="col">کلید</th>
                  <th scope="col">نقش</th>
                  <th scope="col">آزمون</th>
                  <th scope="col" />
                </tr>
              </thead>
              <tbody>
                {resource.data.map((row) => {
                  const testResult = testResults[row.id];
                  const models = modelLists[row.id];
                  return (
                    <tr key={row.id}>
                      <td>
                        <strong className="small">{row.name}</strong>
                        <p className="mono tiny muted" dir="ltr">
                          {row.base_url || "—"}
                        </p>
                      </td>
                      <td className="small">{labelOfType(row.provider_type)}</td>
                      <td className="small mono" dir="ltr">
                        {row.model_name || "—"}
                      </td>
                      <td>
                        <Badge tone={row.key_configured ? "green" : "amber"}>
                          {row.key_configured ? "کلید تنظیم شده" : "کلید تنظیم نشده"}
                        </Badge>
                        <p className="mono tiny muted" dir="ltr">
                          ${row.api_key_env_var || "—"}
                        </p>
                      </td>
                      <td>
                        {row.is_default ? <Badge tone="violet">پیش‌فرض</Badge> : null}
                        <Badge tone={row.is_active ? "green" : "neutral"}>
                          {row.is_active ? "فعال" : "غیرفعال"}
                        </Badge>
                      </td>
                      <td className="small">
                        {testResult ? (
                          testResult.ok ? (
                            <Badge tone="green">موفق · {faNumber(testResult.latency_ms ?? 0)}ms</Badge>
                          ) : (
                            <Badge tone="red">ناموفق</Badge>
                          )
                        ) : row.last_tested_at ? (
                          <span className="muted tiny">آخرین آزمون {faDate(row.last_tested_at)}</span>
                        ) : (
                          <span className="muted tiny">—</span>
                        )}
                        {testResult && !testResult.ok && testResult.error ? (
                          <p className="tiny muted clamp-2" dir="ltr">
                            {testResult.error.slice(0, 120)}
                          </p>
                        ) : null}
                        {models ? (
                          <p className="tiny muted mono" dir="ltr">
                            {models.source === "remote" ? "زنده: " : models.source === "configured" ? "ذخیره‌شده: " : ""}
                            {models.models.slice(0, 4).join(", ") || "—"}
                          </p>
                        ) : null}
                      </td>
                      <td>
                        <div className="button-row">
                          <button type="button" className="button button-small button-ghost" onClick={() => test(row)} disabled={busy}>
                            آزمون
                          </button>
                          <button type="button" className="button button-small button-ghost" onClick={() => fetchModels(row)} disabled={busy}>
                            مدل‌ها
                          </button>
                          {!row.is_default ? (
                            <button type="button" className="button button-small button-ghost" onClick={() => makeDefault(row)} disabled={busy}>
                              پیش‌فرض
                            </button>
                          ) : null}
                          <button type="button" className="button button-small button-ghost" onClick={() => startEdit(row)} disabled={busy}>
                            ویرایش
                          </button>
                          <button type="button" className="button button-small button-ghost" onClick={() => remove(row)} disabled={busy || row.is_default}>
                            حذف
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
      </SectionCard>

      <SectionCard
        title={editingId ? "ویرایش پیکربندی" : "افزودن پیکربندی"}
        description="کلید را در متغیر محیطی بگذارید و فقط نامش را بنویسید. پیش‌فرض‌کردن یک ردیف، آن را فعال هم می‌کند."
      >
        <div className="form-grid">
          <label className="field">
            <span className="field-label">نام</span>
            <input
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
              disabled={Boolean(editingId)}
              dir="ltr"
              maxLength={120}
            />
          </label>
          <label className="field">
            <span className="field-label">نوع</span>
            <select value={form.provider_type} onChange={(event) => setForm({ ...form, provider_type: event.target.value })}>
              {PROVIDER_TYPES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">آدرس پایه</span>
            <input
              value={form.base_url}
              onChange={(event) => setForm({ ...form, base_url: event.target.value })}
              dir="ltr"
              placeholder="https://api.example.com/v1"
            />
          </label>
          <label className="field">
            <span className="field-label">مدل پیش‌فرض</span>
            <input
              value={form.model_name}
              onChange={(event) => setForm({ ...form, model_name: event.target.value })}
              dir="ltr"
            />
          </label>
          <label className="field">
            <span className="field-label">نام متغیر محیطی کلید</span>
            <input
              value={form.api_key_env_var}
              onChange={(event) => setForm({ ...form, api_key_env_var: event.target.value })}
              dir="ltr"
              placeholder="IMAGE_API_KEY"
            />
            <span className="muted tiny">خودِ مقدار کلید را این‌جا ننویسید؛ فقط نام متغیر.</span>
          </label>
          <label className="field">
            <span className="field-label">مدل‌های قابل انتخاب (با کاما)</span>
            <input
              value={form.models}
              onChange={(event) => setForm({ ...form, models: event.target.value })}
              dir="ltr"
              placeholder="image-1, image-1-hd"
            />
          </label>
        </div>
        <div className="check-grid">
          <label className="check-row">
            <input
              type="checkbox"
              checked={form.is_active}
              onChange={(event) => setForm({ ...form, is_active: event.target.checked })}
            />
            فعال باشد
          </label>
          <label className="check-row">
            <input
              type="checkbox"
              checked={form.is_default}
              onChange={(event) => setForm({ ...form, is_default: event.target.checked })}
            />
            پیش‌فرض تولید تصویر
          </label>
        </div>
        <div className="button-row">
          <button type="button" className="button" onClick={save} disabled={busy || !form.name.trim()}>
            {busy ? "در حال ذخیره…" : editingId ? "ذخیره تغییرات" : "افزودن"}
          </button>
          {editingId ? (
            <button type="button" className="button button-ghost" onClick={resetForm} disabled={busy}>
              انصراف
            </button>
          ) : null}
        </div>
      </SectionCard>
    </>
  );
}

function labelOfType(providerType: string): string {
  return PROVIDER_TYPES.find((item) => item.value === providerType)?.label ?? providerType;
}
