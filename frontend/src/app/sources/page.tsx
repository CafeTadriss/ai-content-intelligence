import Link from "next/link";

import { PageHeader, SectionCard } from "@/components/ui";

// Phase 1 shell: manual input and automated discovery are still separate
// screens. This page is the single entry point until the unified Source
// Registry lands, so the sidebar no longer exposes two competing "source"
// destinations.
export default function SourcesPage() {
  return (
    <>
      <PageHeader
        eyebrow="چرخه محتوا"
        title="منابع"
        subtitle="منابع دستی و کشف خودکار از یک نقطه شروع می‌شوند و به همان چرخه تغذیه می‌شوند."
        actions={
          <Link href="/cycles" className="button button-ghost">
            چرخه‌های محتوا
          </Link>
        }
      />

      <div className="grid-sidebar">
        <SectionCard
          title="ورودی دستی"
          description="افزودن صفحه وب، ویدئوی یوتیوب، متن آزاد یا PDF به‌عنوان منبع با اولویت ۱."
        >
          <p className="muted">
            منابع دستی همیشه بر نتایج خودکار اولویت دارند و مستقیماً در کشف همان چرخه استفاده می‌شوند.
          </p>
          <Link href="/inputs" className="button">
            رفتن به ورودی دستی
          </Link>
        </SectionCard>

        <SectionCard
          title="کشف خودکار"
          description="اجرای ابزارهای جست‌وجو، یوتیوب و RSS برای پر کردن مخزن منابع با اولویت ۲."
        >
          <p className="muted">
            نتایج خودکار با منبع و دلیل ثبت می‌شوند؛ تنظیمات هر دسته و اجراهای قبلی همان‌جا قابل بررسی است.
          </p>
          <Link href="/discovery" className="button">
            رفتن به کشف خودکار
          </Link>
        </SectionCard>
      </div>

      <SectionCard
        title="گام بعدی"
        description="یکپارچه‌سازی فهرست منابع"
      >
        <p className="muted">
          در ادامه، هر دو مسیر در یک فهرست واحد با فیلتر نوع، روش ورود، ارائه‌دهنده و چرخه نمایش داده می‌شوند.
          تا آن زمان، دو صفحه بالا بدون تغییر در دسترس‌اند و هیچ منبعی جابه‌جا یا حذف نمی‌شود.
        </p>
      </SectionCard>
    </>
  );
}
