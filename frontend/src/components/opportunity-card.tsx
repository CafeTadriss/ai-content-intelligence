"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  ArrowLeft,
  ChevronDown,
  ExternalLink,
  Layers,
  Merge,
  Scissors,
  Sparkles,
} from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import { useToast } from "@/components/toast";
import { Badge, InlineAlert, ProgressBar } from "@/components/ui";
import { apiPost, errorMessage } from "@/lib/api";
import { faNumber, labelOf, LONG_FORM_LABELS, STATUS_LABELS, statusTone, CATEGORY_LABELS } from "@/lib/format";
import type { Opportunity } from "@/lib/types";

const BREAKDOWN_LABELS: Record<string, string> = {
  member_count: "تعداد موضوع عضو",
  source_diversity: "تنوع منبع",
  average_score: "میانگین امتیاز موضوع‌ها",
  recency: "تازگی",
  long_form: "مناسب‌بودن بلندمدت",
};

function breakdownRows(breakdown: Record<string, unknown>): Array<{ key: string; value: number }> {
  return Object.entries(breakdown)
    .map(([key, value]) => ({ key, value: typeof value === "number" ? value : Number(value) }))
    .filter((row) => Number.isFinite(row.value));
}

export function OpportunityCard({
  opportunity,
  cycleId,
  siblings,
  canManage,
  onChanged,
}: {
  opportunity: Opportunity;
  cycleId: string;
  siblings: Opportunity[];
  canManage: boolean;
  onChanged: () => void;
}) {
  const { user } = useAuth();
  const { push } = useToast();
  const [open, setOpen] = useState(false);
  const [mergeTarget, setMergeTarget] = useState("");
  const [splitTitle, setSplitTitle] = useState("");
  const [splitIds, setSplitIds] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const sourceCount = opportunity.members.reduce((sum, member) => sum + member.sources.length, 0);
  const breakdown = useMemo(() => breakdownRows(opportunity.score_breakdown), [opportunity.score_breakdown]);
  const actor = user?.username || "editor";
  const mergeOptions = siblings.filter((item) => item.id !== opportunity.id);

  async function merge() {
    if (!mergeTarget) return;
    setBusy("merge");
    setError(null);
    try {
      await apiPost(`/clusters/${opportunity.id}/merge`, {
        source_cluster_ids: [mergeTarget],
        actor,
      });
      push({ title: "خوشه‌ها ادغام شدند", tone: "success" });
      setMergeTarget("");
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  async function split() {
    if (splitIds.size === 0 || !splitTitle.trim()) return;
    setBusy("split");
    setError(null);
    try {
      await apiPost(`/clusters/${opportunity.id}/split`, {
        topic_ids: [...splitIds],
        title: splitTitle.trim(),
        actor,
      });
      push({ title: "خوشه جدید جدا شد", tone: "success" });
      setSplitIds(new Set());
      setSplitTitle("");
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  function toggleSplit(id: string) {
    setSplitIds((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <article className="opportunity-card">
      <div className="opportunity-head">
        <div className="opportunity-title">
          <span className="opportunity-mark" aria-hidden="true">
            <Sparkles size={17} />
          </span>
          <div>
            <div className="opportunity-badges">
              <Badge tone={opportunity.category_slug === "ai" ? "sky" : "amber"}>
                {CATEGORY_LABELS[opportunity.category_slug] ?? opportunity.category_name}
              </Badge>
              <Badge tone={statusTone(opportunity.status)}>{labelOf(STATUS_LABELS, opportunity.status)}</Badge>
            </div>
            <h3>{opportunity.title}</h3>
          </div>
        </div>
        <div className="opportunity-score" aria-label={`امتیاز فرصت ${Math.round(opportunity.opportunity_score)}`}>
          <strong>{faNumber(Math.round(opportunity.opportunity_score))}</strong>
          <small>امتیاز فرصت</small>
        </div>
      </div>

      {opportunity.summary ? <p className="opportunity-summary">{opportunity.summary}</p> : null}

      <div className="opportunity-metrics">
        <span>
          <Layers size={13} aria-hidden="true" /> {faNumber(opportunity.member_count)} موضوع عضو
        </span>
        <span>
          <ExternalLink size={13} aria-hidden="true" /> {faNumber(sourceCount)} منبع
        </span>
        {opportunity.members.some((member) => member.long_form_suitability === "high") ? (
          <span className="tone-green">حداقل یک موضوع مناسب بلندمدت</span>
        ) : null}
      </div>

      <div className="opportunity-actions">
        <button
          type="button"
          className="button button-ghost button-small"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          <ChevronDown size={14} aria-hidden="true" className={open ? "flip-vertical" : undefined} />
          {open ? "بستن جزئیات" : "جزئیات، اعضا و امتیازدهی"}
        </button>
        <Link className="button button-ghost button-small" href={`/cycles/${cycleId}/topics`}>
          موضوعات چرخه
          <ArrowLeft size={14} aria-hidden="true" />
        </Link>
      </div>

      {open ? (
        <div className="opportunity-body">
          {breakdown.length > 0 ? (
            <div className="score-list">
              {breakdown.map((row) => (
                <div className="score-row" key={row.key}>
                  <span>{BREAKDOWN_LABELS[row.key] ?? row.key}</span>
                  <div className="score-bar">
                    <ProgressBar current={Math.min(row.value, 100)} total={100} compact />
                  </div>
                  <span className="mono small">{faNumber(Math.round(row.value))}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="muted small">جزئیات امتیازدهی برای این خوشه ثبت نشده است.</p>
          )}

          <div className="opportunity-members">
            {opportunity.members.map((member) => (
              <div className="opportunity-member" key={member.topic_id}>
                <div className="opportunity-member-head">
                  <Link className="table-link" href={`/cycles/${cycleId}/topics/${member.topic_id}`}>
                    {member.title}
                  </Link>
                  <span className="mono small">{faNumber(Math.round(member.overall_score))}</span>
                </div>
                <div className="opportunity-member-meta">
                  <Badge tone={statusTone(member.status)}>{labelOf(STATUS_LABELS, member.status)}</Badge>
                  <span className="tiny muted">بلندمدت: {labelOf(LONG_FORM_LABELS, member.long_form_suitability)}</span>
                  {member.keyword ? <span className="tiny muted">کلیدواژه: {member.keyword}</span> : null}
                  <span className="tiny muted">{faNumber(member.sources.length)} منبع</span>
                </div>
                {member.sources.length > 0 ? (
                  <ul className="source-links">
                    {member.sources.slice(0, 4).map((source) => (
                      <li key={`${member.topic_id}-${source.url}`}>
                        <a href={source.url} target="_blank" rel="noreferrer noopener">
                          {source.title || source.url}
                        </a>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ))}
          </div>

          {canManage ? (
            <div className="opportunity-manage">
              <div className="opportunity-manage-block">
                <strong>
                  <Merge size={14} aria-hidden="true" /> ادغام با فرصت دیگر
                </strong>
                <div className="opportunity-manage-row">
                  <select value={mergeTarget} onChange={(event) => setMergeTarget(event.target.value)}>
                    <option value="">یک فرصت را انتخاب کنید…</option>
                    {mergeOptions.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.title}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="button button-small"
                    onClick={merge}
                    disabled={!mergeTarget || busy === "merge"}
                  >
                    ادغام در این فرصت
                  </button>
                </div>
              </div>

              <div className="opportunity-manage-block">
                <strong>
                  <Scissors size={14} aria-hidden="true" /> جدا کردن اعضا به فرصت تازه
                </strong>
                <div className="opportunity-split-list">
                  {opportunity.members.map((member) => (
                    <label key={`split-${member.topic_id}`} className="opportunity-split-item">
                      <input
                        type="checkbox"
                        checked={splitIds.has(member.topic_id)}
                        onChange={() => toggleSplit(member.topic_id)}
                      />
                      <span>{member.title}</span>
                    </label>
                  ))}
                </div>
                <div className="opportunity-manage-row">
                  <input
                    value={splitTitle}
                    onChange={(event) => setSplitTitle(event.target.value)}
                    placeholder="عنوان فرصت جدید"
                    maxLength={500}
                  />
                  <button
                    type="button"
                    className="button button-small"
                    onClick={split}
                    disabled={splitIds.size === 0 || !splitTitle.trim() || busy === "split"}
                  >
                    جدا کردن
                  </button>
                </div>
              </div>
            </div>
          ) : null}

          {error ? (
            <InlineAlert tone="error" title="عملیات انجام نشد">
              {error}
            </InlineAlert>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}
