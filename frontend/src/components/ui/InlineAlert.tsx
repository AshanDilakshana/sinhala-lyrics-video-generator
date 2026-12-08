"use client";

import { AlertTriangle, X } from "lucide-react";

interface InlineAlertProps {
  title?: string;
  message: string;
  onDismiss?: () => void;
}

/** Inline error banner for panel-level failures (persistent until dismissed or resolved). */
export default function InlineAlert({ title = "Something went wrong", message, onDismiss }: InlineAlertProps) {
  return (
    <div
      role="alert"
      className="animate-studio-pop flex items-start gap-2.5 rounded-xl border border-rose-500/35 bg-rose-500/10 px-3.5 py-3 text-xs text-rose-100"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-rose-200">{title}</p>
        <p className="mt-0.5 leading-relaxed text-rose-200/80">{message}</p>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss error"
          className="-mr-1 -mt-0.5 rounded-md p-1 text-rose-300/70 transition-colors hover:bg-rose-500/15 hover:text-rose-100"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
  );
}
