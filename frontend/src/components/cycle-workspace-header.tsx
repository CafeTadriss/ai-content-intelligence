"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CalendarClock,
  ChevronDown,
  Layers,
  Loader2,
  Play,
  ShieldCheck,
} from "lucide-react";

import { useToast } from "@/components/toast";
import { Badge, InlineAlert, ProgressBar } from "@/components/ui";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { CATEGORY_LABELS, faDate, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { CycleOverview } from "@/lib/types";
import { usePolling, useResource } from "@/lib/use-api";

/**
 * Persistent header for every page inside one cycle. It is intentionally
 * compact: identity, real status, real progress and the two operations the
 * backend actually supports (start discovery, open the workspace).
 */
export function CycleWorkspaceHeader({ cycleId }: { cycleId: string }) {
  const overview = useResource<CycleOverview>(`cycle:overview:${cycleId}`, () =>
    apiGet<CycleOverview>(`/cycles/${cycleId}/overview`),
  );
  const { push } = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  const cycle = overview.data;
  const running = cycle?.status === "running";

  usePolling(running, overview.reload, 5000);

  const start = useCallback(async () => {
    if (!cycle || busy) return;
    setBusy(true);
    setError(null);
    try {
      await apiPost(`/cycles/${cycle.id}/discovery/start`);
      push({ title: "کشف موضوع آغاز شد", description: "پیشرفت واقعی در همین صفحه به‌روز می‌شود.", tone: "success" });
      overview.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
      setMenuOpen(false);
    }
  }, [busy, cycle, overview, push]);

  const title = cycle?.name?.trim() || (cycle ? `چرخه ${faDate(cycle.created_at)}` : "چرخه محتوا");
  const categories = Object.keys(cycle?.category_targets ?? {});

  return (
    <section className="cycle-workspace-header" aria-label="سربرگ چرخه">
      <div className="cwh-glow" aria-hidden="true" />
      <div className="cwh-body">
        <div className="cwh-identity">
          <span className="cwh-mark" aria-hidden="true">
            <Layers size={20} />
          </span>
          <div className="cwh-copy">
            <p className="cwh-eyebrow">CONTENT CYCLE WORKSPACE</p>
            <h1>{title}</h1>
            <div className="cwh-meta">
              <span className="mono" dir="ltr">
                #{cycleId.slice(0, 8)}
              </span>
              <span>
                <CalendarClock size={13} aria-hidden="true" /> {faDate(cycle?.created_at)}
              </span>
              {categories.map((slug) => (
                <span className="cwh-category" key={slug}>
                  {CATEGORY_LABELS[slug] ?? slug}
                  {cycle?.category_targets[slug] !== undefined
                    ? ` · ${faNumber(cycle.category_targets[slug])}`
                    : ""}
                </span>
              ))}
            </div>
          </div>
        </div>

        <div className="cwh-side">
          <div className="cwh-status-row">
            <Badge tone={statusTone(cycle?.status ?? "pending")}>
              {labelOf(STATUS_LABELS, cycle?.status ?? "pending")}
            </Badge>
            <span className="cwh-stage">{cycle?.stats.current_stage ?? "—"}</span>
          </div>
          <div className="cwh-progress">
            <div className="cwh-progress-labels">
              <span>پیشرفت مراحل</span>
              <strong>{faNumber(cycle?.stats.progress_percent ?? 0)}٪</strong>
            </div>
            <ProgressBar current={cycle?.stats.progress_percent ?? 0} total={100} compact />
          </div>
          {cycle && cycle.stats.pending_actions > 0 ? (
            <Link className="cwh-pending" href={`/cycles/${cycleId}/approvals`}>
              <AlertTriangle size={14} aria-hidden="true" />
              {faNumber(cycle.stats.pending_actions)} مورد نیازمند اقدام
              <ArrowLeft size={13} aria-hidden="true" />
            </Link>
          ) : null}
        </div>

        <div className="cwh-actions">
          <Link className="button button-ghost button-small" href={`/cycles/${cycleId}`}>
            نمای کلی
            <ArrowLeft size={14} aria-hidden="true" />
          </Link>
          <div className="cwh-menu-anchor">
            <button
              type="button"
              className="button button-small"
              onClick={() => setMenuOpen((open) => !open)}
              aria-expanded={menuOpen}
              aria-haspopup="menu"
            >
              عملیات چرخه
              <ChevronDown size={14} aria-hidden="true" />
            </button>
            {menuOpen ? (
              <div className="cwh-menu" role="menu">
                <button type="button" role="menuitem" onClick={start} disabled={busy || running}>
                  {busy ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
                  {running ? "کشف در حال اجراست" : "شروع کشف موضوع"}
                </button>
                <Link role="menuitem" href={`/cycles/${cycleId}/inputs`}>
                  <ShieldCheck size={14} aria-hidden="true" />
                  ورود منابع
                </Link>
                <Link role="menuitem" href={`/cycles/${cycleId}/monitoring`}>
                  <CalendarClock size={14} aria-hidden="true" />
                  پایش فرآیند
                </Link>
              </div>
            ) : null}
          </div>
        </div>
      </div>
      {error ? (
        <div className="cwh-alert">
          <InlineAlert tone="error" title="عملیات انجام نشد">
            {error}
          </InlineAlert>
        </div>
      ) : null}
    </section>
  );
}
