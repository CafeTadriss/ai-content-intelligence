"use client";

import { useMemo, useState } from "react";

import { Badge, Card, EmptyState, ErrorState, Field, InlineAlert, LoadingBlock, PageHeader, SectionCard } from "@/components/ui";
import { apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import { faDate, faNumber } from "@/lib/format";
import type { Category, Course, Page } from "@/lib/types";
import { useResource } from "@/lib/use-api";

interface CourseDraft {
  department: string;
  title: string;
  description: string;
  url: string;
  course_type: string;
  category_id: string;
  related_keywords: string;
  is_active: boolean;
}

const EMPTY_DRAFT: CourseDraft = {
  department: "Computer Department",
  title: "",
  description: "",
  url: "",
  course_type: "lesson",
  category_id: "",
  related_keywords: "",
  is_active: true,
};

export default function CoursesPage() {
  const categories = useResource<Category[]>("categories:courses", () => apiGet<Category[]>("/categories"));
  const [department, setDepartment] = useState("");
  const [activeFilter, setActiveFilter] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");

  const courses = useResource<Page<Course>>(
    `courses:${department}:${activeFilter}:${search}`,
    () =>
      apiGet<Page<Course>>("/courses", {
        department: department || undefined,
        is_active: activeFilter || undefined,
        search: search || undefined,
        limit: 500,
      }),
  );

  const [draft, setDraft] = useState<CourseDraft>(EMPTY_DRAFT);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const categoryById = useMemo(() => {
    const map = new Map<string, Category>();
    for (const category of categories.data ?? []) map.set(category.id, category);
    return map;
  }, [categories.data]);

  const departments = useMemo(() => {
    const names = new Set<string>();
    for (const course of courses.data?.items ?? []) names.add(course.department);
    return [...names].sort();
  }, [courses.data]);

  function resetDraft() {
    setEditingId(null);
    setDraft({ ...EMPTY_DRAFT, department: departments[0] ?? EMPTY_DRAFT.department });
  }

  function startEdit(course: Course) {
    setEditingId(course.id);
    setNotice(null);
    setError(null);
    setDraft({
      department: course.department,
      title: course.title,
      description: course.description ?? "",
      url: course.url ?? "",
      course_type: course.course_type,
      category_id: course.category_id ?? "",
      related_keywords: course.related_keywords.join("، "),
      is_active: course.is_active,
    });
  }

  function payload() {
    return {
      department: draft.department.trim(),
      title: draft.title.trim(),
      description: draft.description.trim() || null,
      url: draft.url.trim() || null,
      course_type: draft.course_type.trim(),
      category_id: draft.category_id || null,
      related_keywords: draft.related_keywords
        .split(/[،,]/)
        .map((item) => item.trim())
        .filter(Boolean),
      is_active: draft.is_active,
    };
  }

  async function save() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (editingId) {
        await apiPatch<Course>(`/courses/${editingId}`, payload());
        setNotice("دوره به‌روزرسانی شد.");
      } else {
        await apiPost<Course>("/courses", payload());
        setNotice("دوره تازه به کاتالوگ اضافه شد.");
      }
      resetDraft();
      courses.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function toggleActive(course: Course) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiPatch<Course>(`/courses/${course.id}`, { is_active: !course.is_active });
      setNotice(course.is_active ? "دوره غیرفعال شد." : "دوره فعال شد.");
      courses.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const items = courses.data?.items ?? [];
  const activeCount = items.filter((item) => item.is_active).length;
  const linkedCount = items.filter((item) => item.category_id).length;

  return (
    <>
      <PageHeader
        title="کاتالوگ دوره‌ها"
        subtitle="دوره‌های کافه‌تدریس مرجع پیوند موضوع با محصول هستند؛ بریف پژوهشی می‌تواند به این دوره‌ها ارجاع دهد."
      />

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <div className="grid-sidebar">
        <SectionCard
          title={editingId ? "ویرایش دوره" : "دوره تازه"}
          description={editingId ? "شناسه دوره تغییر نمی‌کند." : "دوره باید به یک دسته یا کلیدواژه مرتبط باشد."}
          action={
            editingId ? (
              <button type="button" className="button button-small button-ghost" onClick={resetDraft}>
                انصراف
              </button>
            ) : undefined
          }
        >
          <Field label="گروه آموزشی">
            <input
              value={draft.department}
              onChange={(event) => setDraft({ ...draft, department: event.target.value })}
              placeholder="Computer Department"
              list="departments"
              dir="ltr"
            />
            <datalist id="departments">
              {departments.map((name) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          </Field>
          <Field label="عنوان دوره">
            <input value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} placeholder="مثلاً ساختمان داده" />
          </Field>
          <div className="filters filters-tight">
            <Field label="نوع">
              <select value={draft.course_type} onChange={(event) => setDraft({ ...draft, course_type: event.target.value })}>
                <option value="lesson">درس</option>
                <option value="course">دوره</option>
                <option value="workshop">کارگاه</option>
                <option value="tutorial">آموزش</option>
              </select>
            </Field>
            <Field label="دسته">
              <select value={draft.category_id} onChange={(event) => setDraft({ ...draft, category_id: event.target.value })}>
                <option value="">بدون دسته</option>
                {(categories.data ?? []).map((category) => (
                  <option key={category.id} value={category.id}>{category.name}</option>
                ))}
              </select>
            </Field>
          </div>
          <Field label="نشانی دوره" hint="اختیاری؛ فقط http یا https">
            <input value={draft.url} onChange={(event) => setDraft({ ...draft, url: event.target.value })} dir="ltr" placeholder="https://cafetadris.com/…" />
          </Field>
          <Field label="کلیدواژه‌های مرتبط" hint="با ویرگول جدا کنید">
            <input
              value={draft.related_keywords}
              onChange={(event) => setDraft({ ...draft, related_keywords: event.target.value })}
              placeholder="Artificial Intelligence، Machine Learning"
            />
          </Field>
          <Field label="توضیح">
            <textarea value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} rows={3} />
          </Field>
          <label className="field">
            <span className="field-label">وضعیت</span>
            <span className="inline-between">
              <span className="muted small">دوره فعال در پیشنهادهای پژوهشی استفاده می‌شود.</span>
              <input
                type="checkbox"
                checked={draft.is_active}
                onChange={(event) => setDraft({ ...draft, is_active: event.target.checked })}
                aria-label="دوره فعال است"
              />
            </span>
          </label>
          <button
            type="button"
            className="button"
            onClick={save}
            disabled={busy || !draft.title.trim() || !draft.department.trim() || !draft.course_type.trim()}
          >
            {editingId ? "ذخیره تغییرات" : "افزودن به کاتالوگ"}
          </button>
        </SectionCard>

        <SectionCard title="خلاصه کاتالوگ" description="توزیع دوره‌ها در نتیجه فیلتر فعلی">
          <div className="stat-grid stat-grid-3">
            <div className="stat-card tone-sky">
              <p className="stat-label">کل دوره‌ها</p>
              <p className="stat-value">{faNumber(courses.data?.total ?? 0)}</p>
            </div>
            <div className="stat-card tone-green">
              <p className="stat-label">فعال</p>
              <p className="stat-value">{faNumber(activeCount)}</p>
            </div>
            <div className="stat-card tone-violet">
              <p className="stat-label">متصل به دسته</p>
              <p className="stat-value">{faNumber(linkedCount)}</p>
            </div>
          </div>
          <div className="mini-table">
            {departments.length === 0 ? (
              <div className="mini-row"><span className="muted small">گروهی ثبت نشده است.</span></div>
            ) : (
              departments.map((name) => (
                <div className="mini-row" key={name}>
                  <span>{name}</span>
                  <span className="mono small">{faNumber(items.filter((course) => course.department === name).length)}</span>
                </div>
              ))
            )}
          </div>
        </SectionCard>
      </div>

      <Card className="filter-card">
        <div className="filters">
          <label className="field">
            <span className="field-label">گروه آموزشی</span>
            <select value={department} onChange={(event) => setDepartment(event.target.value)}>
              <option value="">همه گروه‌ها</option>
              {departments.map((name) => (
                <option key={name} value={name}>{name}</option>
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
                placeholder="عنوان یا توضیح دوره…"
              />
              <button type="button" className="button button-small" onClick={() => setSearch(searchDraft.trim())}>جست‌وجو</button>
            </div>
          </label>
        </div>
      </Card>

      <SectionCard title="دوره‌ها" description="ویرایش، فعال/غیرفعال کردن و مشاهده پیوند دسته">
        {courses.loading ? <LoadingBlock /> : null}
        {courses.error ? <ErrorState message={courses.error} retry={courses.reload} /> : null}
        {courses.data && items.length === 0 ? (
          <EmptyState title="دوره‌ای پیدا نشد" description="فیلترها را تغییر دهید یا دوره تازه بسازید." />
        ) : null}
        {items.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>دوره</th>
                  <th>گروه</th>
                  <th>نوع</th>
                  <th>دسته</th>
                  <th>کلیدواژه‌ها</th>
                  <th>وضعیت</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {items.map((course) => (
                  <tr key={course.id}>
                    <td>
                      {course.url ? (
                        <a className="table-link" href={course.url} target="_blank" rel="noreferrer noopener">{course.title}</a>
                      ) : (
                        <strong>{course.title}</strong>
                      )}
                      <p className="muted small clamp-2">{course.description ?? "بدون توضیح"}</p>
                      <span className="muted tiny">ایجاد: {faDate(course.created_at)}</span>
                    </td>
                    <td className="small" dir="ltr">{course.department}</td>
                    <td><Badge tone="neutral">{courseTypeLabel(course.course_type)}</Badge></td>
                    <td className="small">{categoryById.get(course.category_id ?? "")?.name ?? "—"}</td>
                    <td>
                      {course.related_keywords.length === 0 ? (
                        <span className="muted small">—</span>
                      ) : (
                        <span className="muted small">{course.related_keywords.slice(0, 3).join("، ")}</span>
                      )}
                    </td>
                    <td><Badge tone={course.is_active ? "green" : "neutral"}>{course.is_active ? "فعال" : "غیرفعال"}</Badge></td>
                    <td>
                      <div className="button-row">
                        <button type="button" className="button button-small button-ghost" onClick={() => startEdit(course)}>
                          ویرایش
                        </button>
                        <button type="button" className="button button-small button-ghost" onClick={() => toggleActive(course)} disabled={busy}>
                          {course.is_active ? "غیرفعال" : "فعال"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </SectionCard>
    </>
  );
}

function courseTypeLabel(value: string): string {
  const labels: Record<string, string> = {
    lesson: "درس",
    course: "دوره",
    workshop: "کارگاه",
    tutorial: "آموزش",
  };
  return labels[value] ?? value;
}
