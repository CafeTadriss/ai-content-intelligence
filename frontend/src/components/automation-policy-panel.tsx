"use client";

import { useState } from "react";

import { Badge, InlineAlert, LoadingBlock, SectionCard } from "@/components/ui";
import { apiGet, apiPut, errorMessage } from "@/lib/api";
import { faDate } from "@/lib/format";
import type { AutomationPolicies, AutomationPolicyRead } from "@/lib/types";
import { useResource } from "@/lib/use-api";

// Display order mirrors the backend catalog: pipeline order.
const TRANSITION_ORDER = ["selections_to_generation", "generation_to_quality"] as const;

/**
 * Phase 6: opt-in automation switches between pipeline stages.
 *
 * Only stage-to-stage *starts* are automatable and every switch is off by
 * default. The human gates note comes from the API so the UI can never
 * accidentally imply that approvals or publishing may be automated.
 */
export function AutomationPolicyPanel({ readOnly = false }: { readOnly?: boolean }) {
  const resource = useResource<AutomationPolicies>("automation:policies", () =>
    apiGet<AutomationPolicies>("/automation-policies"),
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function toggle(policy: AutomationPolicyRead) {
    setBusy(policy.transition);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiPut<AutomationPolicies>("/automation-policies", {
        policies: [{ transition: policy.transition, enabled: !policy.enabled }],
      });
      setNotice(
        updated.policies.find((item) => item.transition === policy.transition)?.enabled
          ? "خودکارسازی این گذار روشن شد؛ دروازه‌های انسانی بدون تغییر می‌مانند."
          : "خودکارسازی این گذار خاموش شد.",
      );
      resource.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  const policies = orderBy(resource.data?.policies ?? [], TRANSITION_ORDER);

  return (
    <SectionCard
      title="خودکارسازی خط تولید"
      description="تصمیم بگیرید کدام گذارهای بین مراحل، پس از رویداد قبلی به‌صورت خودکار شروع شوند. پیش‌فرض همه خاموش است."
    >
      {resource.data ? (
        <InlineAlert tone="info" title="دروازه‌های انسانی">
          {resource.data.human_gates_note}
        </InlineAlert>
      ) : null}
      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="ثبت شد">{notice}</InlineAlert> : null}

      {resource.loading ? <LoadingBlock label="در حال خواندن سیاست‌ها…" /> : null}
      {resource.error ? (
        <InlineAlert tone="error" title="خطا در خواندن سیاست‌ها">{resource.error}</InlineAlert>
      ) : null}

      <div className="form-grid">
        {policies.map((policy) => (
          <label className="check-row automation-policy-row" key={policy.transition}>
            <input
              type="checkbox"
              checked={policy.enabled}
              disabled={readOnly || busy === policy.transition}
              onChange={() => toggle(policy)}
            />
            <span>
              <strong>{policy.label}</strong>
              <span className="muted small">{policy.description}</span>
              <span className="muted tiny">
                {policy.enabled
                  ? `روشن · آخرین تغییر: ${policy.updated_by ?? "—"} در ${policy.updated_at ? faDate(policy.updated_at) : "—"}`
                  : "خاموش · هر مرحله با دست شروع می‌شود"}
              </span>
            </span>
            <Badge tone={policy.enabled ? "green" : "neutral"}>
              {policy.enabled ? "فعال" : "غیرفعال"}
            </Badge>
          </label>
        ))}
      </div>
    </SectionCard>
  );
}

function orderBy(policies: AutomationPolicyRead[], order: readonly string[]): AutomationPolicyRead[] {
  return [...policies].sort((a, b) => order.indexOf(a.transition) - order.indexOf(b.transition));
}
