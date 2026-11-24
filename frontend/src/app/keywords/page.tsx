"use client";

import { useMemo, useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, InlineAlert, LoadingBlock, PageHeader, SectionCard } from "@/components/ui";
import { apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import { faNumber } from "@/lib/format";
import type { Category, Keyword, Page } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function KeywordsPage() {
  const categories = useResource<Category[]>("categories:keywords", () => apiGet<Category[]>("/categories"));
  const [categoryFilter, setCategoryFilter] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [activeFilter, setActiveFilter] = useState("");

  const keywords = useResource<Page<Keyword>>(
    `keywords:${categoryFilter}:${search}:${activeFilter}`,
    () =>
      apiGet<Page<Keyword>>("/keywords", {
        category_id: categoryFilter || undefined,
        search: search || undefined,
        is_active: activeFilter || undefined,
        limit: 500,
      }),
  );

  const [categoryId, setCategoryId] = useState("");
  const [keyword, setKeyword] = useState("");
  const [language, setLanguage] = useState("en");
  const [targetSource, setTargetSource] = useState("duckduckgo");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const categoryById = useMemo(() => {
    const map = new Map<string, Category>();
    for (const category of categories.data ?? []) map.set(category.id, category);
    return map;
  }, [categories.data]);

  const effectiveCategory = categoryId || categories.data?.[0]?.id || "";

  async function createKeyword() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPost<Keyword>("/keywords", {
        category_id: effectiveCategory,
        keyword: keyword.trim(),
        language: language.trim(),
        target_source: targetSource.trim(),
        is_active: true,
      });
      setNotice("کلیدواژه اضافه شد.");
      setKeyword("");
      keywords.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function toggle(keywordRow: Keyword) {
    setBusy(true);
    setError(null);
    try {
      await apiPatch<Keyword>(`/keywords/${keywordRow.id}`, { is_active: !keywordRow.is_active });
      keywords.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const keywordCounts = (keywords.data?.items ?? []).reduce<Record<string, number>>((counts, item) => {
    const slug = categoryById.get(item.category_id)?.slug ?? "unknown";
    counts[slug] = (counts[slug] ?? 0) + 1;
    return counts;
  }, {});
  const keywordCategories = categories.data ?? [];

  return (
    <>
      <PageHeader
        title="مدیریت کلیدواژه‌ها"
        subtitle="کلیدواژه‌های جست‌وجوی کشف موضوع برای هر دسته؛ دسته‌های تازه کلیدواژه‌های خودشان را دارند و در چرخه بعدی شرکت می‌کنند."
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <div className="grid-sidebar">
        <SectionCard title="کلیدواژه تازه" description="کلیدواژه باید مرتبط با دسته انتخابی باشد.">
          <Field label="دسته">
            <select value={effectiveCategory} onChange={(event) => setCategoryId(event.target.value)}>
              {(categories.data ?? []).map((category) => (
                <option key={category.id} value={category.id}>{category.name}</option>
              ))}
            </select>
          </Field>
          <Field label="کلیدواژه">
            <input value={keyword} onChange={(event) => setKeyword(event.target.value)} placeholder="مثلاً AI for teachers" dir="ltr" />
          </Field>
          <div className="filters filters-tight">
            <Field label="زبان">
              <input value={language} onChange={(event) => setLanguage(event.target.value)} dir="ltr" />
            </Field>
            <Field label="منبع هدف">
              <input value={targetSource} onChange={(event) => setTargetSource(event.target.value)} dir="ltr" />
            </Field>
          </div>
          <button type="button" className="button" onClick={createKeyword} disabled={busy || !keyword.trim() || !effectiveCategory}>
            افزودن کلیدواژه
          </button>
        </SectionCard>

        <SectionCard title="خلاصه" description="توزیع کلیدواژه‌ها در نتیجه فیلتر فعلی">
          <div className="stat-grid stat-grid-2">
            {keywordCategories.map((category, index) => (
              <div className={`stat-card ${index % 2 === 0 ? "tone-violet" : "tone-green"}`} key={category.id}>
                <p className="stat-label">{category.name}</p>
                <p className="stat-value">{faNumber(keywordCounts[category.slug] ?? 0)}</p>
              </div>
            ))}
          </div>
          <p className="muted small">
            کل نتیجه: {faNumber(keywords.data?.total ?? 0)} کلیدواژه. کلیدواژه‌های غیرفعال در کشف بعدی استفاده نمی‌شوند.
          </p>
        </SectionCard>
      </div>

      <Card className="filter-card">
        <div className="filters">
          <label className="field">
            <span className="field-label">دسته</span>
            <select value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}>
              <option value="">همه</option>
              {(categories.data ?? []).map((category) => (
                <option key={category.id} value={category.id}>{category.name}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">وضعیت</span>
            <select value={activeFilter} onChange={(event) => setActiveFilter(event.target.value)}>
              <option value="">همه</option>
              <option value="true">فعال</option>
              <option value="false">غیرفعال</option>
            </select>
          </label>
          <label className="field field-grow">
            <span className="field-label">جست‌وجو</span>
            <div className="input-with-button">
              <input
                value={searchDraft}
                onChange={(event) => setSearchDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") setSearch(searchDraft.trim());
                }}
                placeholder="کلیدواژه…"
                dir="ltr"
              />
              <button type="button" className="button button-small" onClick={() => setSearch(searchDraft.trim())}>جست‌وجو</button>
            </div>
          </label>
        </div>
      </Card>

      <SectionCard title="فهرست کلیدواژه‌ها" description="فعال/غیرفعال کردن در همان ردیف">
        {keywords.loading ? <LoadingBlock /> : null}
        {keywords.error ? <ErrorState message={keywords.error} retry={keywords.reload} /> : null}
        {keywords.data && keywords.data.items.length === 0 ? <EmptyState title="کلیدواژه‌ای پیدا نشد" /> : null}
        {keywords.data && keywords.data.items.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>کلیدواژه</th>
                  <th>دسته</th>
                  <th>زبان</th>
                  <th>منبع</th>
                  <th>وضعیت</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {keywords.data.items.map((row) => {
                  const category = categoryById.get(row.category_id);
                  return (
                    <tr key={row.id}>
                      <td className="mono" dir="ltr">{row.keyword}</td>
                      <td>{category?.name ?? "—"}</td>
                      <td className="mono">{row.language}</td>
                      <td className="mono">{row.target_source}</td>
                      <td><Badge tone={row.is_active ? "green" : "neutral"}>{row.is_active ? "فعال" : "غیرفعال"}</Badge></td>
                      <td>
                        <button type="button" className="button button-small button-ghost" onClick={() => toggle(row)} disabled={busy}>
                          {row.is_active ? "غیرفعال" : "فعال"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
      </SectionCard>
    </>
  );
}
