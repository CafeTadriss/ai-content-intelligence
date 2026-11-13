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
      subtitle="۷ موضوع هوش مصنوعی و ۷ موضوع آکادمیک برای تولید ریلز اینستاگرام."
      noticeText="این انتخاب مستقل از انتخاب بلندمدت است. دقیقاً ۷ موضوع از هر دسته انتخاب کنید؛ ریلزها فقط از همین فهرست تولید می‌شوند."
      otherHref={`/cycles/${params.cycleId}/selections/long-form`}
      otherLabel="رفتن به انتخاب بلندمدت"
    />
  );
}
