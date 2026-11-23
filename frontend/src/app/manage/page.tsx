"use client";

import Link from "next/link";

import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  StatCard,
} from "@/components/ui";
import { apiGet } from "@/lib/api";
import { faDate, faNumber } from "@/lib/format";
import type { Category, Cycle, InputContract, Keyword, Page } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function ManageIndexPage() {
  const { user, authEnabled } = useAuth();
  const categories = useResource<Category[]>("manage:categories", () => apiGet<Category[]>("/categories"));
  const keywords = useResource<Page<Keyword>>("manage:keywords", () =>
    apiGet<Page<Keyword>>("/keywords", { limit: 500 }),
  );
  const inputs = useResource<Page<InputContract>>("manage:inputs", () =>
    apiGet<Page<InputContract>>("/inputs", { limit: 100 }),
  );
  const cycles = useResource<Page<Cycle>>("manage:cycles", () => apiGet<Page<Cycle>>("/cycles", { limit: 1 }));

  if (categories.loading) return <LoadingBlock label="در حال خواندن دسته‌های شما…" />;
  if (categories.error) return <ErrorState message={categories.error} retry={categories.reload} />;

  const items = categories.data ?? [];
  const latestCycle = cycles.data?.items[0] ?? null;
  const keywordCounts = countBy(keywords.data?.items ?? [], (keyword) => keyword.category_id);
  const inputCounts = countBy(inputs.data?.items ?? [], (input) => input.category_id);

  return (
    <>
      <PageHeader
        eyebrow="میزکار دسته‌ها"
        title="دسته‌بندی‌های من"
        subtitle="هر دسته یک کارگاه مستقل دارد: کشف، کلیدواژه، ورودی، موضوع، فرصت، تأیید، محتوا و کیفیت."
        actions={
          <Link className="button button-ghost" href="/admin">
            داشبورد مدیر
          </Link>
        }
      />

      {authEnabled && user && !user.is_admin ? (
        <InlineAlert tone="info" title="محدوده دسترسی شما">
          شما فقط دسته‌های تخصیص‌یافته را می‌بینید؛ عملیات سطح چرخه (ساخت/شروع) در اختیار مدیر ارشد است.
        </InlineAlert>
      ) : null}

      {latestCycle ? (
        <div className="stat-grid stat-grid-3">
          <StatCard
            label="آخرین چرخه"
            value={latestCycle.id.slice(0, 8)}
            tone="sky"
            hint={`ساخته‌شده در ${faDate(latestCycle.created_at)}`}
          />
          <StatCard label="دسته‌های در دسترس" value={items.length} tone="green" hint="بر پایه نقش و محدوده شما" />
          <StatCard
            label="کلیدواژه‌های فعال"
            value={(keywords.data?.items ?? []).filter((keyword) => keyword.is_active).length}
            tone="violet"
            hint="در همه دسته‌های شما"
          />
        </div>
      ) : null}

      {items.length === 0 ? (
        <Card>
          <EmptyState
            title="دسته‌ای به شما تخصیص نیافته است"
            description="برای دیدن میزکار، از مدیر ارشد بخواهید دسته‌های موردنظر را به حساب شما اضافه کند."
          />
        </Card>
      ) : (
        <div className="category-grid">
          {items.map((category) => (
            <Card key={category.id} className="category-card">
              <div className="inline-between">
                <div>
                  <h3>{category.name}</h3>
                  <p className="muted tiny mono">{category.slug}</p>
                </div>
                <Badge tone={category.is_active ? "green" : "neutral"}>
                  {category.is_active ? "فعال" : "غیرفعال"}
                </Badge>
              </div>
              <p className="muted small">{category.description || "بدون توضیح"}</p>
              <div className="inline-stats">
                <span>{faNumber(keywordCounts.get(category.id) ?? 0)} کلیدواژه</span>
                <span>{faNumber(inputCounts.get(category.id) ?? 0)} ورودی</span>
              </div>
              <div className="cycle-actions">
                <Link className="button button-small" href={`/manage/${category.slug}`}>
                  ورود به کارگاه
                </Link>
                <Link className="button button-ghost button-small" href="/keywords">
                  کلیدواژه‌ها
                </Link>
              </div>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}

function countBy<T>(items: T[], keyOf: (item: T) => string): Map<string, number> {
  const counts = new Map<string, number>();
  for (const item of items) {
    const key = keyOf(item);
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return counts;
}
