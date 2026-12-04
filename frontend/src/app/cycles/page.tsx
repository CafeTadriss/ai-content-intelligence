"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  Compass,
  FileText,
  FolderKanban,
  Layers,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import { useToast } from "@/components/toast";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  ProgressBar,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiDelete, apiGet, apiPost, errorMessage } from "@/lib/api";
import { CATEGORY_LABELS, faDate, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { Category, CycleOverview, Page, RuntimeLimits, WorkflowStartResponse } from "@/lib/types";
import { useResource } from "@/lib/use-api";

const STATUS_OPTIONS = [
  ["all", "همه وضعیت‌ها"],
  ["pending", "آماده شروع"],
  ["running", "در حال اجرا"],
  ["completed", "تکمیل‌شده"],
  ["partial", "ناقص"],
  ["failed", "ناموفق"],
  ["cancelled", "لغوشده"],
] as const;

const RANGE_OPTIONS = [
  ["all", "همه زمان‌ها"],
  ["7", "۷ روز اخیر"],
  ["30", "۳۰ روز اخیر"],
  ["90", "۹۰ روز اخیر"],
] as const;

export default function CyclesPage() {
  const { push } = useToast();
  const { can, user } = useAuth();
  const cycles = useResource<Page<CycleOverview>>("cycles:overview", () =>
    apiGet<Page<CycleOverview>>("/cycles/overview", { limit: 100 }),
  );
  const limits = useResource<RuntimeLimits>("runtime-limits", () => apiGet<RuntimeLimits>("/writer-config/limits"));
  const categories = useResource<Category[]>("cycles:categories", () => apiGet<Category[]>("/categories"));

  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<(typeof STATUS_OPTIONS)[number][0]>("all");
  const [range, setRange] = useState<(typeof RANGE_OPTIONS)[number][0]>("all");
  const [workspace, setWorkspace] = useState("all");
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const items = cycles.data?.items ?? [];
  const activeCategories = (categories.data ?? []).filter((category) => category.is_active);
  const scopedUser = Boolean(user && !user.is_admin);
  const effectiveCategoryId =
    categoryId || (activeCategories.length === 1 ? activeCategories[0]?.id ?? "" : "");
  const workspaceOptions = useMemo(() => {
    const map = new Map<string, string>();
    for (const cycle of items) {
      if (cycle.workspace_category_id) {
        map.set(cycle.workspace_category_id, cycle.workspace_category_name ?? "فضای کاری");
      }
    }
    return Array.from(map.entries());
  }, [items]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const cutoff = range === "all" ? null : Date.now() - Number(range) * 24 * 60 * 60 * 1000;
    return items.filter((cycle) => {
      if (status !== "all" && cycle.status !== status) return false;
      if (cutoff !== null && new Date(cycle.created_at).getTime() < cutoff) return false;
      if (workspace !== "all" && cycle.workspace_category_id !== workspace) return false;
      if (!needle) return true;
      return (
        (cycle.name ?? "").toLowerCase().includes(needle) ||
        cycle.id.toLowerCase().includes(needle) ||
        (cycle.description ?? "").toLowerCase().includes(needle) ||
        (cycle.workspace_category_name ?? "").toLowerCase().includes(needle)
      );
    });
  }, [items, query, status, range, workspace]);

  const summary = useMemo(
    () => ({
      total: items.length,
      running: items.filter((cycle) => cycle.status === "running").length,
      waiting: items.filter((cycle) => cycle.stats.pending_actions > 0).length,
      completed: items.filter((cycle) => cycle.status === "completed").length,
    }),
    [items],
  );

  const values = limits.data?.values ?? {};

  async function createCycle() {
    if (!name.trim() || creating) return;
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await apiPost<CycleOverview>("/cycles", {
        name: name.trim(),
        description: description.trim() || null,
        category_id: effectiveCategoryId || null,
      });
      const workspaceLabel = created.workspace_category_name
        ? ` در فضای کاری «${created.workspace_category_name}»`
        : "";
      setNotice(`چرخه «${created.name ?? "بدون نام"}»${workspaceLabel} ساخته شد و آماده شروع است.`);
      setName("");
      setDescription("");
      setCategoryId("");
      setCreateOpen(false);
      cycles.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setCreating(false);
    }
  }

  async function deleteCycle(cycle: CycleOverview) {
    const label = cycle.name?.trim() || `چرخه ${faDate(cycle.created_at)}`;
    const confirmed = window.confirm(
      `حذف «${label}» همه موضوعات، تأییدها، پژوهش‌ها و محتوای این چرخه را پاک می‌کند. این کار برگشت‌پذیر نیست. ادامه می‌دهید؟`,
    );
    if (!confirmed) return;
    setDeleting(cycle.id);
    setError(null);
    setNotice(null);
    try {
      await apiDelete(`/cycles/${cycle.id}`);
      push({ title: "چرخه حذف شد", description: label, tone: "success" });
      cycles.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setDeleting(null);
    }
  }

  async function startDiscovery(cycle: CycleOverview) {
    setBusy(cycle.id);
    setError(null);
    setNotice(null);
    try {
      const started = await apiPost<WorkflowStartResponse>(`/cycles/${cycle.id}/discovery/start`);
      push({
        title: "کشف موضوع آغاز شد",
        description: `وضعیت: ${labelOf(STATUS_LABELS, started.status)}`,
        tone: "success",
      });
      cycles.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="چرخه‌های محتوا"
        title="چرخه‌های محتوا"
        subtitle="هر چرخه یک جریان کامل از ورود منابع تا انتشار است. اهداف از تنظیمات نویسنده خوانده می‌شوند و هیچ عددی در رابط ثابت نیست."
        actions={
          <div className="header-actions">
            <button type="button" className="button button-ghost button-small" onClick={cycles.reload}>
              <RefreshCw size={14} aria-hidden="true" />
              به‌روزرسانی
            </button>
            <button type="button" className="button button-small" onClick={() => setCreateOpen((open) => !open)}>
              {createOpen ? <ChevronDown size={15} aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />}
              {createOpen ? "بستن فرم" : "چرخه جدید"}
            </button>
          </div>
        }
      />

      {error ? <InlineAlert tone="error" title="عملیات انجام نشد">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <div className="stat-grid stat-grid-4">
        <StatCard label="کل چرخه‌ها" value={summary.total} hint="همه چرخه‌های ثبت‌شده" tone="neutral" />
        <StatCard label="در حال اجرا" value={summary.running} hint="جریان فعال" tone={summary.running > 0 ? "amber" : "neutral"} />
        <StatCard label="نیازمند اقدام" value={summary.waiting} hint="دروازه انسانی باز" tone={summary.waiting > 0 ? "amber" : "green"} />
        <StatCard label="تکمیل‌شده" value={summary.completed} hint="آماده انتشار" tone="green" />
      </div>

      {createOpen ? (
        <SectionCard
          title="ساخت چرخه تازه"
          description="نام و توضیح ذخیره می‌شوند. ساخت چرخه به‌معنای شروع خودکار فرآیند نیست."
        >
          <div className="cycle-create-grid">
            <Field label="نام چرخه" hint="برای پیدا کردن آسان در فهرست؛ حداکثر ۲۵۵ نویسه.">
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="مثلاً هفته اول آذر — تمرکز بر آموزش عملی"
                maxLength={255}
                autoFocus
              />
            </Field>
            <Field label="فضای کاری (دسته)" hint="چرخه فقط به موضوعات و محتوای همین دسته دسترسی دارد.">
              <select
                value={effectiveCategoryId}
                onChange={(event) => setCategoryId(event.target.value)}
                disabled={activeCategories.length <= 1 && scopedUser}
              >
                {!scopedUser ? <option value="">چرخه مشترک (بدون فضای کاری)</option> : null}
                {activeCategories.map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                  </option>
                ))}
              </select>
              {activeCategories.length === 0 ? (
                <span className="tiny muted">دسته فعالی برای تخصیص وجود ندارد.</span>
              ) : null}
            </Field>
            <Field label="توضیحات (اختیاری)" hint="هدف یا تمرکز این دور تولید محتوا.">
              <textarea
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                rows={3}
                maxLength={2000}
                placeholder="مثلاً تمرکز روی محتوای آکادمیک و ریلز کوتاه"
              />
            </Field>
          </div>

          <div className="cycle-create-summary">
            <Sparkles size={16} aria-hidden="true" />
            <div>
              <strong>تنظیمات فعلی نویسنده (فقط خواندنی)</strong>
              <p className="muted small">
                کشف {faNumber(values.discovery_target_ai ?? 0)} + {faNumber(values.discovery_target_academic ?? 0)} ·
                تأیید {faNumber(values.approval_target_ai ?? 0)} + {faNumber(values.approval_target_academic ?? 0)} ·
                ریلز {faNumber(values.reels_target_ai ?? 0)} + {faNumber(values.reels_target_academic ?? 0)} ·
                بلندمدت {faNumber(values.long_form_target_ai ?? 0)} + {faNumber(values.long_form_target_academic ?? 0)}
              </p>
              <Link className="text-link" href="/writer-config">
                مشاهده و ویرایش تنظیمات نویسنده
              </Link>
            </div>
          </div>

          <div className="cycle-create-actions">
            <button type="button" className="button" onClick={createCycle} disabled={creating || !name.trim()}>
              {creating ? <Loader2 size={15} className="spin" aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />}
              {creating ? "در حال ساخت…" : "ساخت چرخه"}
            </button>
            <button type="button" className="button button-ghost" onClick={() => setCreateOpen(false)}>
              انصراف
            </button>
          </div>
        </SectionCard>
      ) : null}

      <div className="cycle-toolbar">
        <label className="cycle-search">
          <Search size={15} aria-hidden="true" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="جستجو در نام یا شناسه چرخه…"
            aria-label="جستجوی چرخه"
          />
        </label>
        <label className="cycle-filter">
          <span className="tiny muted">وضعیت</span>
          <select value={status} onChange={(event) => setStatus(event.target.value as typeof status)}>
            {STATUS_OPTIONS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="cycle-filter">
          <span className="tiny muted">فضای کاری</span>
          <select value={workspace} onChange={(event) => setWorkspace(event.target.value)}>
            <option value="all">همه فضاهای کاری</option>
            {workspaceOptions.map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="cycle-filter">
          <span className="tiny muted">بازه زمانی</span>
          <select value={range} onChange={(event) => setRange(event.target.value as typeof range)}>
            {RANGE_OPTIONS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <span className="cycle-count muted small">{faNumber(filtered.length)} چرخه</span>
      </div>

      {cycles.loading && !cycles.data ? <LoadingBlock label="در حال خواندن چرخه‌ها…" /> : null}
      {cycles.error ? <ErrorState message={cycles.error} retry={cycles.reload} /> : null}
      {cycles.data && items.length === 0 ? (
        <EmptyState
          title="هنوز چرخه‌ای ساخته نشده است"
          description="اولین چرخه را بسازید تا منابع را وارد کنید و فرآیند را به سیستم بسپارید."
          action={
            <button type="button" className="button" onClick={() => setCreateOpen(true)}>
              <Plus size={15} aria-hidden="true" />
              ساخت اولین چرخه
            </button>
          }
        />
      ) : null}
      {cycles.data && items.length > 0 && filtered.length === 0 ? (
        <EmptyState title="چرخه‌ای با این فیلتر پیدا نشد" description="جستجو یا فیلترها را تغییر دهید." />
      ) : null}

      {filtered.length > 0 ? (
        <div className="cycle-list">
          {filtered.map((cycle) => {
            const stats = cycle.stats;
            const running = cycle.status === "running";
            const categories = Object.keys(cycle.category_targets ?? {});
            return (
              <Card key={cycle.id} className="cycle-card cycle-card-rich">
                <div className="cycle-card-top">
                  <div className="cycle-card-identity">
                    <span className="cycle-avatar" aria-hidden="true">
                      <Layers size={18} />
                    </span>
                    <div>
                      <div className="cycle-card-title-row">
                        <h3>{cycle.name?.trim() || `چرخه ${faDate(cycle.created_at)}`}</h3>
                        <Badge tone={statusTone(cycle.status)}>{labelOf(STATUS_LABELS, cycle.status)}</Badge>
                        {cycle.workspace_category_name ? (
                          <Badge tone="violet">
                            {cycle.workspace_category_name}
                          </Badge>
                        ) : (
                          <Badge tone="neutral">چرخه مشترک</Badge>
                        )}
                        {stats.pending_actions > 0 ? (
                          <Badge tone="amber">{faNumber(stats.pending_actions)} نیازمند اقدام</Badge>
                        ) : null}
                      </div>
                      <div className="cycle-meta">
                        <span className="mono" dir="ltr">#{cycle.id.slice(0, 8)}</span>
                        <span><CalendarClock size={13} aria-hidden="true" /> {faDate(cycle.created_at)}</span>
                        <span><Compass size={13} aria-hidden="true" /> {stats.current_stage}</span>
                        <span>
                          <FolderKanban size={13} aria-hidden="true" />{" "}
                          {cycle.workspace_category_name ?? "چرخه مشترک"}
                        </span>
                        {cycle.created_by ? (
                          <span className="tiny muted">ساخته‌شده توسط {cycle.created_by}</span>
                        ) : null}
                        {categories.map((slug) => (
                          <span key={slug} className="cycle-category-chip">
                            {CATEGORY_LABELS[slug] ?? slug}
                            {cycle.category_targets[slug] !== undefined
                              ? ` · ${faNumber(cycle.category_targets[slug])}`
                              : ""}
                          </span>
                        ))}
                      </div>
                      {cycle.description ? <p className="cycle-description">{cycle.description}</p> : null}
                    </div>
                  </div>
                  <div className="cycle-progress-block">
                    <div className="cwh-progress-labels">
                      <span>پیشرفت مراحل</span>
                      <strong>{faNumber(stats.progress_percent)}٪</strong>
                    </div>
                    <ProgressBar current={stats.progress_percent} total={100} compact />
                    <small className="muted">آخرین فعالیت: {faDate(stats.last_activity)}</small>
                  </div>
                </div>

                <div className="cycle-stat-row">
                  <CycleStat icon={Layers} label="منابع" value={stats.sources_total} hint={`${faNumber(stats.sources_processed)} پردازش‌شده`} />
                  <CycleStat icon={Sparkles} label="فرصت‌ها" value={stats.opportunities_total} hint="خوشه محتوا" />
                  <CycleStat icon={CheckCircle2} label="موضوعات تأییدشده" value={stats.topics_approved} hint={`از ${faNumber(stats.topics_total)} موضوع`} />
                  <CycleStat icon={ShieldCheck} label="انتخاب کانال" value={stats.selections_total} hint="ریلز و بلندمدت" />
                  <CycleStat icon={FileText} label="خروجی‌ها" value={stats.content_total} hint={`${faNumber(stats.content_approved)} تأییدشده`} />
                </div>

                <div className="cycle-actions">
                  <Link className="button button-small" href={`/cycles/${cycle.id}`}>
                    ورود به Workspace
                    <ArrowLeft size={14} aria-hidden="true" />
                  </Link>
                  <Link className="button button-ghost button-small" href={`/cycles/${cycle.id}/inputs`}>
                    ورود منابع
                  </Link>
                  <Link className="button button-ghost button-small" href={`/cycles/${cycle.id}/approvals`}>
                    تأییدها
                  </Link>
                  <button
                    type="button"
                    className="button button-ghost button-small"
                    onClick={() => startDiscovery(cycle)}
                    disabled={running || busy === cycle.id}
                  >
                    {busy === cycle.id ? (
                      <Loader2 size={14} className="spin" aria-hidden="true" />
                    ) : (
                      <Play size={14} aria-hidden="true" />
                    )}
                    {running ? "کشف در حال اجراست" : "شروع کشف"}
                  </button>
                  {can("content.manage") ? (
                    <button
                      type="button"
                      className="button button-ghost button-small button-danger"
                      onClick={() => deleteCycle(cycle)}
                      disabled={deleting === cycle.id || running}
                      title={running ? "چرخه در حال اجراست و حذف نمی‌شود" : "حذف چرخه"}
                    >
                      {deleting === cycle.id ? (
                        <Loader2 size={14} className="spin" aria-hidden="true" />
                      ) : (
                        <Trash2 size={14} aria-hidden="true" />
                      )}
                      حذف
                    </button>
                  ) : null}
                  {cycle.error_message ? (
                    <span className="cycle-error">
                      <AlertTriangle size={13} aria-hidden="true" /> {cycle.error_message}
                    </span>
                  ) : null}
                </div>
              </Card>
            );
          })}
        </div>
      ) : null}
    </>
  );
}

function CycleStat({
  icon: Icon,
  label,
  value,
  hint,
}: {
  icon: typeof Layers;
  label: string;
  value: number;
  hint: string;
}) {
  return (
    <div className="cycle-stat">
      <span className="cycle-stat-icon" aria-hidden="true">
        <Icon size={15} />
      </span>
      <span>
        <small>{label}</small>
        <strong>{faNumber(value)}</strong>
        <em>{hint}</em>
      </span>
    </div>
  );
}
