"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  ArrowUpCircle,
  CheckCircle2,
  ExternalLink,
  Loader2,
  RefreshCw,
  X,
} from "lucide-react";
import { resolveApiBase } from "../lib/apiBase";

interface UpdateCheckPayload {
  current_version: string;
  latest_version: string;
  update_available: boolean;
  release_name: string;
  release_notes: string;
  release_url: string;
  published_at: string | null;
  source: string;
  repo: string;
  repo_url: string;
  can_auto_update: boolean;
  local_commit: string | null;
  local_branch: string | null;
  offline: boolean;
  error: string | null;
}

interface UpdateProgressState {
  status: "idle" | "running" | "completed" | "failed";
  progress: number;
  step: string;
  message: string;
  error: string | null;
  restart_required: boolean;
  updated_to: string | null;
}

export default function UpdateNotifier() {
  const [info, setInfo] = useState<UpdateCheckPayload | null>(null);
  const [isChecking, setIsChecking] = useState<boolean>(false);
  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [updateProgress, setUpdateProgress] = useState<UpdateProgressState | null>(null);
  const pollRef = useRef<number | null>(null);

  useEffect(() => {
    if (!modalOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setModalOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [modalOpen]);

  const checkUpdates = useCallback(async (force = false) => {
    setIsChecking(true);
    try {
      const apiBase = resolveApiBase();
      const res = await fetch(`${apiBase}/api/updates/check?force=${force ? "true" : "false"}`);
      if (!res.ok) return;
      const data: UpdateCheckPayload = await res.json();
      setInfo(data);
    } catch {
      // Backend offline or unreachable; silently ignore
    } finally {
      setIsChecking(false);
    }
  }, []);

  useEffect(() => {
    checkUpdates(false);
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current);
    };
  }, [checkUpdates]);

  const startAutoUpdate = async () => {
    try {
      const apiBase = resolveApiBase();
      const res = await fetch(`${apiBase}/api/updates/apply`, { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setUpdateProgress({
          status: "failed",
          progress: 100,
          step: "failed",
          message: "Auto-update could not start.",
          error: data.detail || `Server responded ${res.status}`,
          restart_required: false,
          updated_to: null,
        });
        return;
      }
      setUpdateProgress(data);
      if (pollRef.current) window.clearInterval(pollRef.current);
      pollRef.current = window.setInterval(async () => {
        try {
          const sRes = await fetch(`${apiBase}/api/updates/status`);
          if (!sRes.ok) return;
          const st: UpdateProgressState = await sRes.json();
          setUpdateProgress(st);
          if (st.status === "completed" || st.status === "failed") {
            if (pollRef.current) {
              window.clearInterval(pollRef.current);
              pollRef.current = null;
            }
            if (st.status === "completed") {
              checkUpdates(true);
            }
          }
        } catch {
          // ignore transient poll errors
        }
      }, 800);
    } catch (err: any) {
      setUpdateProgress({
        status: "failed",
        progress: 100,
        step: "failed",
        message: "Failed to contact update service.",
        error: err?.message || "Network error",
        restart_required: false,
        updated_to: null,
      });
    }
  };

  if (!info) return null;

  const hasUpdate = info.update_available;

  return (
    <>
      <button
        type="button"
        onClick={() => setModalOpen(true)}
        title={
          hasUpdate
            ? `New version v${info.latest_version} available on GitHub! Click to view & update.`
            : `Version v${info.current_version} (Up to date — click to check for updates)`
        }
        className={`ui-chip h-7 transition-colors ${
          hasUpdate
            ? "border-emerald-400/70 bg-emerald-500/20 text-emerald-200 shadow-[0_0_12px_rgba(16,185,129,0.35)] hover:bg-emerald-500/30 animate-pulse"
            : "border-zinc-700/80 bg-zinc-900/90 text-zinc-300 hover:border-zinc-500 hover:text-white"
        }`}
      >
        {hasUpdate ? (
          <>
            <ArrowUpCircle className="h-3.5 w-3.5 text-emerald-300" />
            Update v{info.latest_version}
          </>
        ) : (
          <>v{info.current_version}</>
        )}
      </button>

      {modalOpen &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Software Updates"
            onClick={() => setModalOpen(false)}
            className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
          >
          <div
            onClick={(e) => e.stopPropagation()}
            className="max-h-[92vh] w-full max-w-md overflow-y-auto rounded-2xl border border-zinc-800 bg-zinc-950 p-4 sm:p-5 text-zinc-100 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3 border-b border-zinc-800 pb-3">
              <div>
                <div className="flex items-center gap-2">
                  {hasUpdate ? (
                    <ArrowUpCircle className="h-5 w-5 text-emerald-400" />
                  ) : (
                    <CheckCircle2 className="h-5 w-5 text-amber-400" />
                  )}
                  <h2 className="text-sm font-bold text-white">
                    {hasUpdate ? `Update Available — v${info.latest_version}` : "Software Updates"}
                  </h2>
                </div>
                <p className="mt-0.5 text-[11px] text-zinc-400">
                  Installed: <span className="font-mono text-zinc-200">v{info.current_version}</span>
                  {info.local_commit ? ` (${info.local_commit})` : ""} • Latest:{" "}
                  <span className="font-mono text-emerald-300">v{info.latest_version}</span>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                aria-label="Close software updates dialog"
                className="ui-icon-btn border border-zinc-800 bg-zinc-900"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {info.offline && (
              <div className="mt-3 rounded-xl border border-amber-500/35 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                Could not reach GitHub right now (offline or network restricted). Click Check Again when online.
              </div>
            )}

            {hasUpdate && (
              <div className="mt-3 rounded-xl border border-zinc-800 bg-zinc-900/80 p-3">
                <div className="text-[11px] font-bold text-amber-300">
                  {info.release_name || `Release v${info.latest_version}`}
                </div>
                <div className="mt-1.5 max-h-44 overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-zinc-300">
                  {info.release_notes || "New improvements, bug fixes, and studio features are ready to install."}
                </div>
              </div>
            )}

            {!hasUpdate && !info.offline && (
              <div className="mt-3 rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3 py-2.5 text-xs text-emerald-200">
                You are running the latest version (<span className="font-mono font-bold">v{info.current_version}</span>).
              </div>
            )}

            {updateProgress && updateProgress.status !== "idle" && (
              <div className="mt-3 rounded-xl border border-zinc-800 bg-zinc-900 p-3 space-y-2">
                <div className="flex items-center justify-between text-xs font-semibold">
                  <span
                    className={
                      updateProgress.status === "failed"
                        ? "text-red-300"
                        : updateProgress.status === "completed"
                          ? "text-emerald-300"
                          : "text-amber-300"
                    }
                  >
                    {updateProgress.message}
                  </span>
                  <span className="font-mono text-[11px] text-zinc-400">
                    {updateProgress.progress}%
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                  <div
                    className={`h-full transition-all duration-300 ${
                      updateProgress.status === "failed"
                        ? "bg-red-500"
                        : updateProgress.status === "completed"
                          ? "bg-emerald-400"
                          : "bg-amber-400"
                    }`}
                    style={{ width: `${updateProgress.progress}%` }}
                  />
                </div>
                {updateProgress.error && (
                  <p className="text-[11px] text-red-300">{updateProgress.error}</p>
                )}
                {updateProgress.restart_required && (
                  <p className="text-[11px] text-emerald-200">
                    Right-click the system tray icon → <strong>Exit &amp; Stop Server</strong>, then reopen <strong>TikTok Studio Pro</strong> to load v{updateProgress.updated_to}.
                  </p>
                )}
              </div>
            )}

            <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={isChecking || updateProgress?.status === "running"}
                  onClick={() => checkUpdates(true)}
                  className="ui-btn-secondary"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${isChecking ? "animate-spin" : ""}`} />
                  {isChecking ? "Checking..." : "Check Again"}
                </button>
                <a
                  href={info.release_url}
                  target="_blank"
                  rel="noreferrer"
                  className="ui-btn-secondary"
                >
                  GitHub
                  <ExternalLink className="h-3 w-3" />
                </a>
              </div>

              {hasUpdate && info.can_auto_update && (
                <button
                  type="button"
                  disabled={updateProgress?.status === "running" || updateProgress?.status === "completed"}
                  onClick={startAutoUpdate}
                  className="ui-btn bg-emerald-500 px-4 font-bold text-zinc-950 hover:bg-emerald-400"
                >
                  {updateProgress?.status === "running" ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <ArrowUpCircle className="h-3.5 w-3.5" />
                  )}
                  {updateProgress?.status === "running"
                    ? "Updating..."
                    : updateProgress?.status === "completed"
                      ? "Updated ✓"
                      : "Update Now"}
                </button>
              )}
            </div>
          </div>
        </div>,
          document.body
        )}
    </>
  );
}
