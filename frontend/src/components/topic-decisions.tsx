"use client";

import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, FileText, Save, XCircle } from "lucide-react";

import { useAuth } from "@/components/auth-provider";
import { useToast } from "@/components/toast";
import { Badge } from "@/components/ui";
import { apiPatch, apiPost, errorMessage } from "@/lib/api";
import { CHANNEL_LABELS } from "@/lib/format";
import type { Topic, TopicChannelsResponse, TopicDecisionResponse } from "@/lib/types";

const CHANNEL_OPTIONS = ["telegram", "instagram_reels", "blog", "youtube"] as const;

export function channelsLabel(channels: string[] | null | undefined): string {
  if (!channels) return "ترکیب خودکار";
  if (channels.length === 0) return "بدون کانال";
  return channels.map((channel) => CHANNEL_LABELS[channel] ?? channel).join("، ");
}

interface DecisionProps {
  cycleId: string;
  topic: Topic;
  onChanged?: () => void;
  compact?: boolean;
}

export function TopicDecisionButtons({ cycleId, topic, onChanged, compact = false }: DecisionProps) {
  const { user, authEnabled, can } = useAuth();
  const { push } = useToast();
  const [busy, setBusy] = useState<"approve" | "long" | "reject" | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [rejectNote, setRejectNote] = useState("");

  const canDecide = !authEnabled || can("content.approve");
  const reviewer = user?.username || "operator";
  const small = compact ? " button-small" : "";

  async function decide(decision: "approve" | "approve_long_form" | "reject") {
    if (!canDecide || busy) return;
    setBusy(decision === "approve" ? "approve" : decision === "approve_long_form" ? "long" : "reject");
    try {
      const result = await apiPost<TopicDecisionResponse>(
        `/cycles/${cycleId}/topics/${topic.id}/decision`,
        {
          decision,
          reviewer_id: reviewer,
          review_note: decision === "reject" ? rejectNote.trim() || null : null,
        },
      );
      if (decision === "reject") {
        push({ title: "موضوع رد شد", description: "این موضوع وارد مرحله تولید محتوا نمی‌شود.", tone: "success" });
        setRejecting(false);
        setRejectNote("");
      } else if (result.generation_started) {
        push({
          title: "موضوع تأیید شد",
          description: `تولید محتوا با کانال‌های ${channelsLabel(result.selected_channels)} آغاز شد.`,
          tone: "success",
        });
      } else if (result.research_started) {
        push({
          title: "موضوع تأیید شد",
          description: result.note ?? "پژوهش آغاز شد و تولید محتوا پس از تکمیل آن شروع می‌شود.",
          tone: "info",
        });
      } else {
        push({
          title: "موضوع تأیید شد",
          description:
            result.note ??
            "کانال‌ها ثبت شدند؛ تولید خودکار پس از آماده‌شدن پیش‌نیازها اجرا می‌شود.",
          tone: "success",
        });
      }
      onChanged?.();
    } catch (error) {
      push({ title: "ثبت تصمیم انجام نشد", description: errorMessage(error), tone: "error" });
    } finally {
      setBusy(null);
    }
  }

  if (!canDecide) {
    return <p className="muted tiny">برای تصمیم‌گیری درباره موضوع، مجوز تأیید محتوا لازم است.</p>;
  }

  return (
    <div className="topic-decision">
      <div className="button-row">
        <button
          type="button"
          className={`button${small}`}
          onClick={() => decide("approve")}
          disabled={Boolean(busy)}
        >
          <CheckCircle2 size={14} aria-hidden="true" />
          {busy === "approve" ? "در حال ثبت…" : "تأیید"}
        </button>
        <button
          type="button"
          className={`button button-ghost${small}`}
          onClick={() => decide("approve_long_form")}
          disabled={Boolean(busy)}
        >
          <FileText size={14} aria-hidden="true" />
          {busy === "long" ? "در حال ثبت…" : "تأیید با نسخه بلند"}
        </button>
        <button
          type="button"
          className={`button button-ghost${small}`}
          onClick={() => setRejecting((value) => !value)}
          disabled={Boolean(busy)}
        >
          <XCircle size={14} aria-hidden="true" />
          رد
        </button>
      </div>
      <p className="tiny muted topic-decision-hint">
        تأیید: تلگرام + ریلز · تأیید با نسخه بلند: همه کانال‌ها · انتخاب دستی از صفحه جزئیات
      </p>
      {rejecting ? (
        <div className="topic-reject-box">
          <label className="field">
            <span className="field-label">دلیل رد (اختیاری)</span>
            <textarea
              value={rejectNote}
              onChange={(event) => setRejectNote(event.target.value)}
              rows={2}
              maxLength={2000}
              placeholder="مثلاً خارج از دامنه، تکراری یا بدون منبع کافی"
            />
          </label>
          <div className="button-row">
            <button
              type="button"
              className="button button-danger button-small"
              onClick={() => decide("reject")}
              disabled={Boolean(busy)}
            >
              {busy === "reject" ? "در حال ثبت…" : "ثبت رد موضوع"}
            </button>
            <button
              type="button"
              className="button button-ghost button-small"
              onClick={() => setRejecting(false)}
              disabled={Boolean(busy)}
            >
              انصراف
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

interface ChannelPickerProps {
  cycleId: string;
  topic: Topic;
  onSaved?: () => void;
}

export function TopicChannelPicker({ cycleId, topic, onSaved }: ChannelPickerProps) {
  const { authEnabled, can } = useAuth();
  const { push } = useToast();
  const initial = useMemo(() => topic.selected_channels ?? [], [topic.selected_channels]);
  const [channels, setChannels] = useState<string[]>(initial);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setChannels(initial);
  }, [initial]);

  const canEdit = !authEnabled || can("content.approve");
  const changed = [...channels].sort().join("|") !== [...initial].sort().join("|");

  function toggle(channel: string) {
    setChannels((current) =>
      current.includes(channel) ? current.filter((value) => value !== channel) : [...current, channel],
    );
  }

  async function save() {
    if (!canEdit || busy) return;
    if (channels.length === 0) {
      push({ title: "حداقل یک کانال لازم است", description: "برای انتشار، دست‌کم یک کانال را انتخاب کنید.", tone: "warning" });
      return;
    }
    setBusy(true);
    try {
      const result = await apiPatch<TopicChannelsResponse>(
        `/cycles/${cycleId}/topics/${topic.id}/channels`,
        { channels, actor: "operator" },
      );
      push({
        title: "کانال‌های انتشار ذخیره شد",
        description: `تولید محتوا از ترکیب «${channelsLabel(result.selected_channels)}» استفاده می‌کند.`,
        tone: "success",
      });
      onSaved?.();
    } catch (error) {
      push({ title: "ذخیره کانال‌ها انجام نشد", description: errorMessage(error), tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="channel-picker">
      <div className="channel-options">
        {CHANNEL_OPTIONS.map((channel) => {
          const checked = channels.includes(channel);
          return (
            <label key={channel} className={checked ? "channel-option is-selected" : "channel-option"}>
              <input
                type="checkbox"
                checked={checked}
                onChange={() => toggle(channel)}
                disabled={!canEdit || busy}
              />
              <span>{CHANNEL_LABELS[channel] ?? channel}</span>
            </label>
          );
        })}
      </div>
      <p className="tiny muted">
        {topic.selected_channels === null
          ? "در حال حاضر ترکیب خودکار فعال است. با ذخیره، انتخاب دستی مبنای تولید محتوا می‌شود."
          : `انتخاب فعلی: ${channelsLabel(topic.selected_channels)}`}
      </p>
      {canEdit ? (
        <div className="button-row">
          <button type="button" className="button button-small" onClick={save} disabled={!changed || busy}>
            <Save size={14} aria-hidden="true" />
            {busy ? "در حال ذخیره…" : "ذخیره و اعمال در تولید"}
          </button>
          {changed ? <Badge tone="amber">تغییر ذخیره‌نشده</Badge> : null}
        </div>
      ) : (
        <p className="muted tiny">برای تغییر کانال‌ها مجوز تأیید محتوا لازم است.</p>
      )}
    </div>
  );
}
