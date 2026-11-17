"use client";

import { useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, InlineAlert, LoadingBlock, PageHeader, SectionCard } from "@/components/ui";
import { apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import { faDate } from "@/lib/format";
import type { Category } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function CategoriesPage() {
  const categories = useResource<Category[]>("categories", () => apiGet<Category[]>("/categories"));
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [editing, setEditing] = useState<Category | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function create() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPost<Category>("/categories", {
        name: name.trim(),
        slug: slug.trim(),
        description: description.trim() || null,
        is_active: true,
      });
      setNotice("دسته‌بندی ساخته شد.");
      setName("");
      setSlug("");
      setDescription("");
      categories.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function update(category: Category, patch: Partial<Pick<Category, "name" | "description" | "is_active">>) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPatch<Category>(`/categories/${category.id}`, patch);
      setNotice("دسته‌بندی به‌روزرسانی شد.");
      setEditing(null);
      categories.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="دسته‌بندی‌ها"
        subtitle="دو دسته اصلی سیستم: هوش مصنوعی و آکادمیک. تغییر نام یا فعال‌بودن روی چرخه‌های بعدی اثر می‌گذارد."
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <div className="grid-sidebar">
        <SectionCard title="دسته تازه" description="نام و نامک (slug) انگلیسی">
          <Field label="نام فارسی">
            <input value={name} onChange={(event) => setName(event.target.value)} placeholder="مثلاً مالی و کسب‌وکار" />
          </Field>
          <Field label="نامک انگلیسی" hint="فقط حروف کوچک انگلیسی، عدد و خط تیره">
            <input value={slug} onChange={(event) => setSlug(event.target.value)} placeholder="finance" dir="ltr" />
          </Field>
          <Field label="توضیح">
            <textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={3} />
          </Field>
          <button type="button" className="button" onClick={create} disabled={busy || !name.trim() || !slug.trim()}>
            ساخت دسته
          </button>
        </SectionCard>

        <SectionCard title="راهنما" description="چرا دو دسته؟">
          <p className="muted">
            هدف هفتگی از دو دسته هوش مصنوعی و آکادمیک تشکیل می‌شود و تعداد هر دسته در تنظیمات نویسنده قابل تغییر است.
            هر دسته کلیدواژه‌ها، دوره‌ها و بریف‌های پژوهشی خودش را دارد و نویسنده تلگرام برای هر دسته جداگانه تولید می‌کند.
          </p>
          <div className="inline-stats">
            <span>دسته‌های فعال: {categories.data?.filter((item) => item.is_active).length ?? 0}</span>
            <span>کل: {categories.data?.length ?? 0}</span>
          </div>
        </SectionCard>
      </div>

      <SectionCard title="فهرست دسته‌ها" description="ویرایش سریع نام، توضیح و وضعیت">
        {categories.loading ? <LoadingBlock /> : null}
        {categories.error ? <ErrorState message={categories.error} retry={categories.reload} /> : null}
        {categories.data && categories.data.length === 0 ? <EmptyState title="دسته‌ای وجود ندارد" /> : null}
        <div className="category-grid">
          {(categories.data ?? []).map((category) => (
            <Card key={category.id} className="category-card">
              <div className="card-head">
                <div>
                  <h3>{category.name}</h3>
                  <span className="mono tiny">{category.slug}</span>
                </div>
                <Badge tone={category.is_active ? "green" : "neutral"}>{category.is_active ? "فعال" : "غیرفعال"}</Badge>
              </div>
              {editing?.id === category.id ? (
                <div className="stack">
                  <Field label="نام">
                    <input value={editing.name} onChange={(event) => setEditing({ ...editing, name: event.target.value })} />
                  </Field>
                  <Field label="توضیح">
                    <textarea
                      value={editing.description ?? ""}
                      onChange={(event) => setEditing({ ...editing, description: event.target.value })}
                      rows={3}
                    />
                  </Field>
                  <div className="button-row">
                    <button type="button" className="button button-small" onClick={() => update(category, { name: editing.name, description: editing.description })} disabled={busy}>
                      ذخیره
                    </button>
                    <button type="button" className="button button-small button-ghost" onClick={() => setEditing(null)}>
                      لغو
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  <p className="muted small">{category.description ?? "بدون توضیح"}</p>
                  <p className="muted tiny">ایجاد: {faDate(category.created_at)}</p>
                  <div className="button-row">
                    <button type="button" className="button button-small button-ghost" onClick={() => setEditing(category)}>
                      ویرایش
                    </button>
                    <button
                      type="button"
                      className="button button-small button-ghost"
                      onClick={() => update(category, { is_active: !category.is_active })}
                      disabled={busy}
                    >
                      {category.is_active ? "غیرفعال کردن" : "فعال کردن"}
                    </button>
                  </div>
                </>
              )}
            </Card>
          ))}
        </div>
      </SectionCard>
    </>
  );
}
