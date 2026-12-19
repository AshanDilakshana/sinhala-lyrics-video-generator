"use client";

import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export type PreviewWindowMode = "docked" | "floating" | "popout";

export interface FloatingRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface ExternalWindowOptions {
  preferSecondaryDisplay?: boolean;
}

interface ScreenDetailLike {
  availLeft: number;
  availTop: number;
  availWidth: number;
  availHeight: number;
  isPrimary?: boolean;
  label?: string;
}

/**
 * Open a real external OS browser window positioned either on the secondary monitor
 * (when `preferSecondaryDisplay` is true and a 2nd display is detected) or centered neatly.
 */
export async function openExternalPreviewWindow(
  opts: ExternalWindowOptions = {}
): Promise<{ win: Window | null; placedOnSecondary: boolean; screenLabel: string }> {
  if (typeof window === "undefined") {
    return { win: null, placedOnSecondary: false, screenLabel: "Primary Display" };
  }

  let width = Math.min(560, Math.max(400, Math.round(window.screen.availWidth * 0.34)));
  let height = Math.min(960, Math.max(660, Math.round(window.screen.availHeight * 0.88)));
  let left = Math.max(40, Math.round((window.screen.availWidth - width) / 2));
  let top = Math.max(24, Math.round((window.screen.availHeight - height) / 2));
  let placedOnSecondary = false;
  let screenLabel = "External Window";

  // Check extended desktop synchronously BEFORE window.open so user gesture is preserved!
  const screenAny = window.screen as unknown as {
    availLeft?: number;
    availTop?: number;
    isExtended?: boolean;
  };
  if (opts.preferSecondaryDisplay && screenAny.isExtended) {
    const baseLeft = typeof screenAny.availLeft === "number" ? screenAny.availLeft : 0;
    const baseTop = typeof screenAny.availTop === "number" ? screenAny.availTop : 0;
    height = Math.max(680, Math.round(window.screen.availHeight * 0.92));
    width = Math.max(460, Math.round((height - 64) * (9 / 16)) + 64);
    left = baseLeft + window.screen.availWidth + 80;
    top = baseTop + 30;
    placedOnSecondary = true;
    screenLabel = "Secondary Display";
  }

  const features = [
    `width=${width}`,
    `height=${height}`,
    `left=${left}`,
    `top=${top}`,
    "resizable=yes",
    "scrollbars=no",
    "menubar=no",
    "toolbar=no",
    "location=no",
    "status=no",
  ].join(",");

  // MUST call window.open synchronously on the click handler (before any await) so browsers never block it
  const popup = window.open("", "TikTokStudioPro_LivePreview", features);
  if (!popup) {
    return { win: null, placedOnSecondary: false, screenLabel };
  }

  // Initialize Standards Mode document with studio origin <base> so all relative CSS/fonts/API URLs work
  try {
    const baseHref = `${window.location.origin}/`;
    popup.document.open();
    popup.document.write(
      `<!DOCTYPE html><html lang="en" class="dark"><head><meta charset="utf-8"><base href="${baseHref}"><title>TikTok Studio Pro — Live Preview Monitor</title></head><body class="bg-zinc-950 text-zinc-100 antialiased" style="margin:0;padding:0;height:100%;overflow:hidden;background:#050507;"></body></html>`
    );
    popup.document.close();
  } catch {
    // Ignore if popup already initialized
  }

  // Optionally refine position onto Secondary Display via Multi-Screen API after popup is safely open
  if (opts.preferSecondaryDisplay) {
    const winAny = window as unknown as {
      getScreenDetails?: () => Promise<{ screens: ScreenDetailLike[]; currentScreen?: ScreenDetailLike }>;
    };
    if (typeof winAny.getScreenDetails === "function") {
      try {
        const details = await winAny.getScreenDetails();
        if (details && Array.isArray(details.screens) && details.screens.length > 1) {
          const detectedSecondary =
            details.screens.find((s) => s !== details.currentScreen && !s.isPrimary) ||
            details.screens.find((s) => s !== details.currentScreen) ||
            null;
          if (detectedSecondary && !popup.closed) {
            height = Math.max(680, Math.round(detectedSecondary.availHeight * 0.94));
            width = Math.min(
              Math.round(detectedSecondary.availWidth * 0.9),
              Math.max(460, Math.round((height - 64) * (9 / 16)) + 64)
            );
            left = Math.round(
              detectedSecondary.availLeft + (detectedSecondary.availWidth - width) / 2
            );
            top = Math.round(
              detectedSecondary.availTop + (detectedSecondary.availHeight - height) / 2
            );
            placedOnSecondary = true;
            screenLabel = detectedSecondary.label || "Secondary Display";
          }
        }
      } catch {
        // Permission denied or unsupported — keep current popup position
      }
    }
  }

  try {
    if (!popup.closed) {
      popup.moveTo(left, top);
      popup.resizeTo(width, height);
      popup.focus();
    }
  } catch {
    // Ignore cross-screen move restrictions
  }

  return { win: popup, placedOnSecondary, screenLabel };
}

interface ExternalPreviewPortalProps {
  popoutWindow: Window | null;
  title?: string;
  screenLabel?: string;
  isPlaying: boolean;
  timecodeText: string;
  showSafeZone: boolean;
  onTogglePlay: () => void;
  onToggleSafeZone: () => void;
  onDockBack: () => void;
  onWindowResized: () => void;
  children: React.ReactNode;
}

/**
 * Mounts the live React preview inside an external OS window using `createPortal`,
 * cloning all Tailwind CSS & dynamically injected Sinhala `@font-face` rules live.
 */
export function ExternalPreviewPortal({
  popoutWindow,
  title = "TikTok Studio Pro — Live Preview Monitor",
  screenLabel = "External Window",
  isPlaying,
  timecodeText,
  showSafeZone,
  onTogglePlay,
  onToggleSafeZone,
  onDockBack,
  onWindowResized,
  children,
}: ExternalPreviewPortalProps) {
  const [mountNode, setMountNode] = useState<HTMLElement | null>(null);
  const [isPopupFullscreen, setIsPopupFullscreen] = useState(false);

  // Keep latest callbacks in refs so the popup portal effect only runs once per popoutWindow
  const onDockBackRef = useRef(onDockBack);
  const onTogglePlayRef = useRef(onTogglePlay);
  const onWindowResizedRef = useRef(onWindowResized);
  onDockBackRef.current = onDockBack;
  onTogglePlayRef.current = onTogglePlay;
  onWindowResizedRef.current = onWindowResized;

  useEffect(() => {
    if (!popoutWindow || popoutWindow.closed) {
      setMountNode(null);
      return;
    }

    const doc = popoutWindow.document;
    doc.title = title;
    doc.documentElement.className = document.documentElement.className || "dark";
    doc.documentElement.style.height = "100%";
    doc.documentElement.style.backgroundColor = "#050507";
    doc.body.style.margin = "0";
    doc.body.style.padding = "0";
    doc.body.style.height = "100%";
    doc.body.style.overflow = "hidden";
    doc.body.style.backgroundColor = "#050507";
    doc.body.style.color = "#f4f4f5";
    doc.body.className = document.body.className || "bg-zinc-950 text-zinc-100 antialiased";

    let syncTimer: number | null = null;
    const syncStyles = () => {
      if (popoutWindow.closed) return;
      const oldClones = doc.head.querySelectorAll("[data-tk-cloned-style='1']");
      oldClones.forEach((n) => n.remove());

      document.head.querySelectorAll('link[rel="stylesheet"], style').forEach((node) => {
        if (node.tagName === "LINK") {
          const srcLink = node as HTMLLinkElement;
          if (!srcLink.href) return;
          const linkEl = doc.createElement("link");
          linkEl.rel = "stylesheet";
          linkEl.href = srcLink.href; // Absolute URL so about:blank loads CSS reliably
          linkEl.setAttribute("data-tk-cloned-style", "1");
          doc.head.appendChild(linkEl);
        } else {
          const styleEl = doc.createElement("style");
          styleEl.textContent = node.textContent;
          styleEl.setAttribute("data-tk-cloned-style", "1");
          doc.head.appendChild(styleEl);
        }
      });
    };

    syncStyles();

    // Watch main document.head so newly loaded Sinhala fonts appear on 2nd display (debounced)
    const headObserver = new MutationObserver(() => {
      if (syncTimer) window.clearTimeout(syncTimer);
      syncTimer = window.setTimeout(syncStyles, 80);
    });
    headObserver.observe(document.head, { childList: true, subtree: true, characterData: true });

    let container = doc.getElementById("tk-preview-portal-root");
    if (!container) {
      container = doc.createElement("div");
      container.id = "tk-preview-portal-root";
      container.style.width = "100%";
      container.style.height = "100%";
      container.style.display = "flex";
      container.style.flexDirection = "column";
      doc.body.innerHTML = "";
      doc.body.appendChild(container);
    }
    setMountNode(container);

    const handleResize = () => {
      onWindowResizedRef.current();
    };
    const handleFsChange = () => {
      setIsPopupFullscreen(Boolean(doc.fullscreenElement));
      window.setTimeout(() => onWindowResizedRef.current(), 60);
    };
    const handleBeforeUnload = () => {
      onDockBackRef.current();
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.code === "Space") {
        e.preventDefault();
        onTogglePlayRef.current();
      } else if (e.key === "f" || e.key === "F") {
        e.preventDefault();
        if (doc.fullscreenElement) {
          doc.exitFullscreen?.().catch(() => {});
        } else {
          doc.documentElement.requestFullscreen?.().catch(() => {});
        }
      }
    };

    popoutWindow.addEventListener("resize", handleResize);
    popoutWindow.addEventListener("beforeunload", handleBeforeUnload);
    doc.addEventListener("fullscreenchange", handleFsChange);
    popoutWindow.addEventListener("keydown", handleKeyDown);

    const closeCheckTimer = window.setInterval(() => {
      if (popoutWindow.closed) {
        window.clearInterval(closeCheckTimer);
        onDockBackRef.current();
      }
    }, 600);

    const initTimer = window.setTimeout(() => onWindowResizedRef.current(), 160);

    return () => {
      if (syncTimer) window.clearTimeout(syncTimer);
      window.clearTimeout(initTimer);
      window.clearInterval(closeCheckTimer);
      headObserver.disconnect();
      try {
        popoutWindow.removeEventListener("resize", handleResize);
        popoutWindow.removeEventListener("beforeunload", handleBeforeUnload);
        doc.removeEventListener("fullscreenchange", handleFsChange);
        popoutWindow.removeEventListener("keydown", handleKeyDown);
      } catch {
        // Window already closed
      }
    };
  }, [popoutWindow, title]);

  if (!mountNode || !popoutWindow || popoutWindow.closed) return null;

  const toggleExternalFullscreen = () => {
    const doc = popoutWindow.document;
    if (doc.fullscreenElement) {
      doc.exitFullscreen?.().catch(() => {});
    } else {
      doc.documentElement.requestFullscreen?.().catch(() => {});
    }
  };

  return createPortal(
    <div className="flex h-full w-full flex-col bg-zinc-950 text-zinc-100 select-none">
      {/* Compact Top Control Bar inside External / Secondary Display Window */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 bg-zinc-900/90 px-3 py-1.5 text-xs">
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
          <span className="font-bold tracking-tight text-white">Live Monitor</span>
          <span className="rounded-md border border-cyan-500/35 bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-200">
            {screenLabel}
          </span>
          <span className="tabular-timecode rounded-md border border-zinc-800 bg-zinc-950 px-2 py-0.5 font-mono text-[11px] font-semibold text-amber-300">
            {timecodeText}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onTogglePlay}
            className="inline-flex h-7 items-center rounded-lg bg-amber-400 px-2.5 text-[11px] font-bold text-zinc-950 transition-colors hover:bg-amber-300"
          >
            {isPlaying ? "Pause" : "Play"}
          </button>
          <button
            type="button"
            onClick={onToggleSafeZone}
            className={`inline-flex h-7 items-center rounded-lg border px-2.5 text-[11px] font-semibold transition-colors ${
              showSafeZone
                ? "border-sky-400/50 bg-sky-400/15 text-sky-200"
                : "border-zinc-700/80 bg-zinc-900 text-zinc-300 hover:bg-zinc-800 hover:text-white"
            }`}
          >
            Safe Zone
          </button>
          <button
            type="button"
            onClick={toggleExternalFullscreen}
            title="Toggle Fullscreen on this display (Shortcut: F)"
            className="inline-flex h-7 items-center rounded-lg border border-amber-400/45 bg-amber-400/15 px-2.5 text-[11px] font-semibold text-amber-300 transition-colors hover:bg-amber-400/25"
          >
            {isPopupFullscreen ? "Exit Fullscreen" : "Fullscreen"}
          </button>
          <button
            type="button"
            onClick={onDockBack}
            className="inline-flex h-7 items-center rounded-lg border border-zinc-700/80 bg-zinc-900 px-2.5 text-[11px] font-semibold text-zinc-200 transition-colors hover:border-rose-400/60 hover:text-rose-200"
          >
            Dock Back
          </button>
        </div>
      </div>

      {/* Full-Height Auto-Fitting Preview Stage */}
      <div className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden bg-black p-3">
        {children}
      </div>
    </div>,
    mountNode
  );
}

interface FloatingPreviewWindowProps {
  rect: FloatingRect;
  onChangeRect: (next: FloatingRect) => void;
  isPlaying: boolean;
  timecodeText: string;
  onTogglePlay: () => void;
  onSendToSecondaryDisplay: () => void;
  onDockBack: () => void;
  children: React.ReactNode;
}

/**
 * Draggable & freely resizable in-app floating preview monitor window.
 */
export function FloatingPreviewWindow({
  rect,
  onChangeRect,
  isPlaying,
  timecodeText,
  onTogglePlay,
  onSendToSecondaryDisplay,
  onDockBack,
  children,
}: FloatingPreviewWindowProps) {
  const dragRef = useRef<{
    mode: "move" | "resize-se" | "resize-sw" | "resize-e" | "resize-s";
    startX: number;
    startY: number;
    orig: FloatingRect;
  } | null>(null);

  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      const d = dragRef.current;
      if (!d) return;
      const dx = e.clientX - d.startX;
      const dy = e.clientY - d.startY;
      const maxW = Math.max(320, window.innerWidth - 24);
      const maxH = Math.max(420, window.innerHeight - 24);

      if (d.mode === "move") {
        const nextX = Math.max(8, Math.min(window.innerWidth - 140, d.orig.x + dx));
        const nextY = Math.max(8, Math.min(window.innerHeight - 80, d.orig.y + dy));
        onChangeRect({ ...d.orig, x: nextX, y: nextY });
      } else if (d.mode === "resize-se") {
        const nextW = Math.max(260, Math.min(maxW, d.orig.width + dx));
        const nextH = Math.max(380, Math.min(maxH, d.orig.height + dy));
        onChangeRect({ ...d.orig, width: nextW, height: nextH });
      } else if (d.mode === "resize-sw") {
        const nextW = Math.max(260, Math.min(maxW, d.orig.width - dx));
        const nextX = d.orig.x + (d.orig.width - nextW);
        const nextH = Math.max(380, Math.min(maxH, d.orig.height + dy));
        onChangeRect({ ...d.orig, x: Math.max(8, nextX), width: nextW, height: nextH });
      } else if (d.mode === "resize-e") {
        const nextW = Math.max(260, Math.min(maxW, d.orig.width + dx));
        onChangeRect({ ...d.orig, width: nextW });
      } else if (d.mode === "resize-s") {
        const nextH = Math.max(380, Math.min(maxH, d.orig.height + dy));
        onChangeRect({ ...d.orig, height: nextH });
      }
    };

    const onUp = () => {
      dragRef.current = null;
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, [onChangeRect]);

  const startDrag = (
    mode: "move" | "resize-se" | "resize-sw" | "resize-e" | "resize-s",
    e: React.PointerEvent
  ) => {
    e.preventDefault();
    e.stopPropagation();
    dragRef.current = {
      mode,
      startX: e.clientX,
      startY: e.clientY,
      orig: { ...rect },
    };
  };

  const [viewport, setViewport] = useState<{ w: number; h: number }>(() =>
    typeof window !== "undefined"
      ? { w: window.innerWidth, h: window.innerHeight }
      : { w: 1280, h: 800 }
  );

  useEffect(() => {
    const onResize = () => {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      setViewport({ w: vw, h: vh });
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const safeW = Math.max(240, Math.min(rect.width, Math.max(240, viewport.w - 16)));
  const safeH = Math.max(320, Math.min(rect.height, Math.max(320, viewport.h - 16)));
  const safeX = Math.max(8, Math.min(rect.x, Math.max(8, viewport.w - safeW - 8)));
  const safeY = Math.max(8, Math.min(rect.y, Math.max(8, viewport.h - safeH - 8)));

  return (
    <div
      className="fixed z-[95] flex flex-col overflow-hidden rounded-2xl border border-amber-400/50 bg-zinc-950/98 shadow-[0_24px_70px_rgba(0,0,0,0.85)] backdrop-blur-md"
      style={{
        left: `${safeX}px`,
        top: `${safeY}px`,
        width: `${safeW}px`,
        height: `${safeH}px`,
      }}
    >
      {/* Draggable Floating Header */}
      <div
        onPointerDown={(e) => startDrag("move", e)}
        className="flex shrink-0 cursor-move items-center justify-between gap-2 border-b border-zinc-800 bg-zinc-900/95 px-3 py-1.5 text-xs select-none"
      >
        <div className="flex items-center gap-2 min-w-0">
          <span className="h-2 w-2 shrink-0 rounded-full bg-amber-400" />
          <span className="truncate font-extrabold text-white">Floating Preview</span>
          <span className="rounded bg-zinc-950 px-1.5 py-0.5 font-mono text-[10px] font-bold text-amber-300">
            {timecodeText}
          </span>
        </div>
        <div
          className="flex items-center gap-1"
          onPointerDown={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            onClick={onTogglePlay}
            className="inline-flex h-7 items-center rounded-lg bg-amber-400 px-2.5 text-[11px] font-bold text-zinc-950 transition-colors hover:bg-amber-300"
          >
            {isPlaying ? "Pause" : "Play"}
          </button>
          <button
            type="button"
            onClick={onSendToSecondaryDisplay}
            title="Move preview to a real external window / 2nd display"
            className="inline-flex h-7 items-center rounded-lg border border-cyan-400/45 bg-cyan-500/15 px-2.5 text-[11px] font-semibold text-cyan-200 transition-colors hover:bg-cyan-500/25"
          >
            2nd Display
          </button>
          <button
            type="button"
            onClick={onDockBack}
            className="inline-flex h-7 items-center rounded-lg border border-zinc-700/80 bg-zinc-900 px-2.5 text-[11px] font-semibold text-zinc-200 transition-colors hover:border-rose-400/60 hover:text-rose-200"
          >
            Dock
          </button>
        </div>
      </div>

      {/* Live Preview Canvas / Video Container */}
      <div className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden bg-black p-2.5">
        {children}
      </div>

      {/* Bottom Resize Hint + Drag Handles */}
      <div
        onPointerDown={(e) => startDrag("resize-s", e)}
        title="Drag vertically to resize"
        className="flex h-3 shrink-0 cursor-ns-resize items-center justify-center border-t border-zinc-800/80 bg-zinc-900/90 text-[9px] text-zinc-500 select-none"
      >
        Drag edges or corners to resize ({Math.round(rect.width)}×{Math.round(rect.height)})
      </div>

      {/* Right Edge Handle */}
      <div
        onPointerDown={(e) => startDrag("resize-e", e)}
        className="absolute top-8 right-0 bottom-4 w-2 cursor-ew-resize"
      />
      {/* Bottom-Right Corner Resize Handle */}
      <div
        onPointerDown={(e) => startDrag("resize-se", e)}
        title="Drag corner to resize preview freely"
        className="absolute right-0 bottom-0 z-20 flex h-5 w-5 cursor-nwse-resize items-end justify-end p-1 text-amber-400/80 hover:text-amber-300"
      >
        <svg viewBox="0 0 12 12" className="h-3 w-3 fill-current">
          <path d="M10 2L2 10h2l6-6V2zm0 4L6 10h2l2-2V6z" />
        </svg>
      </div>
      {/* Bottom-Left Corner Resize Handle */}
      <div
        onPointerDown={(e) => startDrag("resize-sw", e)}
        className="absolute left-0 bottom-0 z-20 h-4 w-4 cursor-nesw-resize"
      />
    </div>
  );
}
