"use client";

import { useMemo, useState } from "react";

import { Badge, EmptyState, Field, InlineAlert, SectionCard } from "@/components/ui";
import { apiGet, apiPost, errorMessage } from "@/lib/api";
import {
  faDate,
  faNumber,
  INPUT_METHOD_LABELS,
  labelOf,
  SOURCE_TYPE_LABELS,
  sourceTypeTone,
} from "@/lib/format";
import type { Category, CycleSourceList, CycleToolResult, InputContract } from "@/lib/types";
import { useResource } from "@/lib/use-api";

type Tool = "web" | "youtube" | "rss";

const TOOLS: Array<{ value: Tool; label: string; placeholder: string }> = [
  { value: "web", label: "جست‌وجوی وب (DuckDuckGo)", placeholder: "کلیدواژه جست‌وجو" },
  { value: "youtube", label: "جست‌وجوی یوتیوب", placeholder: "کلیدواژه جست‌وجو" },
  { value: "rss", label: "خواندن فید RSS", placeholder: "https://example.com/feed.xml" },
];

const DEFAULT_TOOL = TOOLS[0] as { value: Tool; label: string; placeholder: string };

const DUPLICATE_LABELS: Record<string, string> = {
  unique: "تکراری نیست",
  allowed_with_note: "نیازمند یادداشت تمایز",
  forbidden: "تکراری ممنوع",
};

function duplicateStatus(source: InputContract): string | null {
  const block = source.raw_metadata.duplicate_check;
  if (typeof block !== "object" || block === null || Array.isArray(block)) return null;
  const status = (block as Record<string, unknown>).status;
  return typeof status === "string" ? status : null;
}

function duplicateTone(status: string | null): "green" | "amber" | "red" | "neutral" {
  if (status === "unique") return "green";
  if (status === "allowed_with_note") return "amber";
  if (status === "forbidden") return "red";
  return "neutral";
}

export function CycleInputTools({ cycleId }: { cycleId: string }) {
  const categories = useResource<Category[]>("categories:cycle-tools", () => apiGet<Category[]>("/categories"));
  const sources = useResource<CycleSourceList>(`cycle-sources:${cycleId}`, () =>
    apiGet<CycleSourceList>(`/cycles/${cycleId}/sources`, { limit: 100 }),
  );

  const [categoryId, setCategoryId] = useState("");
  const [tool, setTool] = useState<Tool>("web");
  const [query, setQuery] = useState("");
  const [maxResults, setMaxResults] = useState(5);
  const [manualCategoryId, setManualCategoryId] = useState("");
  const [manualUrl, setManualUrl] = useState("");
  const [manualTitle, setManualTitle] = useState("");
  const [manualNote, setManualNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [toolResult, setToolResult] = useState<CycleToolResult | null>(null);

  const activeCategories = useMemo(() => (categories.data ?? []).filter((item) => item.is_active), [categories.data]);
  const selectedCategory = categoryId || activeCategories[0]?.id || "";
  const selectedManualCategory = manualCategoryId || activeCategories[0]?.id || "";
  const activeTool = TOOLS.find((item) => item.value === tool) ?? DEFAULT_TOOL;

  async function runTool() {
    setError(null);
    setNotice(null);
    setToolResult(null);
    if (!selectedCategory) {
      setError("ابتدا یک دسته‌بندی انتخاب کنید.");
      return;
    }
    if (!query.trim()) {
      setError("عبارت جست‌وجو یا آدرس فید را وارد کنید.");
      return;
    }
    setBusy(true);
    try {
      const result = await apiPost<CycleToolResult>(`/cycles/${cycleId}/tools`, {
        category_id: selectedCategory,
        tool,
        query: tool === "rss" ? undefined : query.trim(),
        feed_url: tool === "rss" ? query.trim() : undefined,
        max_results: maxResults,
      });
      setToolResult(result);
      if (result.error) {
        setError(result.error);
      } else {
        setNotice(`${faNumber(result.created)} منبع خودکار به چرخه افزوده شد (اولویت ۲).`);
        sources.reload();
      }
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function addManual() {
    setError(null);
    setNotice(null);
    if (!selectedManualCategory) {
      setError("ابتدا یک دسته‌بندی انتخاب کنید.");
      return;
    }
    if (!manualUrl.trim()) {
      setError("آدرس منبع را وارد کنید.");
      return;
    }
    setBusy(true);
    try {
      await apiPost<CycleSourceList>(`/cycles/${cycleId}/sources`, {
        category_id: selectedManualCategory,
        url: manualUrl.trim(),
        title: manualTitle.trim() || undefined,
        note: manualNote.trim() || undefined,
      });
      setManualUrl("");
      setManualTitle("");
      setManualNote("");
      setNotice("منبع دستی با اولویت ۱ به چرخه افزوده شد.");
      sources.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid-two">
      <SectionCard
        title="افزودن منبع دستی"
        description="منابع دستی همیشه اولویت ۱ دارند و پیش از نتایج خودکار در چرخه مصرف می‌شوند."
      >
        <div className="form-grid">
          <Field label="دسته‌بندی">
            <select value={selectedManualCategory} onChange={(event) => setManualCategoryId(event.target.value)}>
              {activeCategories.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="آدرس منبع" hint="لینک وب، ویدیو یوتیوب یا هر نشانی عمومی">
            <input
              dir="ltr"
              value={manualUrl}
              onChange={(event) => setManualUrl(event.target.value)}
              placeholder="https://…"
            />
          </Field>
          <Field label="عنوان (اختیاری)">
            <input value={manualTitle} onChange={(event) => setManualTitle(event.target.value)} />
          </Field>
          <Field label="یادداشت (اختیاری)">
            <textarea rows={2} value={manualNote} onChange={(event) => setManualNote(event.target.value)} />
          </Field>
        </div>
        <div className="button-row">
          <button type="button" className="button" onClick={addManual} disabled={busy}>
            افزودن به چرخه
          </button>
        </div>
      </SectionCard>

      <SectionCard
        title="ابزارهای ورودی چرخه"
        description="همان ابزارهایی که از طریق MCP در دسترس عامل‌ها هستند؛ نتایج با اولویت ۲ ثبت می‌شوند."
      >
        <div className="form-grid">
          <Field label="دسته‌بندی">
            <select value={selectedCategory} onChange={(event) => setCategoryId(event.target.value)}>
              {activeCategories.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="ابزار">
            <select value={tool} onChange={(event) => setTool(event.target.value as Tool)}>
              {TOOLS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label={tool === "rss" ? "آدرس فید" : "عبارت جست‌وجو"}>
            <input dir="ltr" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={activeTool.placeholder} />
          </Field>
          <Field label="حداکثر نتیجه">
            <input
              type="number"
              min={1}
              max={20}
              value={maxResults}
              onChange={(event) => setMaxResults(Number(event.target.value) || 5)}
            />
          </Field>
        </div>
        <div className="button-row">
          <button type="button" className="button" onClick={runTool} disabled={busy}>
            اجرای ابزار
          </button>
        </div>
        {toolResult ? (
          <div className="mini-table">
            {toolResult.results.length === 0 ? (
              <p className="muted small">نتیجه‌ای برگشت داده نشد.</p>
            ) : (
              toolResult.results.slice(0, 8).map((item, index) => (
                <div className="mini-row" key={`${item.url ?? item.title ?? "result"}-${index}`}>
                  <span>{item.title ?? item.url ?? "بدون عنوان"}</span>
                  <span className="muted small" dir="ltr">
                    {item.url ?? ""}
                  </span>
                </div>
              ))
            )}
          </div>
        ) : null}
      </SectionCard>

      {error ? <InlineAlert tone="error" title="خطا">{error}</InlineAlert> : null}
      {notice ? <InlineAlert tone="success" title="انجام شد">{notice}</InlineAlert> : null}

      <SectionCard
        title="منابع متصل به این چرخه"
        description="منابع دستی (اولویت ۱) و خودکار (اولویت ۲) به‌همراه وضعیت بررسی تکراری‌بودن"
      >
        {sources.loading ? <p className="muted small">در حال خواندن منابع…</p> : null}
        {sources.error ? <InlineAlert tone="error" title="خطا">{sources.error}</InlineAlert> : null}
        {sources.data && sources.data.items.length === 0 ? (
          <EmptyState title="هنوز منبعی متصل نشده" description="یک منبع دستی اضافه کنید یا یکی از ابزارها را اجرا کنید." />
        ) : null}
        {sources.data && sources.data.items.length > 0 ? (
          <div className="mini-table">
            {sources.data.items.map((source) => {
              const status = duplicateStatus(source);
              return (
                <div className="mini-row" key={source.source_id}>
                  <span>
                    {source.title ?? source.original_url ?? "بدون عنوان"}{" "}
                    <Badge tone={sourceTypeTone(source.source_type)}>
                      {labelOf(SOURCE_TYPE_LABELS, source.source_type)}
                    </Badge>{" "}
                    <Badge tone={source.priority === 1 ? "violet" : "sky"}>
                      {source.priority === 1 ? "دستی · ۱" : "خودکار · ۲"}
                    </Badge>{" "}
                    <span className="muted tiny">
                      {labelOf(INPUT_METHOD_LABELS, source.input_method)}
                    </span>
                  </span>
                  <span className="inline-between small">
                    {status ? <Badge tone={duplicateTone(status)}>{DUPLICATE_LABELS[status] ?? status}</Badge> : null}
                    <span className="muted">{faDate(source.created_at)}</span>
                  </span>
                </div>
              );
            })}
          </div>
        ) : null}
      </SectionCard>
    </div>
  );
}
