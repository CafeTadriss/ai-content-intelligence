"use client";

import { Badge, InlineAlert, LoadingBlock, SectionCard } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { faDate } from "@/lib/format";
import type { AutomationPolicies, AutomationPolicyRead } from "@/lib/types";
import { useResource } from "@/lib/use-api";

// Display order mirrors the backend catalog: pipeline order.
const TRANSITION_ORDER = ["selections_to_generation", "generation_to_quality"] as const;

/**
 * Automation is now part of the product's normal operation: stage-to-stage
 * starts run automatically, while human gates (approval, editorial review,
 * publish confirmation) always stay manual. This panel is therefore a status
 * view — there is no on/off switch that could silently disable the pipeline.
 */
export function AutomationPolicyPanel(_props: { readOnly?: boolean } = {}) {
  const resource = useResource<AutomationPolicies>("automation:policies", () =>
    apiGet<AutomationPolicies>("/automation-policies"),
  );

  const policies = orderBy(resource.data?.policies ?? [], TRANSITION_ORDER);

  return (
    <SectionCard
      title="خودکارسازی خط تولید"
      description="گذارهای بین مراحل به‌صورت خودکار شروع می‌شوند. دروازه‌های انسانی (تأیید موضوع، بازبینی محتوا و تأیید انتشار) همیشه دستی می‌مانند."
    >
      {resource.data ? (
        <InlineAlert tone="info" title="دروازه‌های انسانی">
          {resource.data.human_gates_note}
        </InlineAlert>
      ) : null}

      {resource.loading ? <LoadingBlock label="در حال خواندن وضعیت…" /> : null}
      {resource.error ? (
        <InlineAlert tone="error" title="خطا در خواندن وضعیت">{resource.error}</InlineAlert>
      ) : null}

      <div className="form-grid">
        {policies.map((policy) => (
          <div className="automation-status-row" key={policy.transition}>
            <span>
              <strong>{policy.label}</strong>
              <span className="muted small">{policy.description}</span>
              <span className="muted tiny">
                {policy.updated_at
                  ? `آخرین تغییر سیاست: ${policy.updated_by ?? "سیستم"} در ${faDate(policy.updated_at)}`
                  : "بدون تغییر دستی؛ رفتار پیش‌فرض محصول"}
              </span>
            </span>
            <Badge tone={policy.enabled ? "green" : "neutral"}>
              {policy.enabled ? "خودکار" : "غیرفعال"}
            </Badge>
          </div>
        ))}
      </div>
    </SectionCard>
  );
}

function orderBy(policies: AutomationPolicyRead[], order: readonly string[]): AutomationPolicyRead[] {
  return [...policies].sort((a, b) => order.indexOf(a.transition) - order.indexOf(b.transition));
}
