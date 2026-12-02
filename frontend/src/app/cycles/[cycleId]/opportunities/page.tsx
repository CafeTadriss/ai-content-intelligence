"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import { ArrowLeft, Layers, RefreshCw, Search, Sparkles } from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import { OpportunityCard } from "@/components/opportunity-card";
import { useToast } from "@/components/toast";
import {
  Badge,
  EmptyState,
  ErrorState,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { CycleOverview, Opportunity } from "@/lib/types";
import { useResource } from "@/lib/use-api";

interface OpportunityList {
  items: Opportunity[];
  total: number;
  limit: number;
  offset: number;
}

export default function CycleOpportunitiesPage() {
  const params = useParams<{ cycleId: string }>();
  const cycleId = params.cycleId;
  const { user } = useAuth();
  const { push } = useToast();

  const overview = useResource<CycleOverview>(`cycle:overview:${cycleId}`, () =>
    apiGet<CycleOverview>(`/cycles/${cycleId}/overview`),
  );
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const opportunities = useResource<OpportunityList>(
    `cycle:opportunities:${cycleId}:${category}:${status}:${minScore}:${search}`,
    () =>
      apiGet<OpportunityList>(`/cycles/${cycleId}/opportunities`, {
        category: category || undefined,
        status: status || undefined,
        min_score: minScore > 0 ? minScore : undefined,
        search: search || undefined,
        limit: 200,
      }),
  );

  const items = opportunities.data?.items ?? [];
  const stats = useMemo(() => {
    const average = items.length
      ? items.reduce((sum, item) => sum + item.opportunity_score, 0) / items.length
      : 0;
    return {
      total: opportunities.data?.total ?? items.length,
      average: Math.round(average),
      high: items.filter((item) => item.opportunity_score >= 80).length,
      members: items.reduce((sum, item) => sum + item.member_count, 0),
      sources: items.reduce(
        (sum, item) => sum + item.members.reduce((inner, member) => inner + member.sources.length, 0),
        0,
      ),
    };
  }, [items, opportunities.data?.total]);

  const canManage = Boolean(user?.is_admin);

  async function rebuild() {
    setBusy(true);
    setError(null);
    try {
      const result = await apiPost<{ clusters: number; assigned_topics: number }>(
        `/cycles/${cycleId}/clusters/rebuild`,
      );
      push({
        title: "خوشه‌ها بازسازی شدند",
        description: `${faNumber(result.clusters)} فرصت از ${faNumber(result.assigned_topics)} موضوع ساخته شد.`,
        tone: "success",
      });
      opportunities.reload();
      overview.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const cycle = overview.data;

  return (
    <>
      <PageHeader
        eyebrow="CYCLE OPPORTUNITIES"
        title="فرصت‌های محتوا"
        subtitle="هر فرصت یک خوشه واقعی از موضوعات و منابع مرتبط است؛ امتیاز، اعضا و منبع هر مورد قابل بررسی است."
        actions={
          <div className="header-actions">
            <button type="button" className="button button-ghost button-small" onClick={opportunities.reload}>
              <RefreshCw size={14} aria-hidden="true" />
              به‌روزرسانی
            </button>
            {canManage ? (
              <button type="button" className="button button-small" onClick={rebuild} disabled={busy}>
                <Sparkles size={14} aria-hidden="true" />
                {busy ? "در حال بازسازی…" : "بازسازی خوشه‌ها"}
              </button>
            ) : null}
            <Link className="button button-ghost button-small" href={`/cycles/${cycleId}/topics`}>
              فهرست موضوعات
              <ArrowLeft size={14} aria-hidden="true" />
            </Link>
          </div>
        }
      />

      <div className="input-context-bar">
        <span className="input-context-title">
          <Layers size={16} aria-hidden="true" />
          {cycle?.name?.trim() || `چرخه ${cycleId.slice(0, 8)}`}
        </span>
        <Badge tone={statusTone(cycle?.status ?? "pending")}>
          {labelOf(STATUS_LABELS, cycle?.status ?? "pending")}
        </Badge>
        <span className="muted small">{cycle?.stats.current_stage ?? "در حال خواندن وضعیت…"}</span>
      </div>

      {error ? (
        <InlineAlert tone="error" title="بازسازی انجام نشد">
          {error}
        </InlineAlert>
      ) : null}

      <div className="stat-grid stat-grid-4">
        <StatCard label="فرصت‌های این چرخه" value={stats.total} hint="خوشه‌های موضوعی" tone="sky" />
        <StatCard label="میانگین امتیاز" value={stats.average} hint="امتیاز ترکیبی ۰ تا ۱۰۰" tone="green" />
        <StatCard label="اولویت بالا" value={stats.high} hint="امتیاز ۸۰ و بالاتر" tone="amber" />
        <StatCard label="منابع پشتیبان" value={stats.sources} hint={`${faNumber(stats.members)} موضوع عضو`} tone="violet" />
      </div>

      <SectionCard title="فیلترها" description="همه فیلترها روی داده واقعی همان چرخه اعمال می‌شوند.">
        <div className="filters">
          <label className="field">
            <span className="field-label">دسته</span>
            <select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="">همه دسته‌ها</option>
              <option value="ai">هوش مصنوعی</option>
              <option value="academic">آکادمیک</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">وضعیت</span>
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">همه وضعیت‌ها</option>
              <option value="active">فعال</option>
              <option value="merged">ادغام‌شده</option>
              <option value="archived">بایگانی</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">حداقل امتیاز</span>
            <input
              type="number"
              min={0}
              max={100}
              value={minScore}
              onChange={(event) => setMinScore(Number(event.target.value))}
            />
          </label>
          <label className="field field-grow">
            <span className="field-label">جست‌وجو</span>
            <div className="input-with-button">
              <input
                value={searchDraft}
                onChange={(event) => setSearchDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") setSearch(searchDraft.trim());
                }}
                placeholder="عنوان یا خلاصه فرصت…"
              />
              <button type="button" className="button button-small" onClick={() => setSearch(searchDraft.trim())}>
                <Search size={14} aria-hidden="true" />
                جست‌وجو
              </button>
            </div>
          </label>
          <button
            type="button"
            className="button button-ghost button-small"
            onClick={() => {
              setCategory("");
              setStatus("");
              setMinScore(0);
              setSearchDraft("");
              setSearch("");
            }}
          >
            پاک‌کردن فیلترها
          </button>
        </div>
      </SectionCard>

      {opportunities.loading && !opportunities.data ? (
        <LoadingBlock label="در حال خواندن فرصت‌های چرخه…" />
      ) : null}
      {opportunities.error ? <ErrorState message={opportunities.error} retry={opportunities.reload} /> : null}
      {opportunities.data && items.length === 0 ? (
        <EmptyState
          title="فرصتی ساخته نشده است"
          description={
            canManage
              ? "پس از ورود منابع و کشف موضوعات، خوشه‌ها را بازسازی کنید تا فرصت‌ها ساخته شوند."
              : "پس از کشف موضوعات و ساخت خوشه‌ها، فرصت‌ها اینجا نمایش داده می‌شوند."
          }
          action={
            <Link className="button button-ghost" href={`/cycles/${cycleId}/inputs`}>
              ورود منابع به چرخه
            </Link>
          }
        />
      ) : null}

      {items.length > 0 ? (
        <div className="opportunity-grid">
          {items.map((item) => (
            <OpportunityCard
              key={item.id}
              opportunity={item}
              cycleId={cycleId}
              siblings={items}
              canManage={canManage}
              onChanged={() => {
                opportunities.reload();
                overview.reload();
              }}
            />
          ))}
        </div>
      ) : null}
    </>
  );
}
