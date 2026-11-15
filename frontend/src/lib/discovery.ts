import { DISCOVERY_SOURCE_ORDER } from "./format";

/**
 * Pure narrowing helpers for the automated-discovery API payloads.
 *
 * The backend stores run stats and errors as free-form JSON, so every value is
 * narrowed here instead of being trusted by the components.
 */

export interface DiscoverySourceCounters {
  found: number;
  created: number;
  duplicates: number;
  failed: number;
}

export interface DiscoveryStatsView {
  perSource: Record<string, DiscoverySourceCounters>;
  totals: DiscoverySourceCounters;
  quotaUnits: number;
  enrichmentUsed: number;
  enrichmentFailed: number;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function finiteNumber(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function textOrNull(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

export function readDiscoveryStats(stats: Record<string, unknown>): DiscoveryStatsView {
  const data = asRecord(stats) ?? {};
  const perSource: Record<string, DiscoverySourceCounters> = {};
  const totals: DiscoverySourceCounters = { found: 0, created: 0, duplicates: 0, failed: 0 };

  for (const key of DISCOVERY_SOURCE_ORDER) {
    const block = asRecord(data[key]);
    if (block === null) continue;
    const counters: DiscoverySourceCounters = {
      found: finiteNumber(block.found),
      created: finiteNumber(block.created),
      duplicates: finiteNumber(block.duplicates),
      failed: finiteNumber(block.failed),
    };
    perSource[key] = counters;
    totals.found += counters.found;
    totals.created += counters.created;
    totals.duplicates += counters.duplicates;
    totals.failed += counters.failed;
  }

  return {
    perSource,
    totals,
    quotaUnits: finiteNumber(data.quota_units_estimated),
    enrichmentUsed: finiteNumber(data.enrichment_used),
    enrichmentFailed: finiteNumber(data.enrichment_failed),
  };
}

export interface RunErrorView {
  source: string | null;
  categoryId: string | null;
  keyword: string | null;
  feedId: string | null;
  code: string | null;
  message: string | null;
  retryable: boolean | null;
  at: string | null;
}

export function readRunErrors(errors: Array<Record<string, unknown>>): RunErrorView[] {
  const view: RunErrorView[] = [];
  if (!Array.isArray(errors)) return view;
  for (const item of errors) {
    const error = asRecord(item);
    if (error === null) continue;
    view.push({
      source: textOrNull(error.source),
      categoryId: textOrNull(error.category_id),
      keyword: textOrNull(error.keyword),
      feedId: textOrNull(error.feed_id),
      code: textOrNull(error.code),
      message: textOrNull(error.message),
      retryable: typeof error.retryable === "boolean" ? error.retryable : null,
      at: textOrNull(error.at),
    });
  }
  return view;
}

export function readSkipReason(value: unknown): string | null {
  return textOrNull(value);
}

export function isTerminalRunStatus(status: string): boolean {
  return status === "completed" || status === "partial" || status === "failed";
}

export function frequencyHours(frequency: string): number {
  switch (frequency) {
    case "daily":
      return 24;
    case "weekly":
      return 168;
    case "monthly":
      return 720;
    default:
      return 168;
  }
}
