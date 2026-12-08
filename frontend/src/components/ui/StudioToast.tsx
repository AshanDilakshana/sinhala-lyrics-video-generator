"use client";

import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";

export type ToastTone = "success" | "error" | "warning" | "info";

const ERROR_RE = /\b(fail(ed|ure)?|error|could not|couldn't|cannot|can't|unable|invalid|blocked|denied|not found|offline)\b|❌/i;
const WARN_RE = /\b(first|please|too short|at least|no main|stopped|cancel(l)?ed|missing|paste)\b|⚠/i;
const SUCCESS_RE = /\b(saved|success(fully)?|applied|deleted|added|created|copied|exported|rendered|updated|opened|loaded|synced|reset|ready|done|complete(d)?|started|undid|redid|moved|popped)\b|✓|✅/i;

/** Infer a tone from free-form status text so existing `showToast(msg)` calls get correct styling. */
export function inferToastTone(message: string): ToastTone {
  if (ERROR_RE.test(message)) return "error";
  if (WARN_RE.test(message)) return "warning";
  if (SUCCESS_RE.test(message)) return "success";
  return "info";
}

const TONE_STYLES: Record<ToastTone, { box: string; icon: string; Icon: typeof Info }> = {
  success: { box: "border-emerald-500/35", icon: "text-emerald-400", Icon: CheckCircle2 },
  error: { box: "border-rose-500/45", icon: "text-rose-400", Icon: AlertTriangle },
  warning: { box: "border-amber-500/45", icon: "text-amber-400", Icon: AlertTriangle },
  info: { box: "border-sky-500/35", icon: "text-sky-400", Icon: Info },
};

interface StudioToastProps {
  message: string | null;
  onDismiss?: () => void;
}

/** Top-right status toast with tone-aware icon, screen-reader announcement and dismiss button. */
export default function StudioToast({ message, onDismiss }: StudioToastProps) {
  if (!message) return null;
  const tone = inferToastTone(message);
  const { box, icon, Icon } = TONE_STYLES[tone];

  return (
    <div
      className="pointer-events-none fixed inset-x-0 top-16 z-[120] flex justify-center px-4 sm:inset-x-auto sm:right-4 sm:justify-end"
      role={tone === "error" ? "alert" : "status"}
      aria-live={tone === "error" ? "assertive" : "polite"}
    >
      <div
        key={message}
        className={`animate-toast-in pointer-events-auto flex w-full max-w-sm items-start gap-2.5 rounded-xl border bg-zinc-900/95 px-3.5 py-2.5 text-[13px] text-zinc-100 shadow-2xl shadow-black/50 backdrop-blur ${box}`}
      >
        <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${icon}`} />
        <p className="min-w-0 flex-1 leading-snug">{message}</p>
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            aria-label="Dismiss notification"
            className="-mr-1 rounded-md p-0.5 text-zinc-500 transition-colors hover:bg-zinc-800 hover:text-zinc-200"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>
    </div>
  );
}
