"use client";

import { useState } from "react";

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
  SectionCard,
} from "@/components/ui";
import { apiDelete, apiGet, apiPatch, apiPost, errorMessage } from "@/lib/api";
import { roleLabel } from "@/lib/auth";
import { faDate, faNumber } from "@/lib/format";
import type { Category, UserAccount } from "@/lib/types";
import { useResource } from "@/lib/use-api";

/**
 * Admin-only user administration: real ``/auth/users`` CRUD, role/status
 * editing and per-category scoping. Shared by the focused ``/users`` page and
 * the admin dashboard so both surfaces stay in lockstep.
 */
export function UserManagement() {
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
