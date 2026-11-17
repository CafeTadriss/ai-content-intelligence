"""Persian query variants for every discovery category.

The database keywords are mostly English because that is how the source
specification was written. Every discovery pass also runs Persian queries for
the same category, so Persian web sources are never ignored even when the
query budget is small. Persian queries are interleaved first, which keeps them
inside the per-category query cap.
"""

from __future__ import annotations

PERSIAN_QUERY_VARIANTS: dict[str, list[str]] = {
    "ai": [
        "هوش مصنوعی",
        "ایجنت هوش مصنوعی",
        "عامل هوشمند",
        "هوش مصنوعی در آموزش",
        "ابزارهای هوش مصنوعی",
        "آموزش هوش مصنوعی",
        "هوش مصنوعی برای کسب‌وکار",
        "پرامپت نویسی",
        "مدل زبانی",
        "هوش مصنوعی برای معلمان",
        "کاربرد هوش مصنوعی در تدریس",
    ],
    "academic": [
        "روش مطالعه",
        "برنامه‌ریزی کنکور ارشد",
        "منابع کنکور ارشد",
        "تکنیک تست‌زنی",
        "افزایش تمرکز در مطالعه",
        "مدیریت زمان مطالعه",
        "انگیزه مطالعه",
        "جمع‌بندی کنکور",
        "انتخاب رشته ارشد",
        "آزمون آزمایشی ارشد",
    ],
}

__all__ = ["PERSIAN_QUERY_VARIANTS"]
