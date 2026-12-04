"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { ImagePlus, Search, Sparkles, Upload, Wand2 } from "lucide-react";

import { AuthenticatedImage } from "@/components/authenticated-image";
import { useAuth } from "@/components/auth-provider";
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
import { useToast } from "@/components/toast";
import { apiGet, apiPatch, apiPost, apiPostForm, errorMessage } from "@/lib/api";
import {
  CHANNEL_LABELS,
  faDate,
  faNumber,
  IMAGE_ASSET_STATUS_LABELS,
  labelOf,
  STATUS_LABELS,
  statusTone,
} from "@/lib/format";
import type {
  ContentItem,
  Cycle,
  ImageAsset,
  ImageProviderConfig,
  Page,
  VisualBrief,
} from "@/lib/types";
import { VISUAL_GENERATION_LABELS } from "@/lib/types";
import { useResource } from "@/lib/use-api";

export default function VisualStudioPage() {
  const cycles = useResource<Page<Cycle>>("visual:cycles", () =>
    apiGet<Page<Cycle>>("/cycles", { limit: 30 }),
  );

  if (cycles.loading) return <LoadingBlock />;
  if (cycles.error) return <ErrorState message={cycles.error} retry={cycles.reload} />;

  const cycle = cycles.data?.items[0];
  if (!cycle) {
    return (
      <>
        <PageHeader title="استودیو تصاویر" subtitle="تولید و مدیریت دارایی‌های بصری محتوا." />
        <Card>
          <EmptyState
            title="محتوایی برای تصویرسازی وجود ندارد"
            description="ابتدا در یک چرخه محتوا تولید کنید."
            action={<Link className="button" href="/cycles">مدیریت چرخه‌ها</Link>}
          />
        </Card>
      </>
    );
  }

  return <VisualWorkspace cycles={cycles.data?.items ?? []} cycle={cycle} />;
}

function VisualWorkspace({ cycles, cycle }: { cycles: Cycle[]; cycle: Cycle }) {
  const { can } = useAuth();
  const [cycleId, setCycleId] = useState(cycle.id);
  const [itemId, setItemId] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  const items = useResource<Page<ContentItem>>(`visual:items:${cycleId}`, () =>
    apiGet<Page<ContentItem>>(`/cycles/${cycleId}/content/items`, { limit: 500 }),
  );
  const providers = useResource<ImageProviderConfig[]>("visual:providers", () =>
    apiGet<ImageProviderConfig[]>("/settings/image-providers"),
  );

  const filteredItems = useMemo(() => {
    const list = items.data?.items ?? [];
    const query = search.trim();
    return query
      ? list.filter(
          (item) =>
            (item.title ?? "").includes(query) || item.topic_title.includes(query),
        )
      : list;
  }, [items.data, search]);

  const selectedItem = items.data?.items.find((item) => item.id === itemId) ?? null;

  return (
    <>
      <PageHeader
        eyebrow="استودیو تصاویر"
        title="استودیو تصاویر"
        subtitle="بریف بصری، پرامپت تأییدشده، تولید یا بارگذاری تصویر و انتخاب دارایی نهایی."
        actions={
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
        }
      />

      <div className="stat-grid stat-grid-3">
        <StatCard label="محتوای قابل تصویرسازی" value={faNumber(filteredItems.length)} tone="sky" />
        <StatCard
          label="ارائه‌دهنده تصویر"
          value={faNumber(providers.data?.length ?? 0)}
          tone={providers.data && providers.data.length > 0 ? "green" : "amber"}
          hint="تنظیم‌شده در مدیریت سیستم"
        />
        <StatCard
          label="پیش‌فرض"
          value={providers.data?.find((provider) => provider.is_default)?.name ?? "—"}
          tone="violet"
        />
      </div>

      {providers.data && providers.data.length === 0 ? (
        <InlineAlert tone="warning" title="ارائه‌دهنده تصویر تنظیم نشده">
          تولید خودکار تصویر ممکن نیست؛ می‌توانید تصویر را دستی بارگذاری کنید یا از مدیر سیستم بخواهید
          ارائه‌دهنده را در تنظیمات پیکربندی کند.
        </InlineAlert>
      ) : null}

      <div className="grid-two">
        <SectionCard title="انتخاب محتوا" description="موردی را برای کار بصری انتخاب کنید.">
          {items.loading ? <LoadingBlock label="در حال خواندن محتوا…" /> : null}
          {items.error ? <ErrorState message={items.error} retry={items.reload} /> : null}
          <div className="input-with-button">
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="عنوان یا موضوع…" />
            <span className="icon-button" aria-hidden="true">
              <Search size={15} />
            </span>
          </div>
          {!items.loading && filteredItems.length === 0 ? (
            <EmptyState title="محتوایی یافت نشد" description="جست‌وجو را تغییر دهید یا چرخه دیگری را انتخاب کنید." />
          ) : null}
          {filteredItems.length > 0 ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>محتوا</th>
                    <th>کانال</th>
                    <th>وضعیت</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {filteredItems.slice(0, 100).map((item) => (
                    <tr key={item.id} className={item.id === itemId ? "is-selected" : undefined}>
                      <td>
                        <button type="button" className="link-button text-start" onClick={() => setItemId(item.id)}>
                          {item.title || item.topic_title}
                        </button>
                      </td>
                      <td>
                        <Badge tone="sky">{CHANNEL_LABELS[item.channel] ?? item.channel}</Badge>
                      </td>
                      <td>
                        <Badge tone={statusTone(item.status)}>{labelOf(STATUS_LABELS, item.status)}</Badge>
                      </td>
                      <td>
                        <button type="button" className="button button-small button-ghost" onClick={() => setItemId(item.id)}>
                          انتخاب
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </SectionCard>

        {selectedItem ? (
          <VisualItemPanel
            key={selectedItem.id}
            item={selectedItem}
            canEdit={can("content.manage")}
            onChanged={() => {
              items.reload();
              providers.reload();
            }}
          />
        ) : (
          <SectionCard title="کارگاه بصری" description="پس از انتخاب محتوا، بریف‌ها و تصاویر اینجا نمایش داده می‌شوند.">
            <EmptyState
              title="یک محتوا انتخاب کنید"
              description="از فهرست کنار، موردی را انتخاب کنید تا بریف بصری و دارایی‌هایش را ببینید."
            />
          </SectionCard>
        )}
      </div>
    </>
  );
}

function VisualItemPanel({
  item,
  canEdit,
  onChanged,
}: {
  item: ContentItem;
  canEdit: boolean;
  onChanged: () => void;
}) {
  const { user } = useAuth();
  const { push } = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [placement, setPlacement] = useState("cover");
  const [promptDrafts, setPromptDrafts] = useState<Record<string, string>>({});
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const briefs = useResource<VisualBrief[]>(`visual:briefs:${item.id}`, () =>
    apiGet<VisualBrief[]>(`/content-items/${item.id}/visual-briefs`),
  );
  const assets = useResource<ImageAsset[]>(`visual:assets:${item.id}`, () =>
    apiGet<ImageAsset[]>(`/content-items/${item.id}/assets`),
  );

  async function run<T>(action: () => Promise<T>, success: string) {
    setBusy(true);
    setError(null);
    try {
      await action();
      push({ title: success, tone: "success" });
      briefs.reload();
      assets.reload();
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function createBrief() {
    await run(
      () =>
        apiPost<VisualBrief>(`/content-items/${item.id}/visual-brief`, {
          actor: user?.username ?? "system",
          placement,
        }),
      "بریف بصری ساخته شد",
    );
  }

  async function approvePrompt(brief: VisualBrief, text: string) {
    await run(
      () =>
        apiPost<VisualBrief>(`/visual-briefs/${brief.id}/approve-prompt`, {
          approved_prompt: text,
          approver: user?.username ?? "system",
        }),
      "پرامپت تأیید شد",
    );
  }

  async function generate(brief: VisualBrief, text: string) {
    await run(
      () =>
        apiPost<ImageAsset>(`/visual-briefs/${brief.id}/generate`, {
          approved_prompt: text,
          actor: user?.username ?? "system",
        }),
      "تصویر تولید شد",
    );
  }

  async function selectAsset(asset: ImageAsset) {
    await run(() => apiPost<ImageAsset>(`/assets/${asset.id}/select`), "تصویر انتخاب شد");
  }

  async function upload(brief: VisualBrief) {
    if (!uploadFile) {
      setError("ابتدا یک فایل تصویر انتخاب کنید.");
      return;
    }
    const form = new FormData();
    form.append("file", uploadFile);
    form.append("actor", user?.username ?? "system");
    await run(
      () => apiPostForm<ImageAsset>(`/visual-briefs/${brief.id}/upload`, form),
      "تصویر بارگذاری شد",
    );
  }

  const allAssets = assets.data ?? [];

  return (
    <SectionCard
      title={item.title || item.topic_title}
      description={`${item.category_name} · ${CHANNEL_LABELS[item.channel] ?? item.channel}`}
      action={
        <Link className="button button-ghost button-small" href={`/cycles/${item.discovery_cycle_id}/content/${item.id}`}>
          صفحه محتوا
        </Link>
      }
    >
      {error ? (
        <InlineAlert tone="error" title="عملیات بصری انجام نشد">
          {error}
        </InlineAlert>
      ) : null}

      {briefs.loading ? <LoadingBlock label="در حال خواندن بریف‌ها…" /> : null}
      {briefs.error ? <ErrorState message={briefs.error} retry={briefs.reload} /> : null}

      {canEdit ? (
        <div className="inline-stats">
          <Field label="جایگاه تصویر">
            <select value={placement} onChange={(event) => setPlacement(event.target.value)}>
              <option value="cover">کاور</option>
              <option value="thumbnail">بندانگشتی</option>
              <option value="inline">درون متن</option>
            </select>
          </Field>
          <button type="button" className="button" onClick={createBrief} disabled={busy}>
            <ImagePlus size={15} aria-hidden="true" />
            {busy ? "در حال ساخت…" : "بریف بصری جدید"}
          </button>
        </div>
      ) : null}

      {(briefs.data ?? []).length === 0 && !briefs.loading ? (
        <EmptyState
          title="بریف بصری وجود ندارد"
          description={canEdit ? "اولین بریف را بسازید تا پرامپت و تصویر تولید شود." : "برای این محتوا بریفی ثبت نشده است."}
        />
      ) : null}

      {(briefs.data ?? []).map((brief) => {
        const activePrompt = promptDrafts[brief.id] ?? brief.approved_prompt ?? brief.prompt_text;
        return (
          <Card as="article" key={brief.id} className="stack">
            <div className="inline-between">
              <div className="header-actions">
                <Badge tone={statusTone(brief.status)}>{labelOf(STATUS_LABELS, brief.status)}</Badge>
                <Badge
                  tone={
                    brief.generation_status === "completed"
                      ? "green"
                      : brief.generation_status === "failed"
                        ? "red"
                        : brief.generation_status === "running" || brief.generation_status === "queued"
                          ? "amber"
                          : "neutral"
                  }
                >
                  {labelOf(VISUAL_GENERATION_LABELS, brief.generation_status)}
                </Badge>
                <span className="muted small">
                  {brief.placement} · نسبت {brief.aspect_ratio} · نسخه {faNumber(brief.prompt_version)}
                </span>
              </div>
              <span className="muted small">{faDate(brief.created_at)}</span>
            </div>

            {brief.generation_status === "failed" && brief.generation_error ? (
              <InlineAlert tone="error" title="تولید خودکار تصویر ناموفق بود">
                {brief.generation_error}
              </InlineAlert>
            ) : null}
            {brief.generation_status === "completed" ? (
              <p className="tiny muted">
                تولید تصویر در {faDate(brief.generation_completed_at)} تکمیل شد.
              </p>
            ) : null}

            <Field label="پرامپت تصویر" hint="پرامپت تأییدشده مبنای تولید است.">
              <textarea
                value={activePrompt}
                onChange={(event) =>
                  setPromptDrafts((current) => ({ ...current, [brief.id]: event.target.value }))
                }
                rows={4}
                disabled={!canEdit}
              />
            </Field>

            {canEdit ? (
              <div className="button-row">
                <button
                  type="button"
                  className="button button-ghost button-small"
                  disabled={busy || !activePrompt.trim()}
                  onClick={() => approvePrompt(brief, activePrompt.trim())}
                >
                  تأیید پرامپت
                </button>
                <button
                  type="button"
                  className="button button-small"
                  disabled={busy || !activePrompt.trim()}
                  onClick={() => generate(brief, activePrompt.trim())}
                >
                  <Wand2 size={15} aria-hidden="true" />
                  {brief.generation_status === "running" ? "در حال تولید…" : "تولید تصویر"}
                </button>
                <button
                  type="button"
                  className="button button-ghost button-small"
                  onClick={() =>
                    run(
                      () =>
                        apiPatch<VisualBrief>(`/visual-briefs/${brief.id}/prompt`, {
                          prompt_text: activePrompt.trim(),
                          actor: user?.username ?? "system",
                        }),
                      "پرامپت ذخیره شد",
                    )
                  }
                  disabled={busy || !activePrompt.trim()}
                >
                  ذخیره پرامپت
                </button>
              </div>
            ) : null}

            {canEdit ? (
              <div className="inline-stats">
                <input type="file" accept="image/*" onChange={(event) => setUploadFile(event.target.files?.[0] ?? null)} />
                <button type="button" className="button button-ghost button-small" onClick={() => upload(brief)} disabled={busy || !uploadFile}>
                  <Upload size={15} aria-hidden="true" />
                  بارگذاری دستی
                </button>
              </div>
            ) : null}
          </Card>
        );
      })}

      <div className="stack">
        <h3>دارایی‌های تصویری</h3>
        {assets.loading ? <LoadingBlock label="در حال خواندن تصاویر…" /> : null}
        {!assets.loading && allAssets.length === 0 ? (
          <EmptyState title="تصویری وجود ندارد" description="پس از تولید یا بارگذاری، تصاویر اینجا نمایش داده می‌شوند." />
        ) : null}
        {allAssets.length > 0 ? (
          <div className="asset-grid">
            {allAssets.map((asset) => (
              <Card as="article" key={asset.id} className="asset-card">
                <div className="asset-thumb">
                  <AuthenticatedImage path={`/assets/${asset.id}/file`} alt={asset.original_filename ?? "تصویر محتوا"} />
                </div>
                <div className="asset-meta">
                  <div className="inline-between">
                    <Badge tone={asset.status === "selected" || asset.is_selected ? "green" : "neutral"}>
                      {asset.is_selected
                        ? "انتخاب‌شده"
                        : labelOf(IMAGE_ASSET_STATUS_LABELS, asset.status)}
                    </Badge>
                    <span className="muted small">{faNumber(Math.round(asset.size_bytes / 1024))} KB</span>
                  </div>
                  <p className="tiny muted">
                    {asset.provider ?? (asset.source === "manual_upload" ? "بارگذاری دستی" : "تولیدشده")} ·{" "}
                    {faDate(asset.created_at)}
                  </p>
                  {canEdit && !asset.is_selected ? (
                    <button type="button" className="button button-small button-ghost" onClick={() => selectAsset(asset)} disabled={busy}>
                      <Sparkles size={14} aria-hidden="true" />
                      انتخاب به‌عنوان تصویر نهایی
                    </button>
                  ) : null}
                </div>
              </Card>
            ))}
          </div>
        ) : null}
      </div>
    </SectionCard>
  );
}
