import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { BlogShell } from "@/components/blog-shell";
import { publicAssetUrl, publicGet } from "@/lib/blog";
import { faDate } from "@/lib/format";
import type { BlogArticlePublic } from "@/lib/types";

export const dynamic = "force-dynamic";

type PageProps = { params: Promise<{ slug: string }> };

async function loadArticle(slug: string): Promise<BlogArticlePublic | null> {
  return publicGet<BlogArticlePublic>(`/public/blog/${encodeURIComponent(slug)}`);
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { slug } = await params;
  const article = await loadArticle(slug);
  if (!article) {
    return { title: "مقاله پیدا نشد | بلاگ کافه‌تدریس" };
  }
  const description = article.meta_description ?? article.excerpt ?? undefined;
  const cover = publicAssetUrl(article.cover_url);
  return {
    title: `${article.title} | بلاگ کافه‌تدریس`,
    description,
    openGraph: {
      title: article.title,
      description,
      type: "article",
      publishedTime: article.published_at ?? undefined,
      locale: "fa_IR",
      images: cover ? [{ url: cover }] : undefined,
    },
    twitter: {
      card: cover ? "summary_large_image" : "summary",
      title: article.title,
      description,
      images: cover ? [cover] : undefined,
    },
  };
}

export default async function BlogArticlePage({ params }: PageProps) {
  const { slug } = await params;
  const article = await loadArticle(slug);
  if (!article) notFound();

  const related =
    (await publicGet<BlogArticlePublic[]>(`/public/blog/${encodeURIComponent(slug)}/related`, { limit: 3 })) ?? [];

  return (
    <BlogShell>
      <nav className="blog-breadcrumb" aria-label="مسیر صفحه">
        <Link href="/blog">بلاگ</Link>
        <span aria-hidden="true">/</span>
        <span>{article.category_name || article.category_slug}</span>
      </nav>

      <article className="blog-article">
        <header className="blog-article-head">
          <p className="eyebrow">{article.category_name || article.category_slug}</p>
          <h1>{article.title}</h1>
          <div className="blog-article-meta">
            <time dateTime={article.published_at ?? undefined}>انتشار: {faDate(article.published_at)}</time>
            {article.excerpt ? <p className="muted">{article.excerpt}</p> : null}
          </div>
        </header>

        {publicAssetUrl(article.cover_url) ? (
          <figure className="blog-article-cover">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={publicAssetUrl(article.cover_url) ?? ""} alt="" />
          </figure>
        ) : null}

        {/* body_html is rendered and sanitized server-side before storage. */}
        <div className="blog-prose" dangerouslySetInnerHTML={{ __html: article.body_html }} />
      </article>

      {related.length > 0 ? (
        <section className="blog-related">
          <h2>مقاله‌های مرتبط</h2>
          <div className="blog-grid">
            {related.map((item) => (
              <article className="blog-card" key={item.id}>
                <div className="blog-card-meta">
                  <span className="blog-chip">{item.category_name || item.category_slug}</span>
                  <time dateTime={item.published_at ?? undefined}>{faDate(item.published_at)}</time>
                </div>
                <h3>
                  <Link href={`/blog/${encodeURIComponent(item.slug)}`}>{item.title}</Link>
                </h3>
                <Link className="blog-card-link" href={`/blog/${encodeURIComponent(item.slug)}`}>
                  خواندن مقاله ←
                </Link>
              </article>
            ))}
          </div>
        </section>
      ) : null}

      <div className="blog-back">
        <Link className="button button-ghost" href="/blog">
          بازگشت به همه مقاله‌ها
        </Link>
      </div>
    </BlogShell>
  );
}
