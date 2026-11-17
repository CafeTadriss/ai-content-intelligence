"use client";

import { useParams } from "next/navigation";

import { SelectionWorkspace } from "@/components/selection-workspace";

export default function ReelsSelectionPage() {
  const params = useParams<{ cycleId: string }>();
  return (
    <SelectionWorkspace
      cycleId={params.cycleId}
      selectionType="reels"
      title="انتخاب موضوعات ریلز"
      subtitle="موضوعات منتخب دو دسته برای تولید ریلز اینستاگرام؛ تعداد هدف از تنظیمات نویسنده خوانده می‌شود."
      noticeText="این انتخاب مستقل از انتخاب بلندمدت است. دقیقاً به تعداد هدف هر دسته موضوع انتخاب کنید؛ ریلزها فقط از همین فهرست تولید می‌شوند."
      otherHref={`/cycles/${params.cycleId}/selections/long-form`}
      otherLabel="رفتن به انتخاب بلندمدت"
    />
  );
}
