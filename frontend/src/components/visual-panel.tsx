"use client";

import { useEffect, useRef, useState } from "react";

import { Badge, Field, InlineAlert, SectionCard } from "@/components/ui";
import { AuthenticatedImage } from "@/components/authenticated-image";
import { apiGet, apiPatch, apiPost, apiPostForm, errorMessage } from "@/lib/api";
import { faDate, faNumber, labelOf, statusTone } from "@/lib/format";
import type { ImageAsset, VisualBrief } from "@/lib/types";

const VISUAL_STATUS_LABELS: Record<string, string> = {
  draft: "پیش‌نویس",
  prompt_ready: "آماده‌ی پرامپت",
  prompt_approved: "پرامپت تأییدشده",
  generated: "تولیدشده",
  uploaded: "بارگذاری‌شده",
  selected: "انتخاب‌شده",
  rejected: "ردشده",
};

/**
 * Human-controlled visual production panel.
 *
 * Copy Prompt never calls a provider. Approve & Generate sends exactly the
 * prompt the reviewer approved. Manual upload is a first-class alternative and
 * the asset library keeps prompt/provider/checksum provenance for audit.
 */
export function VisualPanel({ itemId }: { itemId: string }) {
  const [briefs, setBriefs] = useState<VisualBrief[]>([]);
  const [assets, setAssets] = useState<ImageAsset[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [prompt, setPrompt] = useState("");
  const [actor, setActor] = useState("editor");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  async function refresh() {
    const [nextBriefs, nextAssets] = await Promise.all([
      apiGet<VisualBrief[]>(`/content-items/${itemId}/visual-briefs`),
      apiGet<ImageAsset[]>(`/content-items/${itemId}/assets`),
    ]);
    setBriefs(nextBriefs);
    setAssets(nextAssets);
    const active = nextBriefs[0] ?? null;
    setActiveId((current) => current ?? active?.id ?? null);
  }

  useEffect(() => {
    let mounted = true;
    setError(null);
    Promise.all([
      apiGet<VisualBrief[]>(`/content-items/${itemId}/visual-briefs`),
      apiGet<ImageAsset[]>(`/content-items/${itemId}/assets`),
    ])
      .then(([nextBriefs, nextAssets]) => {
        if (!mounted) return;
        setBriefs(nextBriefs);
        setAssets(nextAssets);
        setActiveId(nextBriefs[0]?.id ?? null);
      })
      .catch((caught: unknown) => {
        if (mounted) setError(errorMessage(caught));
      });
    return () => {
      mounted = false;
    };
  }, [itemId]);

  const active = briefs.find((brief) => brief.id === activeId) ?? null;

  useEffect(() => {
    setPrompt(active?.approved_prompt ?? active?.prompt_text ?? "");
  }, [active?.id, active?.prompt_text, active?.approved_prompt]);

  async function run(action: () => Promise<void>, success: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      await refresh();
      setNotice(success);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function createBrief() {
    return run(async () => {
      const created = await apiPost<VisualBrief>(`/content-items/${itemId}/visual-brief`, {
        actor: actor.trim() || "editor",
      });
      setActiveId(created.id);
    }, "بریف بصری و پرامپت پیش‌نویس ساخته شد.");
  }

  function savePrompt() {
    if (!active) return;
    return run(async () => {
      await apiPatch<VisualBrief>(`/visual-briefs/${active.id}/prompt`, {
        prompt_text: prompt,
        actor: actor.trim() || "editor",
      });
    }, "پرامپت ذخیره شد. تأیید قبلی در صورت وجود لغو می‌شود.");
  }

  async function copyPrompt() {
    if (!active) return;
    setError(null);
    setNotice(null);
    try {
      await navigator.clipboard.writeText(prompt);
      setNotice("پرامپت کپی شد. هیچ درخواستی به ارائه‌دهنده‌ی تصویر ارسال نشد.");
    } catch {
      setError("مرورگر اجازه‌ی دسترسی به کلیپ‌بورد نداد؛ متن پرامپت را دستی انتخاب و کپی کنید.");
    }
  }

  function approveAndGenerate() {
    if (!active) return;
    return run(async () => {
      await apiPost<ImageAsset>(`/visual-briefs/${active.id}/generate`, {
        approved_prompt: prompt,
        actor: actor.trim() || "editor",
      });
    }, "پرامپت تأیید و تصویر با همین متن دقیق تولید شد.");
  }

  function upload(file: File) {
    if (!active) return;
    return run(async () => {
      const form = new FormData();
      form.append("file", file);
      form.append("actor", actor.trim() || "editor");
      await apiPostForm<ImageAsset>(`/visual-briefs/${active.id}/upload`, form);
    }, "تصویر دستی بارگذاری شد.");
  }

  function selectAsset(assetId: string) {
    return run(async () => {
      await apiPost<ImageAsset>(`/assets/${assetId}/select`);
    }, "تصویر انتخاب شد و برای خروجی نهایی تعیین گردید.");
  }

  return (
    <SectionCard
      title="تولید تصویر"
      description="پرامپت را بررسی و کپی کنید؛ تولید فقط پس از تأیید صریح انجام می‌شود."
      action={
        <button type="button" className="button button-ghost" onClick={createBrief} disabled={busy}>
          بریف بصری جدید
        </button>
      }
    >
      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <Field label="شناسه کاربر" hint="در رویدادهای حسابرسی ثبت می‌شود.">
        <input value={actor} onChange={(event) => setActor(event.target.value)} />
      </Field>

      {briefs.length === 0 ? (
        <p className="muted small">هنوز بریف بصری برای این محتوا ساخته نشده است.</p>
      ) : (
        <>
          <Field label="نسخه‌ی بریف">
            <select value={activeId ?? ""} onChange={(event) => setActiveId(event.target.value)}>
              {briefs.map((brief) => (
                <option key={brief.id} value={brief.id}>
                  نسخه {faNumber(brief.prompt_version)} · {labelOf(VISUAL_STATUS_LABELS, brief.status)}
                </option>
              ))}
            </select>
          </Field>

          {active ? (
            <div className="inline-between">
              <Badge tone={statusTone(active.status)}>{labelOf(VISUAL_STATUS_LABELS, active.status)}</Badge>
              <span className="muted small">
                نسبت تصویر {active.aspect_ratio} · {faDate(active.created_at)}
              </span>
            </div>
          ) : null}

          <Field label="پرامپت تصویر" hint="تولید همیشه با همین متن انجام می‌شود.">
            <textarea rows={6} value={prompt} onChange={(event) => setPrompt(event.target.value)} />
          </Field>

          <div className="button-row">
            <button type="button" className="button button-ghost" onClick={copyPrompt} disabled={!active || busy}>
              کپی پرامپت
            </button>
            <button type="button" className="button" onClick={savePrompt} disabled={!active || busy}>
              ذخیره پرامپت
            </button>
            <button type="button" className="button button-success" onClick={approveAndGenerate} disabled={!active || busy}>
              تأیید و تولید
            </button>
          </div>

          <div className="button-row">
            <input
              ref={fileRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) void upload(file);
                event.target.value = "";
              }}
              hidden
            />
            <button
              type="button"
              className="button button-ghost"
              onClick={() => fileRef.current?.click()}
              disabled={!active || busy}
            >
              بارگذاری تصویر دستی
            </button>
          </div>
        </>
      )}

      <h3 className="small">کتابخانه‌ی تصاویر</h3>
      {assets.length === 0 ? (
        <p className="muted small">هنوز تصویری تولید یا بارگذاری نشده است.</p>
      ) : (
        <ul className="asset-grid">
          {assets.map((asset) => (
            <li key={asset.id} className="asset-card">
              <AuthenticatedImage
                path={`/assets/${asset.id}/file`}
                alt={asset.original_filename ?? "تصویر محتوا"}
                className="asset-thumb"
              />
              <div className="asset-meta">
                <Badge tone={asset.is_selected ? "green" : "neutral"}>
                  {asset.source === "manual_upload" ? "بارگذاری دستی" : "تولیدشده"}
                </Badge>
                <span className="muted tiny">
                  {asset.content_type} · {faNumber(asset.size_bytes)} بایت
                </span>
                {asset.provider ? (
                  <span className="muted tiny">
                    {asset.provider} · {asset.model ?? "—"}
                  </span>
                ) : null}
                <span className="muted tiny mono">{asset.checksum.slice(0, 12)}…</span>
              </div>
              {asset.prompt_used ? (
                <details>
                  <summary className="text-link tiny">پرامپت استفاده‌شده</summary>
                  <pre className="json-block tiny">{asset.prompt_used}</pre>
                </details>
              ) : null}
              <button
                type="button"
                className="button button-ghost"
                onClick={() => selectAsset(asset.id)}
                disabled={busy || asset.is_selected}
              >
                {asset.is_selected ? "انتخاب‌شده" : "انتخاب برای خروجی"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}
