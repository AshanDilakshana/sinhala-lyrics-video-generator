"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { API_BASE } from "../lib/apiBase";

interface ComponentVariant {
  id: string;
  label: string;
  size_mb: number;
  size_label: string;
  recommended: boolean;
  available: boolean;
  note: string;
}

interface AIComponentItem {
  id: string;
  name: string;
  short_name: string;
  category: string;
  description: string;
  installed: boolean;
  installed_detail: string | null;
  size_mb: number;
  size_label: string;
  requires: string[];
  variants: ComponentVariant[];
  recommended_variant: string | null;
}

interface DownloadState {
  active: boolean;
  component_id: string | null;
  variant: string | null;
  status: string;
  progress: number;
  downloaded_mb: number;
  total_mb: number;
  speed_mbps: number;
  step: string;
  message: string;
  error: string | null;
}

interface ComponentsCatalog {
  components: AIComponentItem[];
  installed_count: number;
  total_count: number;
  missing_count: number;
  all_installed: boolean;
  gpu: {
    present: boolean;
    name: string | null;
    vram_mb: number;
  };
  download: DownloadState;
}

const BANNER_DISMISSED_KEY = "tk_ai_models_banner_dismissed_v1";

export default function ComponentsManager() {
  const [catalog, setCatalog] = useState<ComponentsCatalog | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [bannerDismissed, setBannerDismissed] = useState(true);
  const [selectedVariant, setSelectedVariant] = useState<string>("cpu");
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const fetchCatalog = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/components`, { cache: "no-store" });
      if (!res.ok) return;
      const data: ComponentsCatalog = await res.json();
      setCatalog(data);
      const runtime = data.components.find((c) => c.id === "ai_runtime");
      if (runtime?.recommended_variant) {
        setSelectedVariant((prev) =>
          prev === "cpu" || prev === "cuda" ? prev : runtime.recommended_variant || "cpu"
        );
      }
    } catch {
      // Ignore while backend is starting
    }
  }, []);

  useEffect(() => {
    try {
      const dismissed = sessionStorage.getItem(BANNER_DISMISSED_KEY) === "1";
      setBannerDismissed(dismissed);
    } catch {
      setBannerDismissed(false);
    }
    fetchCatalog();
  }, [fetchCatalog]);

  // Sync default variant when catalog loads for the first time
  const initializedVariantRef = useRef(false);
  useEffect(() => {
    if (!initializedVariantRef.current && catalog) {
      const runtime = catalog.components.find((c) => c.id === "ai_runtime");
      if (runtime?.recommended_variant) {
        setSelectedVariant(runtime.recommended_variant);
      }
      initializedVariantRef.current = true;
    }
  }, [catalog]);

  // Poll while a download is active
  useEffect(() => {
    if (catalog?.download?.active) {
      if (!pollRef.current) {
        pollRef.current = setInterval(() => {
          fetchCatalog();
        }, 700);
      }
    } else if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
    return () => {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [catalog?.download?.active, fetchCatalog]);

  useEffect(() => {
    if (!modalOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setModalOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [modalOpen]);

  const handleConfirmDownload = async (item: AIComponentItem) => {
    setActionError(null);
    setConfirmingId(null);
    try {
      const res = await fetch(`${API_BASE}/api/components/${item.id}/download`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          confirmed: true,
          variant: item.id === "ai_runtime" ? selectedVariant : undefined,
        }),
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        setActionError(payload.detail || "Could not start download.");
        return;
      }
      await fetchCatalog();
    } catch {
      setActionError("Could not connect to backend server.");
    }
  };

  const handleCancelDownload = async () => {
    setActionError(null);
    try {
      await fetch(`${API_BASE}/api/components/cancel`, { method: "POST" });
      await fetchCatalog();
    } catch {
      // Ignore
    }
  };

  const dismissBanner = () => {
    setBannerDismissed(true);
    try {
      sessionStorage.setItem(BANNER_DISMISSED_KEY, "1");
    } catch {
      // Ignore
    }
  };

  const dl = catalog?.download;
  const isDownloading = Boolean(dl?.active);
  const allInstalled = Boolean(catalog?.all_installed);
  const installedCount = catalog?.installed_count ?? 0;
  const totalCount = catalog?.total_count ?? 3;
  const showMissingBanner =
    Boolean(catalog) && !allInstalled && !bannerDismissed && !modalOpen;

  const getEffectiveSizeLabel = (item: AIComponentItem) => {
    if (item.id === "ai_runtime" && item.variants.length > 0) {
      const chosen = item.variants.find((v) => v.id === selectedVariant) || item.variants[0];
      return chosen.size_label;
    }
    return item.size_label;
  };

  return (
    <>
      <button
        type="button"
        onClick={() => {
          setModalOpen(true);
          fetchCatalog();
        }}
        title={
          isDownloading
            ? `Downloading AI component (${dl?.progress ?? 0}%)`
            : allInstalled
            ? "All optional AI components are installed locally"
            : "Optional AI models available — click to inspect sizes and download with permission"
        }
        className={`ui-chip h-7 transition-colors ${
          isDownloading
            ? "border-cyan-400/70 bg-cyan-500/20 text-cyan-200 animate-pulse"
            : allInstalled
            ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20"
            : "border-amber-400/60 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
        }`}
      >
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            isDownloading
              ? "bg-cyan-300"
              : allInstalled
              ? "bg-emerald-400"
              : "bg-amber-400"
          }`}
        />
        {isDownloading
          ? `Downloading ${dl?.progress ?? 0}%`
          : allInstalled
          ? `AI Models (${installedCount}/${totalCount})`
          : `AI Models (${installedCount}/${totalCount})`}
      </button>

      {/* Non-intrusive first-launch notice rendered in document.body portal (never trapped by header backdrop-blur) */}
      {showMissingBanner &&
        typeof document !== "undefined" &&
        createPortal(
          <div className="fixed right-4 bottom-4 left-4 z-[9990] rounded-2xl border border-amber-500/40 bg-zinc-950/95 p-4 shadow-2xl backdrop-blur sm:left-auto sm:max-w-sm">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-xs font-extrabold text-amber-300">
                  Optional AI Models Available
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-zinc-300">
                  {catalog?.missing_count} optional AI component
                  {catalog?.missing_count === 1 ? " is" : "s are"} not downloaded yet.
                  Nothing downloads automatically — you decide when to use your data.
                </p>
              </div>
              <button
                type="button"
                onClick={dismissBanner}
                className="rounded-md px-1.5 py-0.5 text-xs text-zinc-400 hover:bg-zinc-800 hover:text-white"
                aria-label="Dismiss"
              >
                ✕
              </button>
            </div>
            <div className="mt-3 flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  dismissBanner();
                  setModalOpen(true);
                }}
                className="rounded-lg bg-amber-500 px-3 py-1.5 text-[11px] font-bold text-zinc-950 transition hover:bg-amber-400"
              >
                View Downloads
              </button>
              <button
                type="button"
                onClick={dismissBanner}
                className="rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-[11px] font-semibold text-zinc-300 transition hover:bg-zinc-800"
              >
                Skip for Now
              </button>
            </div>
          </div>,
          document.body
        )}

      {modalOpen &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            role="dialog"
            aria-modal="true"
            aria-label="AI Engine and Optional Downloads"
            className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/75 p-3 sm:p-4 backdrop-blur-sm"
            onClick={() => setModalOpen(false)}
          >
          <div
            className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-950 text-zinc-100 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Sticky Modal Header */}
            <div className="flex shrink-0 items-start justify-between gap-3 border-b border-zinc-800 px-4 py-3.5 sm:px-5 sm:py-4">
              <div className="min-w-0">
                <h2 className="text-base font-bold tracking-tight text-white">
                  AI Engine &amp; Optional Downloads
                </h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Manual permission required — nothing downloads automatically in the background.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                aria-label="Close AI Engine downloads dialog"
                className="ui-icon-btn shrink-0 border border-zinc-800 bg-zinc-900"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Single Smooth Scrollable Body */}
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3.5 sm:px-5 sm:py-4">
              {/* Data-Safety Info Bar */}
              <div className="rounded-xl border border-cyan-500/25 bg-cyan-500/10 px-3.5 py-2.5 text-[11px] leading-relaxed text-cyan-200">
                Video editing, timeline cutting, Sinhala fonts, manual lyrics, FFmpeg export, and
                Photo Editor all work offline without these optional AI packs.
              </div>

              {/* Active Download Progress Banner */}
              {dl && (dl.active || dl.status === "error" || dl.status === "cancelled" || dl.status === "completed") && dl.component_id && (
                <div
                  className={`rounded-xl border p-3 ${
                    dl.status === "error"
                      ? "border-rose-500/40 bg-rose-500/10"
                      : dl.status === "completed"
                      ? "border-emerald-500/40 bg-emerald-500/10"
                      : dl.status === "cancelled"
                      ? "border-zinc-700 bg-zinc-950"
                      : "border-cyan-500/40 bg-cyan-500/10"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 text-xs font-bold">
                    <span className="truncate text-white">{dl.step || "Download Status"}</span>
                    <div className="flex shrink-0 items-center gap-2">
                      <span className="font-mono text-cyan-300">{dl.progress}%</span>
                      {dl.active && (
                        <button
                          type="button"
                          onClick={handleCancelDownload}
                          className="rounded-md border border-rose-500/50 bg-rose-500/20 px-2 py-0.5 text-[10px] font-bold text-rose-200 hover:bg-rose-500/35"
                        >
                          Cancel
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-zinc-800">
                    <div
                      className={`h-full transition-all duration-300 ${
                        dl.status === "error"
                          ? "bg-rose-500"
                          : dl.status === "completed"
                          ? "bg-emerald-500"
                          : "bg-cyan-400"
                      }`}
                      style={{ width: `${Math.max(2, dl.progress)}%` }}
                    />
                  </div>
                  <div className="mt-1.5 text-[11px] text-zinc-300">{dl.message}</div>
                  {dl.error && (
                    <div className="mt-1 text-[11px] font-medium text-rose-300">{dl.error}</div>
                  )}
                </div>
              )}

              {actionError && (
                <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
                  {actionError}
                </div>
              )}

              {/* Components List */}
              {!catalog ? (
                <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-6 text-center text-xs text-zinc-400">
                  Loading available AI components...
                </div>
              ) : (
                <div className="space-y-3">
                  {catalog.components.map((item) => {
                    const isThisDownloading = isDownloading && dl?.component_id === item.id;
                    const missingDeps = item.requires.filter(
                      (depId) => !catalog?.components.find((c) => c.id === depId)?.installed
                    );
                    const isConfirming = confirmingId === item.id;
                    const sizeLabel = getEffectiveSizeLabel(item);

                    return (
                      <div
                        key={item.id}
                        className="rounded-xl border border-zinc-800 bg-zinc-900/55 p-3.5"
                      >
                        <div className="flex flex-col gap-2.5 sm:flex-row sm:items-start sm:justify-between">
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <h3 className="text-xs font-extrabold text-white">{item.name}</h3>
                              {item.installed ? (
                                <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-emerald-300">
                                  Installed
                                </span>
                              ) : (
                                <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-bold text-amber-200">
                                  Not Downloaded · {sizeLabel}
                                </span>
                              )}
                            </div>
                            <p className="mt-1 text-[11px] leading-relaxed text-zinc-400">
                              {item.description}
                            </p>
                            {item.installed_detail && (
                              <div className="mt-1 text-[11px] font-semibold text-emerald-300/90">
                                {item.installed_detail}
                              </div>
                            )}
                          </div>

                          {!item.installed && !isConfirming && (
                            <button
                              type="button"
                              disabled={isDownloading || missingDeps.length > 0}
                              onClick={() => {
                                setActionError(null);
                                setConfirmingId(item.id);
                              }}
                              className="ui-btn-primary h-8 w-full shrink-0 px-3 text-[11px] sm:h-7 sm:w-auto"
                            >
                              {isThisDownloading ? "Downloading..." : `Download (${sizeLabel})`}
                            </button>
                          )}
                        </div>

                        {/* Variant selector for PyTorch AI Engine (GPU CUDA vs Data-Saver CPU) */}
                        {!item.installed && item.variants.length > 0 && (
                          <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                            {item.variants.map((v) => {
                              const active = selectedVariant === v.id;
                              return (
                                <button
                                  key={v.id}
                                  type="button"
                                  disabled={!v.available || isDownloading}
                                  onClick={() => setSelectedVariant(v.id)}
                                  className={`rounded-lg border p-2.5 text-left transition ${
                                    active
                                      ? "border-cyan-400/70 bg-cyan-500/15 text-white"
                                      : "border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700"
                                  } disabled:cursor-not-allowed disabled:opacity-40`}
                                >
                                  <div className="flex items-center justify-between gap-2 text-[11px] font-bold">
                                    <span className="truncate">{v.label}</span>
                                    <span className="shrink-0 font-mono text-amber-300">{v.size_label}</span>
                                  </div>
                                  <div className="mt-1 text-[10px] leading-snug text-zinc-400">{v.note}</div>
                                </button>
                              );
                            })}
                          </div>
                        )}

                        {/* Dependency hint */}
                        {!item.installed && missingDeps.length > 0 && (
                          <div className="mt-2 text-[10px] font-medium text-amber-300/90">
                            Download the AI Compute Engine above first to enable this model.
                          </div>
                        )}

                        {/* Explicit User Permission Prompt before starting download */}
                        {isConfirming && !item.installed && (
                          <div className="mt-3 rounded-xl border border-amber-500/50 bg-amber-500/10 p-3">
                            <div className="text-xs font-extrabold text-amber-200">
                              Permission Required Before Download
                            </div>
                            <p className="mt-1 text-[11px] leading-relaxed text-zinc-200">
                              This will download <strong className="text-white">{sizeLabel}</strong>{" "}
                              using your internet connection. Once downloaded, it is saved locally for
                              offline use. Do you want to allow this download now?
                            </p>
                            <div className="mt-2.5 flex flex-wrap items-center gap-2">
                              <button
                                type="button"
                                onClick={() => handleConfirmDownload(item)}
                                className="ui-btn h-7 bg-emerald-500 px-3 text-[11px] font-bold text-zinc-950 hover:bg-emerald-400"
                              >
                                Allow &amp; Download ({sizeLabel})
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmingId(null)}
                                className="ui-btn-secondary h-7 px-3 text-[11px]"
                              >
                                Cancel
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </div>,
          document.body
        )}
    </>
  );
}
