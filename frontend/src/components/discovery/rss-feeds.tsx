"use client";

import { Fragment, useState } from "react";

import {
  Badge,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
  LoadingBlock,
  SectionCard,
} from "@/components/ui";
import { ApiError, apiDelete, apiPatch, apiPost, errorMessage } from "@/lib/api";
import {
  faDate,
  faNumber,
  labelOf,
  RSS_STATUS_LABELS,
  rssStatusTone,
  truncate,
} from "@/lib/format";
import type {
  DiscoverySettings,
  Page,
  RssFeed,
  RssFeedCreate,
  RssFeedUpdate,
} from "@/lib/types";

const PAGE_SIZE = 20;

interface EditDraft {
  sourceName: string;
  intervalMinutes: string;
  maxItems: string;
  enabled: boolean;
}

function toInt(value: string, fallback: number): number {
  const parsed = Number.parseInt(value, 10);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function RssFeeds({
  feeds,
  loading,
  error,
  reload,
  categories,
  categoryId,
  onCategoryChange,
  offset,
  onOffsetChange,
}: {
  feeds: Page<RssFeed> | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
  categories: DiscoverySettings[];
  categoryId: string;
  onCategoryChange: (categoryId: string) => void;
  offset: number;
  onOffsetChange: (offset: number) => void;
}) {
  const [formCategoryId, setFormCategoryId] = useState("");
  const [feedUrl, setFeedUrl] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [intervalMinutes, setIntervalMinutes] = useState("1440");
  const [maxItems, setMaxItems] = useState("20");
  const [enabled, setEnabled] = useState(true);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [busyId, setBusyId] = useState<string | null>(null);
  const [rowError, setRowError] = useState<{ id: string; message: string } | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<EditDraft | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const effectiveFormCategory = formCategoryId || categories[0]?.category_id || "";
  const total = feeds?.total ?? 0;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);

  function categoryName(id: string): string {
    return categories.find((category) => category.category_id === id)?.category_name ?? "—";
  }

  async function createFeed() {
    if (!effectiveFormCategory || !feedUrl.trim() || !sourceName.trim() || creating) return;
    setCreating(true);
    setCreateError(null);
    setNotice(null);

    const payload: RssFeedCreate = {
      category_id: effectiveFormCategory,
      feed_url: feedUrl.trim(),
      source_name: sourceName.trim(),
      enabled,
      check_interval_minutes: toInt(intervalMinutes, 1440),
      max_items: toInt(maxItems, 20),
    };

    try {
      await apiPost<RssFeed>("/discovery/rss-feeds", payload);
      setFormCategoryId("");
      setFeedUrl("");
      setSourceName("");
      setIntervalMinutes("1440");
      setMaxItems("20");
      setEnabled(true);
      setNotice("فید جدید ثبت شد.");
      reload();
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) {
        setCreateError("این فید برای این دسته قبلاً ثبت شده است.");
      } else {
        setCreateError(errorMessage(caught));
      }
    } finally {
      setCreating(false);
    }
  }

  async function toggleFeed(feed: RssFeed) {
    setBusyId(feed.id);
    setRowError(null);
    try {
      await apiPatch<RssFeed>(`/discovery/rss-feeds/${feed.id}`, { enabled: !feed.enabled });
      reload();
    } catch (caught) {
      setRowError({ id: feed.id, message: errorMessage(caught) });
    } finally {
      setBusyId(null);
    }
  }

  function startEdit(feed: RssFeed) {
    setEditingId(feed.id);
    setEditDraft({
      sourceName: feed.source_name,
      intervalMinutes: String(feed.check_interval_minutes),
      maxItems: String(feed.max_items),
      enabled: feed.enabled,
    });
    setConfirmDeleteId(null);
    setRowError(null);
  }

  function cancelEdit() {
    setEditingId(null);
    setEditDraft(null);
  }

  async function saveEdit(feed: RssFeed) {
    if (!editDraft || !editDraft.sourceName.trim() || busyId !== null) return;
    setBusyId(feed.id);
    setRowError(null);
    const payload: RssFeedUpdate = {
      source_name: editDraft.sourceName.trim(),
      check_interval_minutes: toInt(editDraft.intervalMinutes, feed.check_interval_minutes),
      max_items: toInt(editDraft.maxItems, feed.max_items),
      enabled: editDraft.enabled,
    };
    try {
      await apiPatch<RssFeed>(`/discovery/rss-feeds/${feed.id}`, payload);
      cancelEdit();
      reload();
    } catch (caught) {
      setRowError({ id: feed.id, message: errorMessage(caught) });
    } finally {
      setBusyId(null);
    }
  }

  async function deleteFeed(feed: RssFeed) {
    setBusyId(feed.id);
    setRowError(null);
    try {
      await apiDelete(`/discovery/rss-feeds/${feed.id}`);
      setConfirmDeleteId(null);
      if (editingId === feed.id) cancelEdit();
      reload();
    } catch (caught) {
      setRowError({ id: feed.id, message: errorMessage(caught) });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <>
      <SectionCard title="افزودن فید" description="فید RSS/Atom برای دسته‌های فعال کشف خودکار">
        <div className="filters">
          <Field label="دسته">
            <select
              value={effectiveFormCategory}
              onChange={(event) => setFormCategoryId(event.target.value)}
            >
              <option value="">انتخاب دسته…</option>
              {categories.map((category) => (
                <option key={category.category_id} value={category.category_id}>
                  {category.category_name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="نشانی فید" hint="نشانی کامل RSS/Atom با http یا https">
            <input
              value={feedUrl}
              onChange={(event) => setFeedUrl(event.target.value)}
              placeholder="https://example.com/feed.xml"
              dir="ltr"
              maxLength={2048}
            />
          </Field>
          <Field label="نام منبع">
            <input
              value={sourceName}
              onChange={(event) => setSourceName(event.target.value)}
              placeholder="مثلاً وبلاگ کافه‌تدریس"
              maxLength={255}
            />
          </Field>
          <Field label="بازه بررسی (دقیقه)" hint="۵ تا ۱۰۰۸۰">
            <input
              type="number"
              min={5}
              max={10080}
              value={intervalMinutes}
              onChange={(event) => setIntervalMinutes(event.target.value)}
              dir="ltr"
            />
          </Field>
          <Field label="حداکثر آیتم" hint="۱ تا ۱۰۰">
            <input
              type="number"
              min={1}
              max={100}
              value={maxItems}
              onChange={(event) => setMaxItems(event.target.value)}
              dir="ltr"
            />
          </Field>
          <label className="check-row">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(event) => setEnabled(event.target.checked)}
            />
            <span>فعال</span>
          </label>
        </div>

        <div className="button-row">
          <button
            type="button"
            className="button"
            onClick={createFeed}
            disabled={creating || !effectiveFormCategory || !feedUrl.trim() || !sourceName.trim()}
          >
            {creating ? "در حال ثبت…" : "افزودن فید"}
          </button>
        </div>

        <div aria-live="polite">
          {notice ? <InlineAlert tone="success">{notice}</InlineAlert> : null}
          {createError ? (
            <InlineAlert tone="error" title="ثبت فید انجام نشد">
              {createError}
            </InlineAlert>
          ) : null}
        </div>
      </SectionCard>

      <SectionCard title="فیدهای RSS" description="منابع فید ثبت‌شده و وضعیت آخرین بررسی هر کدام">
        <div className="filters">
          <Field label="فیلتر دسته">
            <select
              value={categoryId}
              onChange={(event) => onCategoryChange(event.target.value)}
            >
              <option value="">همه دسته‌ها</option>
              {categories.map((category) => (
                <option key={category.category_id} value={category.category_id}>
                  {category.category_name}
                </option>
              ))}
            </select>
          </Field>
        </div>

        {loading ? <LoadingBlock label="در حال خواندن فیدها…" /> : null}
        {error ? <ErrorState message={error} retry={reload} /> : null}

        {!loading && !error && feeds && feeds.items.length === 0 ? (
          <EmptyState
            title="فیدی ثبت نشده است"
            description="از فرم بالا اولین فید RSS/Atom را برای دسته موردنظر اضافه کنید."
          />
        ) : null}

        {feeds && feeds.items.length > 0 ? (
          <>
            <div className="table-wrap">
              <table className="data-table" aria-label="فیدهای RSS کشف خودکار">
                <thead>
                  <tr>
                    <th>نام منبع</th>
                    <th>نشانی</th>
                    <th>دسته</th>
                    <th>فعال</th>
                    <th>بازه</th>
                    <th>آخرین بررسی</th>
                    <th>وضعیت</th>
                    <th>خطاهای پیاپی</th>
                    <th>اقدام‌ها</th>
                  </tr>
                </thead>
                <tbody>
                  {feeds.items.map((feed) => {
                    const rowBusy = busyId === feed.id;
                    return (
                      <Fragment key={feed.id}>
                        <tr>
                          <td>
                            <strong>{feed.source_name}</strong>
                          </td>
                          <td>
                            <span className="mono small" dir="ltr" title={feed.feed_url}>
                              {truncate(feed.feed_url, 48)}
                            </span>
                          </td>
                          <td className="small">{categoryName(feed.category_id)}</td>
                          <td>
                            <Badge tone={feed.enabled ? "green" : "neutral"}>
                              {feed.enabled ? "فعال" : "غیرفعال"}
                            </Badge>
                          </td>
                          <td className="small">{faNumber(feed.check_interval_minutes)} دقیقه</td>
                          <td className="small">{faDate(feed.last_checked_at)}</td>
                          <td>
                            {feed.last_status ? (
                              <Badge tone={rssStatusTone(feed.last_status)}>
                                {labelOf(RSS_STATUS_LABELS, feed.last_status)}
                              </Badge>
                            ) : (
                              <span className="muted small">—</span>
                            )}
                            {feed.last_error ? (
                              <p className="muted small" title={feed.last_error}>
                                {truncate(feed.last_error, 120)}
                              </p>
                            ) : null}
                          </td>
                          <td>
                            <Badge tone={feed.consecutive_failures > 0 ? "red" : "neutral"}>
                              {faNumber(feed.consecutive_failures)}
                            </Badge>
                          </td>
                          <td>
                            <div className="button-row">
                              <button
                                type="button"
                                className="button button-small button-ghost"
                                onClick={() => toggleFeed(feed)}
                                disabled={rowBusy}
                              >
                                {feed.enabled ? "غیرفعال" : "فعال"}
                              </button>
                              <button
                                type="button"
                                className="button button-small button-ghost"
                                onClick={() => startEdit(feed)}
                                disabled={rowBusy || editingId === feed.id}
                              >
                                ویرایش
                              </button>
                              {confirmDeleteId === feed.id ? (
                                <>
                                  <button
                                    type="button"
                                    className="button button-small button-danger"
                                    onClick={() => deleteFeed(feed)}
                                    disabled={rowBusy}
                                  >
                                    تأیید حذف
                                  </button>
                                  <button
                                    type="button"
                                    className="button button-small button-ghost"
                                    onClick={() => setConfirmDeleteId(null)}
                                    disabled={rowBusy}
                                  >
                                    انصراف
                                  </button>
                                </>
                              ) : (
                                <button
                                  type="button"
                                  className="button button-small button-ghost"
                                  onClick={() => {
                                    setConfirmDeleteId(feed.id);
                                    setRowError(null);
                                  }}
                                  disabled={rowBusy}
                                >
                                  حذف
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>

                        {editingId === feed.id && editDraft ? (
                          <tr>
                            <td colSpan={9}>
                              <div className="filters filters-tight">
                                <Field label="نام منبع">
                                  <input
                                    value={editDraft.sourceName}
                                    onChange={(event) =>
                                      setEditDraft({
                                        ...editDraft,
                                        sourceName: event.target.value,
                                      })
                                    }
                                    maxLength={255}
                                  />
                                </Field>
                                <Field label="بازه بررسی (دقیقه)">
                                  <input
                                    type="number"
                                    min={5}
                                    max={10080}
                                    value={editDraft.intervalMinutes}
                                    onChange={(event) =>
                                      setEditDraft({
                                        ...editDraft,
                                        intervalMinutes: event.target.value,
                                      })
                                    }
                                    dir="ltr"
                                  />
                                </Field>
                                <Field label="حداکثر آیتم">
                                  <input
                                    type="number"
                                    min={1}
                                    max={100}
                                    value={editDraft.maxItems}
                                    onChange={(event) =>
                                      setEditDraft({ ...editDraft, maxItems: event.target.value })
                                    }
                                    dir="ltr"
                                  />
                                </Field>
                                <label className="check-row">
                                  <input
                                    type="checkbox"
                                    checked={editDraft.enabled}
                                    onChange={(event) =>
                                      setEditDraft({ ...editDraft, enabled: event.target.checked })
                                    }
                                  />
                                  <span>فعال</span>
                                </label>
                              </div>
                              <div className="button-row">
                                <button
                                  type="button"
                                  className="button button-small"
                                  onClick={() => saveEdit(feed)}
                                  disabled={rowBusy || !editDraft.sourceName.trim()}
                                >
                                  {rowBusy ? "در حال ذخیره…" : "ذخیره"}
                                </button>
                                <button
                                  type="button"
                                  className="button button-small button-ghost"
                                  onClick={cancelEdit}
                                  disabled={rowBusy}
                                >
                                  انصراف
                                </button>
                              </div>
                            </td>
                          </tr>
                        ) : null}

                        {rowError?.id === feed.id ? (
                          <tr>
                            <td colSpan={9}>
                              <InlineAlert tone="error" title="عملیات انجام نشد">
                                {rowError.message}
                              </InlineAlert>
                            </td>
                          </tr>
                        ) : null}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="inline-between muted small">
              <span>
                {faNumber(offset + 1)}–{faNumber(pageEnd)} از {faNumber(total)}
              </span>
              <div className="button-row">
                <button
                  type="button"
                  className="button button-small button-ghost"
                  onClick={() => onOffsetChange(Math.max(0, offset - PAGE_SIZE))}
                  disabled={offset === 0}
                >
                  قبلی
                </button>
                <button
                  type="button"
                  className="button button-small button-ghost"
                  onClick={() => onOffsetChange(offset + PAGE_SIZE)}
                  disabled={pageEnd >= total}
                >
                  بعدی
                </button>
              </div>
            </div>
          </>
        ) : null}
      </SectionCard>
    </>
  );
}
