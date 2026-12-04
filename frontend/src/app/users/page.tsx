"use client";

import Link from "next/link";

import { useAuth } from "@/components/auth-provider";
import { UserManagement } from "@/components/user-management";
import { InlineAlert, LoadingBlock, PageHeader } from "@/components/ui";
import { roleLabel } from "@/lib/auth";

export default function UsersPage() {
  const { user, authEnabled, loading } = useAuth();

  if (loading) return <LoadingBlock label="در حال بررسی دسترسی…" />;

  if (authEnabled && !user?.is_admin) {
    return (
      <>
        <PageHeader title="مدیریت کاربران" subtitle="این بخش فقط برای نقش مدیر ارشد در دسترس است." />
        <InlineAlert tone="error" title="دسترسی غیرمجاز">
          حساب شما نقش «{roleLabel(user?.role)}» دارد. برای مدیریت کاربران با مدیر ارشد تماس بگیرید.
        </InlineAlert>
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="مدیریت"
        title="مدیریت کاربران"
        subtitle="ساخت حساب، تغییر نقش، محدوده دسته‌ها، فعال/غیرفعال‌سازی و بازنشانی رمز — همه از API واقعی."
        actions={
          <Link className="button button-ghost" href="/admin">
            داشبورد مدیریت
          </Link>
        }
      />
      <UserManagement />
    </>
  );
}
