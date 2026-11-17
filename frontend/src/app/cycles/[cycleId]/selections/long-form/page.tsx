"use client";

import { useParams } from "next/navigation";

import { SelectionWorkspace } from "@/components/selection-workspace";

export default function LongFormSelectionPage() {
  const params = useParams<{ cycleId: string }>();
  return (
    <SelectionWorkspace
      cycleId={params.cycleId}
      selectionType="long_form"
      title="انتخاب موضوعات بلندمدت"
      subtitle="موضوعات منتخب دو دسته برای تولید مشترک بلاگ و یوتیوب؛ تعداد هدف از تنظیمات نویسنده خوانده می‌شود."
      noticeText="این فهرست منبع مشترک بلاگ و یوتیوب است: هر موضوع انتخاب‌شده دقیقاً یک مقاله و یک اسکریپت ویدیو تولید می‌کند. انتخاب ریلز جداگانه است."
      otherHref={`/cycles/${params.cycleId}/selections/reels`}
      otherLabel="رفتن به انتخاب ریلز"
    />
  );
}
