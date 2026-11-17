"use client";

import { useState } from "react";

import { apiPost, errorMessage } from "@/lib/api";
import type { Workflow } from "@/lib/types";

export function CancelWorkflowButton({
  workflowId,
  onCancelled,
  label = "لغو اجرا",
  small = false,
}: {
  workflowId: string;
  onCancelled?: () => void;
  label?: string;
  small?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function cancel() {
    setBusy(true);
    setError(null);
    try {
      await apiPost<Workflow>(`/workflows/${workflowId}/cancel`);
      onCancelled?.();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="cancel-action">
      <button
        type="button"
        className={`button button-ghost button-danger ${small ? "button-small" : ""}`.trim()}
        onClick={cancel}
        disabled={busy}
        title="لغو همکارانه؛ نتایج ثبت‌شده حفظ می‌شوند"
      >
        {busy ? "در حال لغو…" : label}
      </button>
      {error ? <span className="tiny tone-red">{error}</span> : null}
    </span>
  );
}

export function isCancellable(status: string | null | undefined): boolean {
  return status === "running" || status === "pending";
}
