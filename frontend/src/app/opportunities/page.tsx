"use client";

import Link from "next/link";
import { useState } from "react";
import { RefreshCw, Search, Sparkles } from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { useToast } from "@/components/toast";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import { faDate, faNumber, labelOf, LONG_FORM_LABELS, STATUS_LABELS, statusTone } from "@/lib/format";
import type { Cycle, Opportunity, Page } from "@/lib/types";
import { useResource } from "@/lib/use-api";

interface OpportunityList {
  items: Opportunity[];
  total: number;
  limit: number;
  offset: number;
}

export default function OpportunitiesPage() {
  const { can } = useAuth();
  const { push } = useToast();
  const cycles = useResource<Page<Cycle>>("opportunities:cycles", () =>
    apiGet<Page<Cycle>>("/cycles", { limit: 30 }),
  );

  if (cycles.loading) return <LoadingBlock />;
  if (cycles.error) return <ErrorState message={cycles.error} retry={cycles.reload} />;

  const cycle = cycles.data?.items[0];
  if (!cycle) {
    return (
      <>
        <PageHeader
          title="فرصت‌های محتوا"
          subtitle="خوشه‌های موضوعی کشف‌شده در هر چرخه را اینجا مرور کنید."
        />
        <Card>
          <EmptyState
            title="چرخه‌ای وجود ندارد"
            description="پس از ساخت و اجرای اولین چرخه کشف، فرصت‌های محتوا اینجا نمایش داده می‌شوند."
            action={<Link className="button" href="/cycles">مدیریت چرخه‌ها</Link>}
          />
        </Card>
      </>
    );
  }

  return (
    <OpportunitiesWorkspace
      cycles={cycles.data?.items ?? []}
      cycle={cycle}
      canRebuild={can("content.manage")}
      onRebuilt={() => {
        cycles.reload();
        push({ title: "خوشه‌ها بازسازی شدند", tone: "success" });
      }}
    />
  );
}

function OpportunitiesWorkspace({
  cycles,
  cycle,
  canRebuild,
  onRebuilt,
}: {
  cycles: Cycle[];
  cycle: Cycle;
  canRebuild: boolean;
  onRebuilt: () => void;
}) {
  const [cycleId, setCycleId] = useState(cycle.id);
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const opportunities = useResource<OpportunityList>(
    `opportunities:${cycleId}:${category}:${status}:${minScore}:${search}`,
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
  const highPriority = items.filter((item) => item.opportunity_score >= 80).length;
  const average = items.length
    ? items.reduce((sum, item) => sum + item.opportunity_score, 0) / items.length
    : 0;
  const totalMembers = items.reduce((sum, item) => sum + item.member_count, 0);

  async function rebuild() {
    setBusy(true);
    setActionError(null);
    try {
      await apiPost(`/cycles/${cycleId}/clusters/rebuild`);
      opportunities.reload();
      onRebuilt();
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function resetFilters() {
    setCategory("");
    setStatus("");
    setMinScore(0);
    setSearchDraft("");
    setSearch("");
  }

  return (
    <>
      <PageHeader
        eyebrow="CONTENT OPPORTUNITIES"
        title="فرصت‌های محتوا"
        subtitle="خوشه‌های موضوعی با امتیاز ترکیبی، تنوع منبع و اعضای قابل بررسی."
        actions={
          <div className="header-actions">
            <label className="cycle-select">
              <span className="tiny muted">چرخه</span>
              <select value={cycleId} onChange={(event) => setCycleId(event.target.value)} aria-label="انتخاب چرخه">
                {cycles.map((item) => (
                  <option key={item.id} value={item.id}>
                    {faDate(item.created_at)} · {labelOf(STATUS_LABELS, item.status)}
                  </option>
                ))}
              </select>
            </label>
            {canRebuild ? (
              <button type="button" className="button button-ghost" onClick={rebuild} disabled={busy}>
                <RefreshCw size={15} className={busy ? "spin" : undefined} aria-hidden="true" />
                {busy ? "در حال بازسازی…" : "بازسازی خوشه‌ها"}
              </button>
            ) : null}
          </div>
        }
      />

      {actionError ? (
        <InlineAlert tone="error" title="بازسازی انجام نشد">
          {actionError}
        </InlineAlert>
      ) : null}

      <div className="stat-grid stat-grid-4">
        <StatCard label="فرصت‌های یافت‌شده" value={faNumber(items.length)} tone="sky" hint={`از ${faNumber(opportunities.data?.total ?? 0)} خوشه`} />
        <StatCard label="میانگین امتیاز" value={faNumber(Math.round(average))} tone="green" hint="امتیاز ترکیبی ۰ تا ۱۰۰" />
        <StatCard label="اولویت بالا" value={faNumber(highPriority)} tone="amber" hint="امتیاز ۸۰ و بالاتر" />
        <StatCard label="موضوعات عضو" value={faNumber(totalMembers)} tone="violet" hint="مجموع اعضای خوشه‌ها" />
      </div>

      <Card className="filter-card">
        <div className="filters">
          <label className="field">
            <span className="field-label">دسته</span>
            <select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="">همه</option>
              <option value="ai">هوش مصنوعی</option>
              <option value="academic">آکادمیک</option>
            </select>
          </label>
          <label className="field">
            <span className="field-label">وضعیت</span>
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">همه</option>
              <option value="active">فعال</option>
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
          <button type="button" className="button button-ghost button-small" onClick={resetFilters}>
            پاک‌کردن فیلترها
          </button>
        </div>
      </Card>

      <SectionCard
        title="خوشه‌های موضوعی"
        description="هر خوشه چند موضوع مشابه را با تنوع منابع گروه‌بندی می‌کند."
      >
        {opportunities.loading ? <LoadingBlock label="در حال خواندن فرصت‌ها…" /> : null}
        {opportunities.error ? <ErrorState message={opportunities.error} retry={opportunities.reload} /> : null}
        {!opportunities.loading && items.length === 0 ? (
          <EmptyState
            title="فرصتی یافت نشد"
            description={
              canRebuild
                ? "با بازسازی خوشه‌ها یا تغییر فیلترها دوباره تلاش کنید."
                : "با تغییر فیلترها دوباره تلاش کنید."
            }
            action={
              canRebuild ? (
                <button type="button" className="button" onClick={rebuild} disabled={busy}>
                  <Sparkles size={15} aria-hidden="true" />
                  بازسازی خوشه‌ها
                </button>
              ) : undefined
            }
          />
        ) : null}

        {items.length > 0 ? (
          <div className="package-grid">
            {items.map((item) => {
              const open = expanded === item.id;
              return (
                <Card as="article" key={item.id} className="package-card">
                  <div className="package-head">
                    <div>
                      <div className="header-actions">
                        <Badge tone={item.category_slug === "ai" ? "sky" : "amber"}>
                          {item.category_name}
                        </Badge>
                        <Badge tone={statusTone(item.status)}>{labelOf(STATUS_LABELS, item.status)}</Badge>
                      </div>
                      <h3>{item.title}</h3>
                    </div>
                    <div className="score-hero">
                      <span className="score-number tone-green">{faNumber(Math.round(item.opportunity_score))}</span>
                      <span className="tiny muted">امتیاز</span>
                    </div>
                  </div>

                  {item.summary ? <p className="small muted clamp-2">{item.summary}</p> : null}

                  <div className="package-channels">
                    <span className="package-channel">
                      <strong>{faNumber(item.member_count)}</strong> موضوع عضو
                    </span>
                    <span className="package-channel">
                      <strong>{faNumber(item.members.reduce((sum, member) => sum + member.sources.length, 0))}</strong> منبع
                    </span>
                  </div>

                  <div className="button-row">
                    <button
                      type="button"
                      className="button button-small button-ghost"
                      aria-expanded={open}
                      onClick={() => setExpanded(open ? null : item.id)}
                    >
                      {open ? "بستن اعضا" : "مشاهده اعضا"}
                    </button>
                    <Link
                      className="button button-small button-ghost"
                      href={`/cycles/${cycleId}/topics`}
                    >
                      موضوعات چرخه
                    </Link>
                  </div>

                  {open ? (
                    <div className="stack">
                      {item.members.map((member) => (
                        <div key={member.topic_id} className="detail-panel">
                          <div className="inline-between">
                            <strong className="small">{member.title}</strong>
                            <span className="mono small">{faNumber(Math.round(member.overall_score))}</span>
                          </div>
                          <div className="header-actions">
                            <Badge tone={statusTone(member.status)}>{labelOf(STATUS_LABELS, member.status)}</Badge>
                            {member.keyword ? <span className="tiny muted">کلیدواژه: {member.keyword}</span> : null}
                            <span className="tiny muted">بلندمدت: {labelOf(LONG_FORM_LABELS, member.long_form_suitability)}</span>
                          </div>
                          {member.sources.length > 0 ? (
                            <ul className="source-links">
                              {member.sources.slice(0, 4).map((source) => (
                                <li key={source.url}>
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
                  ) : null}
                </Card>
              );
            })}
          </div>
        ) : null}
      </SectionCard>
    </>
  );
}
