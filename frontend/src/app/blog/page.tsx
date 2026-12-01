import type { Metadata } from "next";
import Link from "next/link";

import { BlogShell } from "@/components/blog-shell";
import { publicAssetUrl, publicGet } from "@/lib/blog";
import { faDate, faNumber } from "@/lib/format";
import type { BlogArticlePublic, BlogCategoryPublic } from "@/lib/types";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "بلاگ کافه‌تدریس | مقاله‌های آموزشی هوش مصنوعی و آکادمیک",
  description:
    "مقاله‌های منتشرشده کافه‌تدریس درباره هوش مصنوعی، روش مطالعه و مهارت‌های آکادمیک؛ همراه با مثال‌های عملی و پرسش‌های متداول.",
};

export default async function BlogIndexPage({
  searchParams,
}: {
  searchParams: Promise<{ q?: string; category?: string }>;
}) {
  const params = await searchParams;
  const q = (params.q ?? "").trim();
  const category = (params.category ?? "").trim();

  const [articles, categories] = await Promise.all([
    publicGet<BlogArticlePublic[]>("/public/blog", {
      q: q || undefined,
      category: category || undefined,
      limit: 24,
    }),
    publicGet<BlogCategoryPublic[]>("/public/blog/categories"),
  ]);

  const list = articles ?? [];
  const cats = categories ?? [];
  const activeCategory = cats.find((item) => item.slug === category) ?? null;

  return (
    <BlogShell>
      <section className="blog-hero">
        <p className="eyebrow">بلاگ کافه‌تدریس</p>
        <h1>مقاله‌های منتشرشده</h1>
        <p className="page-subtitle">
          هر مقاله از دل چرخه تولید محتوا بیرون می‌آید: پژوهش، تأیید موضوع، نگارش و بازبینی انسانی. فقط نسخه‌های
          تأییدشده در این صفحه دیده می‌شوند.
        </p>

        <form className="blog-filters" action="/blog" method="get">
          <label className="field">
            <span className="field-label">جستجو</span>
            <input
              type="search"
              name="q"
              defaultValue={q}
              placeholder="عنوان یا متن مقاله…"
              aria-label="جستجو در مقاله‌ها"
            />
          </label>
          <label className="field">
            <span className="field-label">دسته</span>
            <select name="category" defaultValue={category} aria-label="فیلتر دسته">
              <option value="">همه دسته‌ها</option>
              {cats.map((item) => (
                <option key={item.slug} value={item.slug}>
                  {item.name} ({faNumber(item.count)})
                </option>
              ))}
            </select>
          </label>
          <div className="blog-filter-actions">
            <button type="submit" className="button">
              اعمال فیلتر
            </button>
            {q || category ? (
              <Link className="button button-ghost" href="/blog">
                پاک‌کردن
              </Link>
            ) : null}
          </div>
        </form>

        <p className="muted small">
          {activeCategory
            ? `${faNumber(list.length)} مقاله در دسته «${activeCategory.name}»`
            : `${faNumber(list.length)} مقاله منتشرشده`}
          {q ? ` برای «${q}»` : ""}
        </p>
      </section>

      {list.length === 0 ? (
        <section className="blog-empty">
          <h2>مقاله‌ای یافت نشد</h2>
          <p className="muted">
            {q || category
              ? "فیلتر را تغییر دهید یا جستجو را پاک کنید."
              : "هنوز مقاله‌ای منتشر نشده است؛ به‌زودی این صفحه پر می‌شود."}
          </p>
          {q || category ? (
            <Link className="button button-ghost" href="/blog">
              نمایش همه مقاله‌ها
            </Link>
          ) : null}
        </section>
      ) : (
        <div className="blog-grid">
          {list.map((article) => (
            <article className="blog-card" key={article.id}>
              {publicAssetUrl(article.cover_url) ? (
                <Link className="blog-card-cover" href={`/blog/${encodeURIComponent(article.slug)}`} aria-hidden="true" tabIndex={-1}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={publicAssetUrl(article.cover_url) ?? ""} alt="" loading="lazy" />
                </Link>
              ) : null}
              <div className="blog-card-meta">
                <span className="blog-chip">{article.category_name || article.category_slug}</span>
                <time dateTime={article.published_at ?? undefined}>{faDate(article.published_at)}</time>
              </div>
              <h2>
                <Link href={`/blog/${encodeURIComponent(article.slug)}`}>{article.title}</Link>
              </h2>
              {article.excerpt ? <p className="blog-card-excerpt">{article.excerpt}</p> : null}
              <Link className="blog-card-link" href={`/blog/${encodeURIComponent(article.slug)}`}>
                خواندن مقاله ←
              </Link>
            </article>
          ))}
        </div>
      )}
    </BlogShell>
  );
}
