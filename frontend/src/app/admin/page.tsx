"use client";

import Link from "next/link";
import { useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { AutomationPolicyPanel } from "@/components/automation-policy-panel";
import { ImageProvidersPanel } from "@/components/image-providers-panel";
import { useToast } from "@/components/toast";
import { ToolExecutionsPanel, ToolRegistryPanel } from "@/components/tool-registry-panel";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
  LoadingBlock,
  PageHeader,
  SectionCard,
  StatCard,
} from "@/components/ui";
import { apiDelete, apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import { roleLabel } from "@/lib/auth";
import { faDate, faNumber } from "@/lib/format";
import type {
  AdminOverview,
  AuditPage,
  Category,
  CountBucket,
  LLMUsagePage,
  UserAccount,
} from "@/lib/types";
import { useResource } from "@/lib/use-api";

const PAGE_SIZE = 20;

const TABS = [
  { key: "overview", label: "نمای کلی" },
  { key: "automation", label: "خودکارسازی" },
  { key: "images", label: "تصاویر" },
  { key: "audit", label: "رویدادهای حسابرسی" },
  { key: "llm", label: "مصرف مدل‌ها" },
  { key: "tools", label: "ابزارها" },
  { key: "users", label: "کاربران" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

export default function AdminPage() {
  const { user, authEnabled, loading } = useAuth();

  if (loading) return <LoadingBlock label="در حال بررسی دسترسی…" />;

  if (authEnabled && !user?.is_admin) {
    return (
      <>
        <PageHeader title="داشبورد مدیر ارشد" subtitle="این بخش فقط برای نقش مدیر ارشد در دسترس است." />
        <InlineAlert tone="error" title="دسترسی غیرمجاز">
          حساب شما نقش «{roleLabel(user?.role)}» دارد. برای مشاهده این داشبورد با مدیر ارشد تماس بگیرید.
        </InlineAlert>
      </>
    );
  }

  return <AdminWorkspace />;
}

function AdminWorkspace() {
  const [tab, setTab] = useState<TabKey>("overview");

  return (
    <>
      <PageHeader
        eyebrow="مدیریت سیستم"
        title="داشبورد مدیر ارشد"
        subtitle="نمای یکپارچه از وضعیت سیستم، حسابرسی، مصرف مدل‌ها و مدیریت کاربران — همه از داده واقعی."
        actions={
          <div className="button-row">
            <Link className="button button-ghost" href="/admin/errors">
              مرکز خطاها
            </Link>
            <Link className="button button-ghost" href="/manage">
              میزکار دسته‌ها
            </Link>
          </div>
        }
      />

      <div className="cycle-tabs" role="tablist" aria-label="بخش‌های داشبورد مدیر">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={tab === item.key}
            className={tab === item.key ? "cycle-tab is-active" : "cycle-tab"}
            onClick={() => setTab(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "overview" ? <OverviewTab /> : null}
      {tab === "automation" ? <AutomationTab /> : null}
      {tab === "images" ? <ImagesTab /> : null}
      {tab === "audit" ? <AuditTab /> : null}
      {tab === "llm" ? <LLMTab /> : null}
      {tab === "tools" ? <ToolsTab /> : null}
      {tab === "users" ? <UsersTab /> : null}
    </>
  );
}

function AutomationTab() {
  return <AutomationPolicyPanel />;
}

function ImagesTab() {
  return <ImageProvidersPanel />;
}

function ToolsTab() {
  return (
    <>
      <ToolRegistryPanel />
      <ToolExecutionsPanel />
    </>
  );
}

function OverviewTab() {
  const overview = useResource<AdminOverview>("admin:overview", () => apiGet<AdminOverview>("/admin/overview"));

  if (overview.loading) return <LoadingBlock label="در حال جمع‌آوری آمار سیستم…" />;
  if (overview.error) return <ErrorState message={overview.error} retry={overview.reload} />;
  if (!overview.data) return <EmptyState title="آماری برای نمایش نیست." />;

  const data = overview.data;
  const users = sum(data.users);
  const cycles = sum(data.cycles);
  const topics = sum(data.topics);
  const items = sum(data.content_items);
  const published = data.publications.find((bucket) => bucket.key === "published")?.count ?? 0;

  return (
    <>
      <div className="stat-grid stat-grid-4">
        <StatCard label="کاربران" value={users} tone="violet" hint={`${faNumber(data.users.length)} نقش فعال`} />
        <StatCard label="چرخه‌های تولید" value={cycles} tone="sky" hint={`${faNumber(data.workflows.length)} وضعیت گردش‌کار`} />
        <StatCard label="موضوعات کشف‌شده" value={topics} tone="green" hint={`${faNumber(data.research_briefs)} بریف پژوهشی`} />
        <StatCard label="آیتم‌های محتوا" value={items} tone="amber" hint={`${faNumber(published)} منتشرشده`} />
      </div>

      <div className="stat-grid stat-grid-4">
        <StatCard
          label="درخواست‌های مدل"
          value={data.llm_usage.requests}
          tone="sky"
          hint={`${faNumber(data.llm_usage.input_tokens)} توکن ورودی`}
        />
        <StatCard
          label="توکن خروجی"
          value={data.llm_usage.output_tokens}
          tone="violet"
          hint={`${faNumber(data.llm_usage.duration_ms_total)} میلی‌ثانیه پردازش`}
        />
        <StatCard
          label="هزینه تخمینی"
          value={`${data.llm_usage.estimated_cost_usd.toFixed(4)} $`}
          tone="amber"
          hint="بر پایه نرخ ثبت‌شده در جدول مصرف"
        />
        <StatCard
          label="در صف اجرا"
          value={data.llm_usage.queue_pending}
          tone={data.llm_usage.queue_pending > 0 ? "red" : "green"}
          hint="گردش‌کارهای در انتظار"
        />
      </div>

      <div className="grid-two">
        <BucketCard title="کاربران بر اساس نقش" buckets={data.users} labels={roleLabel} />
        <BucketCard title="وضعیت چرخه‌ها" buckets={data.cycles} />
        <BucketCard title="وضعیت موضوعات" buckets={data.topics} />
        <BucketCard title="وضعیت محتوا" buckets={data.content_items} />
        <BucketCard title="تصمیم‌های تأیید" buckets={data.approvals} />
        <BucketCard title="انتخاب‌ها" buckets={data.selections} />
        <BucketCard title="اجرای پژوهش" buckets={data.research_runs} />
        <BucketCard title="وضعیت انتشار" buckets={data.publications} />
      </div>

      <Card>
        <div className="inline-between">
          <div>
            <h3>آرشیو محتوای منتشرشده</h3>
            <p className="muted small">نمایه‌های امبدینگ ساخته‌شده برای محتوای منتشرشده</p>
          </div>
          <strong className="big-number">{faNumber(data.published_archive)}</strong>
        </div>
      </Card>
    </>
  );
}

function BucketCard({
  title,
  buckets,
  labels,
}: {
  title: string;
  buckets: CountBucket[];
  labels?: (value: string) => string;
}) {
  const total = sum(buckets);
  return (
    <SectionCard title={title} description={`${faNumber(total)} رکورد`}>
      {buckets.length === 0 ? (
        <p className="muted small">داده‌ای ثبت نشده است.</p>
      ) : (
        <div className="bucket-list">
          {buckets.map((bucket) => (
            <div className="bucket-row" key={bucket.key}>
              <span>{labels ? labels(bucket.key) : bucket.key}</span>
              <div className="bucket-bar" aria-hidden="true">
                <span style={{ width: `${total > 0 ? Math.round((bucket.count / total) * 100) : 0}%` }} />
              </div>
              <strong>{faNumber(bucket.count)}</strong>
            </div>
          ))}
        </div>
      )}
    </SectionCard>
  );
}

function AuditTab() {
  const [eventType, setEventType] = useState("");
  const [entityType, setEntityType] = useState("");
  const [applied, setApplied] = useState({ event: "", entity: "" });
  const [offset, setOffset] = useState(0);

  const audit = useResource<AuditPage>(`admin:audit:${applied.event}:${applied.entity}:${offset}`, () =>
    apiGet<AuditPage>("/admin/audit-events", {
      event_type: applied.event || undefined,
      entity_type: applied.entity || undefined,
      limit: PAGE_SIZE,
      offset,
    }),
  );

  return (
    <SectionCard
      title="رویدادهای حسابرسی"
      description="تغییرات حساس سیستم همراه با کنشگر و زمان — قابل فیلتر"
      action={
        <div className="button-row">
          <input
            value={eventType}
            onChange={(event) => setEventType(event.target.value)}
            placeholder="نوع رویداد"
            aria-label="نوع رویداد"
            dir="ltr"
          />
          <input
            value={entityType}
            onChange={(event) => setEntityType(event.target.value)}
            placeholder="نوع موجودیت"
            aria-label="نوع موجودیت"
            dir="ltr"
          />
          <button
            type="button"
            className="button button-small"
            onClick={() => {
              setOffset(0);
              setApplied({ event: eventType.trim(), entity: entityType.trim() });
            }}
          >
            اعمال فیلتر
          </button>
        </div>
      }
    >
      {audit.loading ? <LoadingBlock /> : null}
      {audit.error ? <ErrorState message={audit.error} retry={audit.reload} /> : null}
      {audit.data ? (
        audit.data.items.length === 0 ? (
          <EmptyState title="رویدادی یافت نشد." description="با تغییر فیلترها دوباره تلاش کنید." />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>رویداد</th>
                    <th>موجودیت</th>
                    <th>کنشگر</th>
                    <th>جزئیات</th>
                    <th>زمان</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.data.items.map((event) => (
                    <tr key={event.id}>
                      <td>
                        <strong>{event.event_type}</strong>
                      </td>
                      <td>
                        <span className="mono">{event.entity_type}</span>
                        {event.entity_id ? (
                          <p className="muted tiny mono">{event.entity_id.slice(0, 8)}</p>
                        ) : null}
                      </td>
                      <td>{event.actor}</td>
                      <td>
                        <code className="tiny">{JSON.stringify(event.details)}</code>
                      </td>
                      <td className="tiny">{faDate(event.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager total={audit.data.total} offset={offset} onOffsetChange={setOffset} />
          </>
        )
      ) : null}
    </SectionCard>
  );
}

function LLMTab() {
  const [offset, setOffset] = useState(0);
  const usage = useResource<LLMUsagePage>(`admin:llm:${offset}`, () =>
    apiGet<LLMUsagePage>("/admin/llm-usage", { limit: PAGE_SIZE, offset }),
  );

  return (
    <>
      <div className="stat-grid stat-grid-3">
        <StatCard label="توکن ورودی" value={usage.data?.totals.input_tokens ?? 0} tone="sky" />
        <StatCard label="توکن خروجی" value={usage.data?.totals.output_tokens ?? 0} tone="violet" />
        <StatCard
          label="هزینه تخمینی"
          value={`${(usage.data?.totals.estimated_cost_usd ?? 0).toFixed(4)} $`}
          tone="amber"
        />
      </div>

      <SectionCard title="آخرین درخواست‌های مدل" description="هر ردیف یک فراخوانی واقعی مدل با مصرف توکن است">
        {usage.loading ? <LoadingBlock /> : null}
        {usage.error ? <ErrorState message={usage.error} retry={usage.reload} /> : null}
        {usage.data ? (
          usage.data.items.length === 0 ? (
            <EmptyState title="هنوز درخواستی ثبت نشده است." />
          ) : (
            <>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>ارائه‌دهنده / مدل</th>
                      <th>پرامپت</th>
                      <th>ورودی</th>
                      <th>خروجی</th>
                      <th>مدت</th>
                      <th>هزینه</th>
                      <th>زمان</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usage.data.items.map((row) => (
                      <tr key={row.id}>
                        <td>
                          <strong dir="ltr">{row.model}</strong>
                          <p className="muted tiny" dir="ltr">{row.provider}</p>
                        </td>
                        <td>
                          {row.prompt_name ?? "—"}
                          {row.prompt_version ? <span className="muted tiny"> v{row.prompt_version}</span> : null}
                        </td>
                        <td>{faNumber(row.input_tokens ?? 0)}</td>
                        <td>{faNumber(row.output_tokens ?? 0)}</td>
                        <td>{row.request_duration_ms ? `${faNumber(row.request_duration_ms)} ms` : "—"}</td>
                        <td>{row.estimated_cost_usd ? `$${row.estimated_cost_usd.toFixed(5)}` : "—"}</td>
                        <td className="tiny">{faDate(row.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager total={usage.data.total} offset={offset} onOffsetChange={setOffset} />
            </>
          )
        ) : null}
      </SectionCard>
    </>
  );
}

function UsersTab() {
  const users = useResource<UserAccount[]>("admin:users", () => apiGet<UserAccount[]>("/auth/users"));
  const categories = useResource<Category[]>("admin:users:categories", () => apiGet<Category[]>("/categories"));
  const [selected, setSelected] = useState<UserAccount | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const { user } = useAuth();
  const { push } = useToast();

  // Guarded server-side too; hidden here so the signed-in admin cannot delete
  // their own account by accident.
  const currentUserId = user?.user_id ?? null;

  const categoryName = new Map((categories.data ?? []).map((category) => [category.id, category.name]));

  async function deleteUser(account: UserAccount) {
    setDeletingId(account.id);
    setError(null);
    try {
      await apiDelete(`/auth/users/${account.id}`);
      setConfirmDeleteId(null);
      if (selected?.id === account.id) setSelected(null);
      push({ title: "کاربر حذف شد", description: `حساب «${account.username}» حذف شد.`, tone: "success" });
      users.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <>
      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}

      <SectionCard
        title="کاربران سیستم"
        description="ساخت حساب، تغییر نقش، محدوده دسته‌ها، فعال/غیرفعال‌سازی و بازنشانی رمز"
      >
        {users.loading ? <LoadingBlock /> : null}
        {users.error ? <ErrorState message={users.error} retry={users.reload} /> : null}
        {users.data ? (
          users.data.length === 0 ? (
            <EmptyState title="کاربری وجود ندارد." description="اولین حساب را از فرم پایین بسازید." />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>کاربر</th>
                    <th>نقش</th>
                    <th>محدوده دسته‌ها</th>
                    <th>وضعیت</th>
                    <th>آخرین ورود</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {users.data.map((account) => (
                    <tr key={account.id}>
                      <td>
                        <strong>{account.full_name || account.username}</strong>
                        <p className="muted tiny" dir="ltr">@{account.username}</p>
                        {account.email ? (
                          <p className="muted tiny" dir="ltr">{account.email}</p>
                        ) : null}
                      </td>
                      <td>
                        <Badge tone={account.role === "admin" ? "violet" : account.role === "editor" ? "sky" : "neutral"}>
                          {roleLabel(account.role)}
                        </Badge>
                      </td>
                      <td className="small">
                        {account.role === "admin"
                          ? "همه دسته‌ها"
                          : account.category_ids.length > 0
                            ? account.category_ids
                                .map((id) => categoryName.get(id) ?? id.slice(0, 8))
                                .join("، ")
                            : "بدون دسته"}
                      </td>
                      <td>
                        <Badge tone={account.is_active ? "green" : "red"}>
                          {account.is_active ? "فعال" : "غیرفعال"}
                        </Badge>
                      </td>
                      <td className="tiny">{faDate(account.last_login_at)}</td>
                      <td>
                        <div className="button-row">
                          <button
                            type="button"
                            className="button button-ghost button-small"
                            onClick={() => {
                              setSelected(account);
                              setError(null);
                            }}
                          >
                            ویرایش
                          </button>
                          {confirmDeleteId === account.id ? (
                            <>
                              <button
                                type="button"
                                className="button button-small button-danger"
                                onClick={() => deleteUser(account)}
                                disabled={deletingId === account.id}
                              >
                                {deletingId === account.id ? "در حال حذف…" : "تأیید حذف"}
                              </button>
                              <button
                                type="button"
                                className="button button-ghost button-small"
                                onClick={() => setConfirmDeleteId(null)}
                                disabled={deletingId === account.id}
                              >
                                انصراف
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="button button-ghost button-small"
                              onClick={() => {
                                setConfirmDeleteId(account.id);
                                setError(null);
                              }}
                              disabled={deletingId === account.id || account.id === currentUserId}
                              title={
                                account.id === currentUserId
                                  ? "حسابِ واردشده قابل حذف نیست"
                                  : "حذف دائمی این حساب"
                              }
                            >
                              حذف
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : null}
      </SectionCard>

      <div className="grid-two">
        <CreateUserForm
          categories={categories.data ?? []}
          onCreated={(message) => {
            push({ title: "کاربر ساخته شد", description: message, tone: "success" });
            setError(null);
            users.reload();
          }}
          onError={(message) => {
            setError(message);
          }}
        />
        {selected ? (
          <EditUserForm
            key={selected.id}
            account={selected}
            categories={categories.data ?? []}
            onClose={() => setSelected(null)}
            onSaved={(message) => {
              push({ title: "حساب به‌روزرسانی شد", description: message, tone: "success" });
              setError(null);
              setSelected(null);
              users.reload();
            }}
            onError={(message) => {
              setError(message);
            }}
          />
        ) : (
          <Card>
            <EmptyState
              title="ویرایش کاربر"
              description="برای تغییر نقش، محدوده یا رمز، از ستون «ویرایش» یک کاربر را انتخاب کنید."
            />
          </Card>
        )}
      </div>
    </>
  );
}

function CreateUserForm({
  categories,
  onCreated,
  onError,
}: {
  categories: Category[];
  onCreated: (message: string) => void;
  onError: (message: string) => void;
}) {
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  // ``null`` = untouched; the default is the first active category so a fresh
  // list from the database fills the select without extra clicks.
  const [roleSelection, setRoleSelection] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const activeCategories = categories.filter((category) => category.is_active);
  const effectiveSelection = roleSelection ?? (activeCategories[0] ? `category:${activeCategories[0].id}` : "admin");
  const selectedCategory =
    effectiveSelection.startsWith("category:")
      ? activeCategories.find((category) => `category:${category.id}` === effectiveSelection) ?? null
      : null;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await apiPost<UserAccount>("/auth/users", {
        username: username.trim().toLowerCase(),
        email: email.trim() || null,
        password,
        role: selectedCategory ? "editor" : "admin",
        full_name: fullName.trim() || null,
        category_ids: selectedCategory ? [selectedCategory.id] : [],
      });
      onCreated(`کاربر «${username.trim().toLowerCase()}» ساخته شد.`);
      setUsername("");
      setEmail("");
      setFullName("");
      setPassword("");
      setRoleSelection(null);
    } catch (caught) {
      onError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard
      title="ساخت کاربر تازه"
      description="نام کاربری و رمز عبور فقط توسط مدیر ارشد تعیین می‌شود"
    >
      <form className="stack" onSubmit={submit}>
        <Field label="نام کاربری" hint="۳ تا ۱۵۰ نویسه؛ حروف کوچک انگلیسی، رقم، نقطه، خط تیره">
          <input
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            required
            minLength={3}
            maxLength={150}
            pattern="[a-z0-9][a-z0-9._\-]{2,149}"
            placeholder="content.manager"
            dir="ltr"
          />
        </Field>
        <Field label="ایمیل (اختیاری)" hint="فقط برای تماس؛ ورود با نام کاربری است">
          <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} dir="ltr" />
        </Field>
        <Field label="نام و نام خانوادگی">
          <input value={fullName} onChange={(event) => setFullName(event.target.value)} />
        </Field>
        <Field label="رمز عبور" hint="حداقل ۱۰ کاراکتر؛ بعداً از همین صفحه قابل بازنشانی است">
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            minLength={10}
            dir="ltr"
          />
        </Field>
        <Field
          label="نقش"
          hint="فهرست نقش‌ها از دسته‌بندی‌های سیستم خوانده می‌شود؛ با افزودن دستهٔ تازه، مسؤول آن هم قابل ساخت است"
        >
          <select
            value={effectiveSelection}
            onChange={(event) => setRoleSelection(event.target.value)}
          >
            <option value="admin">مدیر ارشد</option>
            {activeCategories.map((category) => (
              <option key={category.id} value={`category:${category.id}`}>
                مسؤول {category.name}
              </option>
            ))}
          </select>
        </Field>
        {activeCategories.length === 0 ? (
          <p className="muted small">دسته‌بندی فعالی وجود ندارد؛ فعلاً فقط مدیر ارشد قابل ساخت است.</p>
        ) : selectedCategory ? (
          <p className="muted small">
            مسؤول فقط دستهٔ «{selectedCategory.name}» را مدیریت می‌کند.
          </p>
        ) : (
          <p className="muted small">مدیر ارشد به همه دسته‌ها دسترسی دارد.</p>
        )}
        <button type="submit" className="button" disabled={busy}>
          {busy ? "در حال ساخت…" : "ساخت کاربر"}
        </button>
      </form>
    </SectionCard>
  );
}

function EditUserForm({
  account,
  categories,
  onClose,
  onSaved,
  onError,
}: {
  account: UserAccount;
  categories: Category[];
  onClose: () => void;
  onSaved: (message: string) => void;
  onError: (message: string) => void;
}) {
  const [username, setUsername] = useState(account.username);
  const [isActive, setIsActive] = useState(account.is_active);
  const [fullName, setFullName] = useState(account.full_name ?? "");
  const [categoryIds, setCategoryIds] = useState<string[]>(account.category_ids);
  const [newPassword, setNewPassword] = useState("");
  const [busy, setBusy] = useState(false);

  const activeCategories = categories.filter((category) => category.is_active);

  // The current account state is only expressible as one select option when it
  // is admin or an editor scoped to exactly one active category; anything else
  // (legacy reviewer/viewer, multi- or un-scoped editors) keeps a fallback
  // option so the select never misrepresents what the account actually has.
  function initialSelection(): string {
    if (account.role === "admin") return "admin";
    if (
      account.role === "editor" &&
      account.category_ids.length === 1 &&
      activeCategories.some((category) => category.id === account.category_ids[0])
    ) {
      return `category:${account.category_ids[0]}`;
    }
    return "legacy";
  }

  const [roleSelection, setRoleSelection] = useState(initialSelection);
  const needsLegacyOption = initialSelection() === "legacy";
  const legacyLabel =
    account.role === "editor"
      ? "مدیر محتوا (تنظیم دستی دسته‌ها)"
      : `${roleLabel(account.role)} (نقش فعلی)`;
  const selectedCategory =
    roleSelection.startsWith("category:")
      ? activeCategories.find((category) => `category:${category.id}` === roleSelection) ?? null
      : null;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const rolePayload =
        roleSelection === "admin"
          ? { role: "admin", category_ids: [] as string[] }
          : roleSelection.startsWith("category:")
            ? { role: "editor", category_ids: [roleSelection.slice("category:".length)] }
            : { role: account.role, category_ids: categoryIds };
      await apiPatch<UserAccount>(`/auth/users/${account.id}`, {
        username: username.trim().toLowerCase(),
        ...rolePayload,
        is_active: isActive,
        full_name: fullName.trim() || null,
        new_password: newPassword.trim() || undefined,
      });
      onSaved(`حساب «${username.trim().toLowerCase()}» به‌روزرسانی شد.`);
    } catch (caught) {
      onError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard
      title="ویرایش کاربر"
      description={`@${account.username}`}
      action={
        <button type="button" className="button button-ghost button-small" onClick={onClose}>
          بستن
        </button>
      }
    >
      <form className="stack" onSubmit={submit}>
        <Field label="نام کاربری">
          <input
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            required
            minLength={3}
            maxLength={150}
            pattern="[a-z0-9][a-z0-9._\-]{2,149}"
            dir="ltr"
          />
        </Field>
        <Field label="نام و نام خانوادگی">
          <input value={fullName} onChange={(event) => setFullName(event.target.value)} />
        </Field>
        <Field
          label="نقش"
          hint="فهرست نقش‌ها از دسته‌بندی‌های سیستم خوانده می‌شود"
        >
          <select
            value={roleSelection}
            onChange={(event) => setRoleSelection(event.target.value)}
          >
            <option value="admin">مدیر ارشد</option>
            {activeCategories.map((category) => (
              <option key={category.id} value={`category:${category.id}`}>
                مسؤول {category.name}
              </option>
            ))}
            {needsLegacyOption ? <option value="legacy">{legacyLabel}</option> : null}
          </select>
        </Field>
        <label className="check-row">
          <input type="checkbox" checked={isActive} onChange={(event) => setIsActive(event.target.checked)} />
          حساب فعال باشد
        </label>
        {roleSelection === "admin" ? (
          <p className="muted small">مدیر ارشد به همه دسته‌ها دسترسی دارد.</p>
        ) : selectedCategory ? (
          <p className="muted small">
            مسؤول فقط دستهٔ «{selectedCategory.name}» را مدیریت می‌کند.
          </p>
        ) : account.role === "editor" ? (
          <CategoryChecks categories={categories} selected={categoryIds} onChange={setCategoryIds} />
        ) : (
          <p className="muted small">نقش فعلی این حساب بدون تغییر حفظ می‌شود.</p>
        )}
        <Field label="رمز جدید (اختیاری)" hint="در صورت خالی‌بودن، رمز فعلی حفظ می‌شود">
          <input
            type="password"
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
            minLength={10}
            dir="ltr"
          />
        </Field>
        <button type="submit" className="button" disabled={busy}>
          {busy ? "در حال ذخیره…" : "ذخیره تغییرات"}
        </button>
      </form>
    </SectionCard>
  );
}

function CategoryChecks({
  categories,
  selected,
  onChange,
}: {
  categories: Category[];
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  return (
    <fieldset className="source-set">
      <legend>دسته‌های تحت مدیریت</legend>
      {categories.length === 0 ? (
        <p className="muted small">دسته‌بندی فعالی وجود ندارد.</p>
      ) : (
        <div className="check-grid">
          {categories.map((category) => {
            const checked = selected.includes(category.id);
            return (
              <label className="check-row" key={category.id}>
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() =>
                    onChange(
                      checked
                        ? selected.filter((id) => id !== category.id)
                        : [...selected, category.id],
                    )
                  }
                />
                {category.name}
              </label>
            );
          })}
        </div>
      )}
    </fieldset>
  );
}

function Pager({
  total,
  offset,
  onOffsetChange,
}: {
  total: number;
  offset: number;
  onOffsetChange: (offset: number) => void;
}) {
  if (total <= PAGE_SIZE) {
    return <p className="muted small">{faNumber(total)} رکورد</p>;
  }
  return (
    <div className="pager">
      <span className="muted small">
        {faNumber(offset + 1)}–{faNumber(Math.min(offset + PAGE_SIZE, total))} از {faNumber(total)}
      </span>
      <div className="button-row">
        <button
          type="button"
          className="button button-ghost button-small"
          disabled={offset === 0}
          onClick={() => onOffsetChange(Math.max(0, offset - PAGE_SIZE))}
        >
          قبلی
        </button>
        <button
          type="button"
          className="button button-ghost button-small"
          disabled={offset + PAGE_SIZE >= total}
          onClick={() => onOffsetChange(offset + PAGE_SIZE)}
        >
          بعدی
        </button>
      </div>
    </div>
  );
}

function sum(buckets: CountBucket[]): number {
  return buckets.reduce((total, bucket) => total + bucket.count, 0);
}
