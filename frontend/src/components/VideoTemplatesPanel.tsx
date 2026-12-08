"use client";

import React, { useEffect, useState } from "react";
import { ArrowUpDown, Check, ImagePlus, LayoutGrid, RotateCcw, Sparkles, Sun, X } from "lucide-react";
import type { DualPhotoFilterPreset } from "./DualPhotoOverlayCanvas";

export type { DualPhotoFilterPreset };

export type VideoFrameLayout =
  | "rounded_square_card"
  | "rounded_portrait_card"
  | "fullscreen_vertical"
  | "polaroid_cinema"
  | "neon_glow_frame"
  | "cinema_widescreen"
  | "dual_photo_overlay";

export type TemplateColorGrade =
  | "golden_sunset"
  | "moody_cinema"
  | "dreamy_pastel"
  | "black_and_white"
  | "original";

export type TemplateStylePreset =
  | "rw_aesthetic_sinhala"
  | "soft_line_fade"
  | "tiktok_yellow"
  | "capcut_white_pop"
  | "neon_cyan";

export type TemplateLyricTransition =
  | "auto"
  | "word_fade"
  | "word_highlight"
  | "word_pop"
  | "soft_fade"
  | "pop_scale"
  | "slide_up"
  | "instant";

export interface VideoTemplatePreset {
  id: string;
  name: string;
  badge: string;
  subtitle: string;
  frameLayout: VideoFrameLayout;
  cornerRadius: number;
  colorGrade: TemplateColorGrade;
  stylePreset: TemplateStylePreset;
  lyricTransition: TemplateLyricTransition;
  brightness: number;
  contrast: number;
  saturation: number;
  vignette: boolean;
  textPosYPercent: number;
}

export const VIDEO_TEMPLATES: VideoTemplatePreset[] = [
  {
    id: "classic_black_card",
    name: "Classic Black Card",
    badge: "Classic",
    subtitle: "Signature 1:1 rounded frame on deep black with golden sunset aesthetic.",
    frameLayout: "rounded_square_card",
    cornerRadius: 48,
    colorGrade: "golden_sunset",
    stylePreset: "rw_aesthetic_sinhala",
    lyricTransition: "word_fade",
    brightness: -0.3,
    contrast: 1.0,
    saturation: 1.0,
    vignette: false,
    textPosYPercent: 50,
  },
  {
    id: "polaroid_film",
    name: "Polaroid Film",
    badge: "New",
    subtitle: "Vintage ivory Polaroid photo mat with classic bottom chin & soft cinema look.",
    frameLayout: "polaroid_cinema",
    cornerRadius: 8,
    colorGrade: "moody_cinema",
    stylePreset: "soft_line_fade",
    lyricTransition: "soft_fade",
    brightness: -0.12,
    contrast: 1.08,
    saturation: 0.94,
    vignette: true,
    textPosYPercent: 52,
  },
  {
    id: "neon_glow_frame",
    name: "Neon Glow Frame",
    badge: "New",
    subtitle: "Tall 4:5 portrait frame with dual Cyan–Rose glowing neon halo border.",
    frameLayout: "neon_glow_frame",
    cornerRadius: 48,
    colorGrade: "moody_cinema",
    stylePreset: "neon_cyan",
    lyricTransition: "word_highlight",
    brightness: -0.22,
    contrast: 1.12,
    saturation: 1.14,
    vignette: true,
    textPosYPercent: 52,
  },
  {
    id: "cinema_widescreen",
    name: "Cinema Letterbox",
    badge: "New",
    subtitle: "Anamorphic widescreen frame with champagne-gold cinema hairline bars.",
    frameLayout: "cinema_widescreen",
    cornerRadius: 0,
    colorGrade: "moody_cinema",
    stylePreset: "rw_aesthetic_sinhala",
    lyricTransition: "word_fade",
    brightness: -0.18,
    contrast: 1.14,
    saturation: 1.05,
    vignette: true,
    textPosYPercent: 50,
  },
  {
    id: "dual_photo_overlay",
    name: "Dual Photo Cutout",
    badge: "New",
    subtitle: "Top & Bottom photos frame a ripped-paper transparent center window for video.",
    frameLayout: "dual_photo_overlay",
    cornerRadius: 0,
    colorGrade: "moody_cinema",
    stylePreset: "rw_aesthetic_sinhala",
    lyricTransition: "word_fade",
    brightness: -0.15,
    contrast: 1.06,
    saturation: 1.06,
    vignette: false,
    textPosYPercent: 50,
  },
  {
    id: "soft_portrait_card",
    name: "Soft Portrait 4:5",
    badge: "Editorial",
    subtitle: "Tall rounded vertical portrait frame with dreamy pastel tones.",
    frameLayout: "rounded_portrait_card",
    cornerRadius: 44,
    colorGrade: "dreamy_pastel",
    stylePreset: "soft_line_fade",
    lyricTransition: "word_fade",
    brightness: -0.16,
    contrast: 1.04,
    saturation: 1.08,
    vignette: false,
    textPosYPercent: 52,
  },
  {
    id: "fullscreen_vertical",
    name: "Fullscreen 9:16",
    badge: "Full",
    subtitle: "Edge-to-edge full vertical video with high-contrast pop captions.",
    frameLayout: "fullscreen_vertical",
    cornerRadius: 0,
    colorGrade: "original",
    stylePreset: "capcut_white_pop",
    lyricTransition: "pop_scale",
    brightness: -0.12,
    contrast: 1.05,
    saturation: 1.05,
    vignette: true,
    textPosYPercent: 58,
  },
];

function TemplateMiniPreview({ layout }: { layout: VideoFrameLayout }) {
  if (layout === "polaroid_cinema") {
    return (
      <div className="relative flex aspect-[9/16] w-full items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-[#0B0B0E] p-1.5">
        <div className="flex w-[86%] flex-col items-center rounded-[5px] border border-[#D6D1C6] bg-[#F4F1EA] px-1.5 pt-1.5 pb-4 shadow-md">
          <div className="relative flex aspect-square w-full items-center justify-center overflow-hidden rounded-[2px] bg-gradient-to-br from-amber-500/80 via-stone-700 to-zinc-900">
            <span className="rounded bg-black/55 px-1.5 py-0.5 text-[7px] font-semibold text-white">
              Lyrics
            </span>
          </div>
        </div>
      </div>
    );
  }

  if (layout === "neon_glow_frame") {
    return (
      <div className="relative flex aspect-[9/16] w-full items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-black p-1.5">
        <div
          className="relative flex aspect-[4/5] w-[82%] items-center justify-center overflow-hidden rounded-lg bg-gradient-to-br from-cyan-500/55 via-slate-800 to-rose-500/55"
          style={{
            boxShadow:
              "0 0 12px rgba(34,211,238,0.65), 0 0 18px rgba(244,63,94,0.45), inset 0 0 0 1.5px rgba(165,243,252,0.9)",
          }}
        >
          <span className="rounded bg-black/55 px-1.5 py-0.5 text-[7px] font-semibold text-cyan-200">
            Lyrics
          </span>
        </div>
      </div>
    );
  }

  if (layout === "cinema_widescreen") {
    return (
      <div className="relative flex aspect-[9/16] w-full items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-black">
        <div className="relative flex aspect-[1080/660] w-full items-center justify-center border-y border-amber-400/70 bg-gradient-to-r from-zinc-800 via-amber-700/60 to-zinc-900">
          <span className="rounded bg-black/55 px-1.5 py-0.5 text-[7px] font-semibold text-white">
            Lyrics
          </span>
        </div>
      </div>
    );
  }

  if (layout === "dual_photo_overlay") {
    return (
      <div className="relative flex aspect-[9/16] w-full flex-col justify-between overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950">
        {/* Top Photo torn cutout */}
        <div className="relative h-[32%] w-full overflow-hidden bg-gradient-to-br from-rose-500/80 via-amber-400/65 to-zinc-800">
          <span className="absolute top-1.5 left-1.5 rounded bg-black/55 px-1 py-0.5 text-[6px] font-bold uppercase text-white">
            Photo 1
          </span>
          <svg
            viewBox="0 0 100 16"
            preserveAspectRatio="none"
            className="absolute bottom-0 left-0 h-2.5 w-full text-zinc-950"
          >
            <path
              d="M0,16 L0,6 L14,10 L29,4 L46,11 L62,5 L79,9 L100,4 L100,16 Z"
              fill="currentColor"
            />
          </svg>
        </div>
        {/* Center Video cutout */}
        <div className="relative flex flex-1 items-center justify-center bg-gradient-to-r from-slate-900 via-cyan-950/75 to-slate-900">
          <span className="rounded bg-black/65 px-1.5 py-0.5 text-[7px] font-semibold text-amber-200 ring-1 ring-white/10">
            Video + Lyrics
          </span>
        </div>
        {/* Bottom Photo torn cutout */}
        <div className="relative h-[32%] w-full overflow-hidden bg-gradient-to-tr from-indigo-600/80 via-purple-500/65 to-zinc-800">
          <svg
            viewBox="0 0 100 16"
            preserveAspectRatio="none"
            className="absolute top-0 left-0 h-2.5 w-full text-zinc-950"
          >
            <path
              d="M0,0 L100,0 L100,9 L84,4 L68,11 L50,5 L32,12 L15,6 L0,10 Z"
              fill="currentColor"
            />
          </svg>
          <span className="absolute right-1.5 bottom-1.5 rounded bg-black/55 px-1 py-0.5 text-[6px] font-bold uppercase text-white">
            Photo 2
          </span>
        </div>
      </div>
    );
  }

  if (layout === "rounded_portrait_card") {
    return (
      <div className="relative flex aspect-[9/16] w-full items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-black p-1.5">
        <div className="relative flex aspect-[4/5] w-[84%] items-center justify-center overflow-hidden rounded-lg bg-gradient-to-br from-violet-500/65 via-rose-500/45 to-zinc-900">
          <span className="rounded bg-black/55 px-1.5 py-0.5 text-[7px] font-semibold text-white">
            Lyrics
          </span>
        </div>
      </div>
    );
  }

  if (layout === "fullscreen_vertical") {
    return (
      <div className="relative flex aspect-[9/16] w-full items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-gradient-to-b from-sky-600/60 via-zinc-800 to-zinc-950">
        <span className="mt-4 rounded bg-black/60 px-1.5 py-0.5 text-[7px] font-semibold text-white">
          Lyrics
        </span>
      </div>
    );
  }

  // Default: rounded_square_card (Classic Black Card)
  return (
    <div className="relative flex aspect-[9/16] w-full items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-black p-1.5">
      <div className="relative flex aspect-square w-[84%] items-center justify-center overflow-hidden rounded-lg bg-gradient-to-br from-amber-500/75 via-orange-600/60 to-zinc-900">
        <span className="rounded bg-black/55 px-1.5 py-0.5 text-[7px] font-semibold text-white">
          Lyrics
        </span>
      </div>
    </div>
  );
}

interface PhotoEditorMaskMeta {
  id: string;
  name: string;
  category: string;
  preview_url?: string;
}

const FALLBACK_MASK_CATALOG: PhotoEditorMaskMeta[] = [
  { id: "classic_torn_paper", name: "Classic Torn Paper", category: "Torn Paper" },
  { id: "dramatic_torn_wave", name: "Dramatic Diagonal Rip", category: "Torn Paper" },
  { id: "wide_video_rip", name: "Wide Video Window Rip", category: "Torn Paper" },
  { id: "brush_fade_torn", name: "Soft Brush Fade", category: "Torn Paper" },
  { id: "cinematic_straight", name: "Cinematic Split", category: "Clean" },
  { id: "diagonal_slash", name: "Diagonal Slash", category: "Modern" },
  { id: "rounded_video_card", name: "Rounded Card Window", category: "Minimal" },
  { id: "arch_video_window", name: "Aesthetic Arch Frame", category: "Minimal" },
  { id: "cinema_filmstrip", name: "35mm Filmstrip", category: "Retro" },
];

export interface DualPhotoOverlayControlsProps {
  apiBase: string;
  maskId: string;
  onChangeMaskId: (id: string) => void;
  topPhotoPreviewUrl: string | null;
  topPhotoName: string | null;
  onPickTopPhoto: (file: File) => void;
  onClearTopPhoto: () => void;
  topScale: number;
  onChangeTopScale: (v: number) => void;
  topOffsetX: number;
  onChangeTopOffsetX: (v: number) => void;
  topOffsetY: number;
  onChangeTopOffsetY: (v: number) => void;
  onResetTopTransform: () => void;
  bottomPhotoPreviewUrl: string | null;
  bottomPhotoName: string | null;
  onPickBottomPhoto: (file: File) => void;
  onClearBottomPhoto: () => void;
  bottomScale: number;
  onChangeBottomScale: (v: number) => void;
  bottomOffsetX: number;
  onChangeBottomOffsetX: (v: number) => void;
  bottomOffsetY: number;
  onChangeBottomOffsetY: (v: number) => void;
  onResetBottomTransform: () => void;
  onSwapPhotos: () => void;
  edgeShadow: boolean;
  onChangeEdgeShadow: (v: boolean) => void;
  edgeBorderPx: number;
  onChangeEdgeBorderPx: (v: number) => void;
  edgeBorderColor: string;
  onChangeEdgeBorderColor: (v: string) => void;
  topBrightness: number;
  onChangeTopBrightness: (v: number) => void;
  bottomBrightness: number;
  onChangeBottomBrightness: (v: number) => void;
  topFilter: DualPhotoFilterPreset;
  onChangeTopFilter: (f: DualPhotoFilterPreset) => void;
  bottomFilter: DualPhotoFilterPreset;
  onChangeBottomFilter: (f: DualPhotoFilterPreset) => void;
  onResetPhotoLooks: () => void;
}

const DUAL_PHOTO_FILTERS: {
  id: DualPhotoFilterPreset;
  label: string;
  swatchClass: string;
}[] = [
  {
    id: "original",
    label: "Original",
    swatchClass: "from-sky-400 via-amber-300 to-rose-400",
  },
  {
    id: "moody_dark",
    label: "Moody Dark",
    swatchClass: "from-slate-800 via-zinc-700 to-amber-900",
  },
  {
    id: "warm_vintage",
    label: "Warm Vintage",
    swatchClass: "from-amber-600 via-orange-400 to-stone-700",
  },
  {
    id: "bw_noir",
    label: "B&W Noir",
    swatchClass: "from-zinc-200 via-zinc-500 to-zinc-950",
  },
  {
    id: "dreamy_fade",
    label: "Dreamy Soft",
    swatchClass: "from-pink-300 via-amber-200 to-indigo-300",
  },
];

interface PhotoSlotCardProps {
  label: string;
  badge: string;
  previewUrl: string | null;
  fileName: string | null;
  onPickFile: (file: File) => void;
  onClearFile: () => void;
  scale: number;
  onChangeScale: (v: number) => void;
  offsetX: number;
  onChangeOffsetX: (v: number) => void;
  offsetY: number;
  onChangeOffsetY: (v: number) => void;
  onResetTransform: () => void;
}

function PhotoSlotCard({
  label,
  badge,
  previewUrl,
  fileName,
  onPickFile,
  onClearFile,
  scale,
  onChangeScale,
  offsetX,
  onChangeOffsetX,
  offsetY,
  onChangeOffsetY,
  onResetTransform,
}: PhotoSlotCardProps) {
  return (
    <div className="space-y-2.5 rounded-xl border border-zinc-800/90 bg-zinc-900/50 p-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="rounded-md bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-300 border border-amber-400/30">
            {badge}
          </span>
          <span className="truncate text-xs font-semibold text-white">{label}</span>
        </div>
        <button
          type="button"
          onClick={onResetTransform}
          className="inline-flex items-center gap-1 rounded-lg border border-zinc-700/80 bg-zinc-950 px-2 py-1 text-[10px] font-medium text-zinc-300 hover:border-zinc-500 hover:text-white"
          title="Reset zoom and position"
        >
          <RotateCcw className="h-3 w-3" />
          Reset
        </button>
      </div>

      <div className="flex items-center gap-2.5">
        <label className="flex flex-1 cursor-pointer items-center gap-2.5 rounded-xl border border-dashed border-zinc-700 bg-zinc-950/80 px-2.5 py-2 hover:border-amber-400/70 transition-colors">
          {previewUrl ? (
            <img
              src={previewUrl}
              alt={label}
              className="h-10 w-10 shrink-0 rounded-lg object-cover border border-zinc-700"
            />
          ) : (
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-400">
              <ImagePlus className="h-4 w-4" />
            </div>
          )}
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-medium text-zinc-200">
              {fileName || `Choose ${label}`}
            </p>
            <p className="text-[10px] text-zinc-500">PNG, JPG, WebP</p>
          </div>
          <input
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onPickFile(file);
              e.target.value = "";
            }}
          />
        </label>

        {previewUrl && (
          <button
            type="button"
            onClick={onClearFile}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-zinc-700 bg-zinc-950 text-zinc-400 hover:border-rose-500/60 hover:text-rose-300"
            title={`Remove ${label}`}
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      <div className="grid grid-cols-3 gap-2 pt-0.5">
        <label className="space-y-1">
          <div className="flex justify-between text-[10px] text-zinc-400">
            <span>Zoom</span>
            <span className="font-mono text-zinc-200">{scale.toFixed(2)}x</span>
          </div>
          <input
            type="range"
            min={0.5}
            max={3.0}
            step={0.05}
            value={scale}
            onChange={(e) => onChangeScale(parseFloat(e.target.value))}
            className="w-full accent-amber-400"
          />
        </label>
        <label className="space-y-1">
          <div className="flex justify-between text-[10px] text-zinc-400">
            <span>Pos X</span>
            <span className="font-mono text-zinc-200">{offsetX > 0 ? `+${offsetX}` : offsetX}%</span>
          </div>
          <input
            type="range"
            min={-50}
            max={50}
            step={1}
            value={offsetX}
            onChange={(e) => onChangeOffsetX(parseFloat(e.target.value))}
            className="w-full accent-amber-400"
          />
        </label>
        <label className="space-y-1">
          <div className="flex justify-between text-[10px] text-zinc-400">
            <span>Pos Y</span>
            <span className="font-mono text-zinc-200">{offsetY > 0 ? `+${offsetY}` : offsetY}%</span>
          </div>
          <input
            type="range"
            min={-50}
            max={50}
            step={1}
            value={offsetY}
            onChange={(e) => onChangeOffsetY(parseFloat(e.target.value))}
            className="w-full accent-amber-400"
          />
        </label>
      </div>
    </div>
  );
}

interface VideoTemplatesPanelProps {
  activeFrameLayout: VideoFrameLayout;
  onSelectTemplate: (template: VideoTemplatePreset, frameOnly: boolean) => void;
  dualOverlay?: DualPhotoOverlayControlsProps;
}

export default function VideoTemplatesPanel({
  activeFrameLayout,
  onSelectTemplate,
  dualOverlay,
}: VideoTemplatesPanelProps) {
  const [frameOnly, setFrameOnly] = useState<boolean>(false);
  const [maskCatalog, setMaskCatalog] = useState<PhotoEditorMaskMeta[]>(FALLBACK_MASK_CATALOG);
  const [photoLookTarget, setPhotoLookTarget] = useState<"both" | "top" | "bottom">("both");

  useEffect(() => {
    if (activeFrameLayout !== "dual_photo_overlay" || !dualOverlay) return;
    let cancelled = false;
    fetch(`${dualOverlay.apiBase}/api/photo-editor/templates`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (cancelled || !data) return;
        const list = Array.isArray(data) ? data : Array.isArray(data.templates) ? data.templates : [];
        if (list.length > 0) {
          setMaskCatalog(list);
        }
      })
      .catch(() => {
        /* keep fallback catalog silently */
      });
    return () => {
      cancelled = true;
    };
  }, [activeFrameLayout, dualOverlay?.apiBase]);

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-2 border-b border-zinc-800/80 pb-3">
        <div>
          <h2 className="text-sm font-semibold tracking-tight text-white">
            Video Studio Templates
          </h2>
          <p className="mt-0.5 text-xs leading-relaxed text-zinc-400">
            One-click 9:16 framing, borders, and matching look — exported pixel-for-pixel in MP4.
          </p>
        </div>
        <span className="ui-chip border-zinc-700/80 bg-zinc-900 text-amber-300">
          {VIDEO_TEMPLATES.length} styles
        </span>
      </div>

      {/* Mode toggle: full look vs frame-only */}
      <label className="flex cursor-pointer items-center justify-between gap-2 rounded-xl border border-zinc-800/90 bg-zinc-950/75 px-3 py-2 text-xs text-zinc-300 select-none hover:border-zinc-700">
        <span className="inline-flex items-center gap-2">
          <LayoutGrid className="h-3.5 w-3.5 text-amber-400" />
          <span>Apply Frame Only (keep my color &amp; caption style)</span>
        </span>
        <input
          type="checkbox"
          checked={frameOnly}
          onChange={(e) => setFrameOnly(e.target.checked)}
        />
      </label>

      {/* Visual Template Cards Grid */}
      <div className="grid grid-cols-2 gap-2.5">
        {VIDEO_TEMPLATES.map((tpl) => {
          const isActive = activeFrameLayout === tpl.frameLayout;
          return (
            <button
              key={tpl.id}
              type="button"
              onClick={() => onSelectTemplate(tpl, frameOnly)}
              className={`group flex flex-col overflow-hidden rounded-2xl border p-2 text-left transition-colors ${
                isActive
                  ? "border-amber-400/80 bg-amber-400/10 ring-1 ring-amber-400/35"
                  : "border-zinc-800/90 bg-zinc-950/75 hover:border-zinc-600 hover:bg-zinc-900/70"
              }`}
            >
              <div className="relative w-full">
                <TemplateMiniPreview layout={tpl.frameLayout} />
                <span
                  className={`absolute top-1.5 left-1.5 rounded-full border px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide ${
                    tpl.badge === "New"
                      ? "border-cyan-400/60 bg-cyan-500/20 text-cyan-200"
                      : tpl.badge === "Classic"
                        ? "border-amber-400/50 bg-amber-500/20 text-amber-200"
                        : "border-zinc-700 bg-zinc-900/90 text-zinc-300"
                  }`}
                >
                  {tpl.badge}
                </span>
                {isActive && (
                  <span className="absolute top-1.5 right-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-amber-400 text-zinc-950 shadow">
                    <Check className="h-3 w-3 stroke-[3]" />
                  </span>
                )}
              </div>

              <div className="mt-2 px-0.5">
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate text-xs font-semibold text-white group-hover:text-amber-200">
                    {tpl.name}
                  </span>
                </div>
                <p className="mt-0.5 line-clamp-2 text-[10px] leading-snug text-zinc-400">
                  {tpl.subtitle}
                </p>
              </div>
            </button>
          );
        })}
      </div>

      {/* Dual Photo Overlay Editor Controls */}
      {activeFrameLayout === "dual_photo_overlay" && dualOverlay && (
        <div className="space-y-3 rounded-2xl border border-amber-400/40 bg-zinc-950/90 p-3.5 shadow-lg">
          <div className="flex items-center justify-between gap-2 border-b border-zinc-800/80 pb-2.5">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-amber-400" />
              <div>
                <h3 className="text-xs font-semibold text-white">Dual Photo Overlay Setup</h3>
                <p className="text-[10px] text-zinc-400">
                  Upload Top &amp; Bottom photos and pick a torn-paper cutout for your middle video window.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={dualOverlay.onSwapPhotos}
              disabled={!dualOverlay.topPhotoPreviewUrl && !dualOverlay.bottomPhotoPreviewUrl}
              className="inline-flex shrink-0 items-center gap-1 rounded-xl border border-zinc-700 bg-zinc-900 px-2.5 py-1.5 text-[11px] font-medium text-zinc-200 hover:border-amber-400/70 hover:text-white disabled:opacity-40"
              title="Swap Top and Bottom photos"
            >
              <ArrowUpDown className="h-3.5 w-3.5 text-amber-400" />
              Swap
            </button>
          </div>

          {/* Torn-Paper / Cutout Mask Picker */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-zinc-300">
                Cutout Mask Style
              </span>
              <span className="text-[10px] text-zinc-500">{maskCatalog.length} masks</span>
            </div>
            <div className="grid max-h-56 grid-cols-2 gap-2 overflow-y-auto pr-1">
              {maskCatalog.map((mask) => {
                const isSelected = (dualOverlay.maskId || "classic_torn_paper") === mask.id;
                const thumbSrc = mask.preview_url
                  ? mask.preview_url.startsWith("http")
                    ? mask.preview_url
                    : `${dualOverlay.apiBase}${mask.preview_url}`
                  : `${dualOverlay.apiBase}/api/photo-editor/templates/${encodeURIComponent(mask.id)}`;
                return (
                  <button
                    key={mask.id}
                    type="button"
                    onClick={() => dualOverlay.onChangeMaskId(mask.id)}
                    className={`group flex flex-col overflow-hidden rounded-xl border p-1.5 text-left transition-colors ${
                      isSelected
                        ? "border-amber-400 bg-amber-400/10 ring-1 ring-amber-400/40"
                        : "border-zinc-800 bg-zinc-900/70 hover:border-zinc-600"
                    }`}
                  >
                    <div
                      className="relative aspect-[9/16] w-full overflow-hidden rounded-lg"
                      style={{
                        backgroundColor: "#14161c",
                        backgroundImage:
                          "linear-gradient(45deg, #1d2029 25%, transparent 25%), linear-gradient(-45deg, #1d2029 25%, transparent 25%), linear-gradient(45deg, transparent 75%, #1d2029 75%), linear-gradient(-45deg, transparent 75%, #1d2029 75%)",
                        backgroundSize: "12px 12px",
                        backgroundPosition: "0 0, 0 6px, 6px -6px, -6px 0",
                      }}
                    >
                      <img
                        src={thumbSrc}
                        alt={mask.name}
                        className="h-full w-full object-cover"
                        loading="lazy"
                      />
                      {isSelected && (
                        <span className="absolute top-1.5 left-1.5 rounded bg-amber-400 px-1.5 py-0.5 text-[9px] font-extrabold uppercase text-zinc-950 shadow">
                          ACTIVE
                        </span>
                      )}
                    </div>
                    <div className="mt-1.5 px-0.5">
                      <p className="truncate text-[11px] font-semibold text-white">{mask.name}</p>
                      <p className="truncate text-[10px] text-zinc-500">{mask.category}</p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Photo 1 (Top) & Photo 2 (Bottom) Uploaders & Framing */}
          <PhotoSlotCard
            label="Top Photo"
            badge="Image 1"
            previewUrl={dualOverlay.topPhotoPreviewUrl}
            fileName={dualOverlay.topPhotoName}
            onPickFile={dualOverlay.onPickTopPhoto}
            onClearFile={dualOverlay.onClearTopPhoto}
            scale={dualOverlay.topScale}
            onChangeScale={dualOverlay.onChangeTopScale}
            offsetX={dualOverlay.topOffsetX}
            onChangeOffsetX={dualOverlay.onChangeTopOffsetX}
            offsetY={dualOverlay.topOffsetY}
            onChangeOffsetY={dualOverlay.onChangeTopOffsetY}
            onResetTransform={dualOverlay.onResetTopTransform}
          />

          <PhotoSlotCard
            label="Bottom Photo"
            badge="Image 2"
            previewUrl={dualOverlay.bottomPhotoPreviewUrl}
            fileName={dualOverlay.bottomPhotoName}
            onPickFile={dualOverlay.onPickBottomPhoto}
            onClearFile={dualOverlay.onClearBottomPhoto}
            scale={dualOverlay.bottomScale}
            onChangeScale={dualOverlay.onChangeBottomScale}
            offsetX={dualOverlay.bottomOffsetX}
            onChangeOffsetX={dualOverlay.onChangeBottomOffsetX}
            offsetY={dualOverlay.bottomOffsetY}
            onChangeOffsetY={dualOverlay.onChangeBottomOffsetY}
            onResetTransform={dualOverlay.onResetBottomTransform}
          />

          {/* Photo Lighting & Filters */}
          {(() => {
            const activeBrightness =
              photoLookTarget === "bottom"
                ? dualOverlay.bottomBrightness
                : dualOverlay.topBrightness;
            const activeFilter =
              photoLookTarget === "bottom" ? dualOverlay.bottomFilter : dualOverlay.topFilter;
            const hasPerPhotoDiff =
              photoLookTarget === "both" &&
              (Math.abs(dualOverlay.topBrightness - dualOverlay.bottomBrightness) > 0.001 ||
                dualOverlay.topFilter !== dualOverlay.bottomFilter);

            const applyBrightness = (val: number) => {
              if (photoLookTarget === "both" || photoLookTarget === "top") {
                dualOverlay.onChangeTopBrightness(val);
              }
              if (photoLookTarget === "both" || photoLookTarget === "bottom") {
                dualOverlay.onChangeBottomBrightness(val);
              }
            };

            const applyFilter = (preset: DualPhotoFilterPreset) => {
              if (photoLookTarget === "both" || photoLookTarget === "top") {
                dualOverlay.onChangeTopFilter(preset);
              }
              if (photoLookTarget === "both" || photoLookTarget === "bottom") {
                dualOverlay.onChangeBottomFilter(preset);
              }
            };

            const pct = Math.round(activeBrightness * 100);
            const pctLabel = pct > 0 ? `+${pct}%` : `${pct}%`;

            return (
              <div className="space-y-3 rounded-xl border border-zinc-800/90 bg-zinc-900/50 p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <Sun className="h-3.5 w-3.5 shrink-0 text-amber-400" />
                    <span className="truncate text-[11px] font-semibold uppercase tracking-wide text-zinc-200">
                      Photo Lighting &amp; Filters
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={dualOverlay.onResetPhotoLooks}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-zinc-700/80 bg-zinc-950 px-2 py-1 text-[10px] font-medium text-zinc-300 hover:border-zinc-500 hover:text-white"
                    title="Reset photo brightness and filters"
                  >
                    <RotateCcw className="h-3 w-3" />
                    Reset
                  </button>
                </div>

                {/* Target Photo Segmented Toggle */}
                <div className="grid grid-cols-3 gap-1 rounded-xl border border-zinc-800 bg-zinc-950/90 p-1">
                  {(
                    [
                      { id: "both", label: "Both Photos" },
                      { id: "top", label: "Top Only" },
                      { id: "bottom", label: "Bottom Only" },
                    ] as const
                  ).map((opt) => {
                    const selected = photoLookTarget === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setPhotoLookTarget(opt.id)}
                        className={`rounded-lg px-2 py-1.5 text-[10px] font-semibold transition-colors ${
                          selected
                            ? "bg-amber-400 text-zinc-950 shadow-sm"
                            : "text-zinc-400 hover:text-zinc-200"
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>

                {hasPerPhotoDiff && (
                  <p className="text-[10px] text-amber-300/90">
                    Custom per-photo settings active — adjusting here syncs both photos.
                  </p>
                )}

                {/* Darkness / Brightness Slider + Quick Presets */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="text-zinc-300">Darkness / Brightness</span>
                    <span className="font-mono text-amber-300">{pctLabel}</span>
                  </div>
                  <input
                    type="range"
                    min={-0.7}
                    max={0.5}
                    step={0.05}
                    value={activeBrightness}
                    onChange={(e) => applyBrightness(parseFloat(e.target.value))}
                    className="w-full accent-amber-400"
                  />
                  <div className="grid grid-cols-3 gap-1.5 pt-0.5">
                    {[
                      { label: "Dark (-40%)", val: -0.4 },
                      { label: "Normal (0%)", val: 0 },
                      { label: "Bright (+20%)", val: 0.2 },
                    ].map((preset) => {
                      const isMatch = Math.abs(activeBrightness - preset.val) < 0.01 && !hasPerPhotoDiff;
                      return (
                        <button
                          key={preset.label}
                          type="button"
                          onClick={() => applyBrightness(preset.val)}
                          className={`rounded-lg border px-1.5 py-1 text-[10px] font-medium transition-colors ${
                            isMatch
                              ? "border-amber-400/70 bg-amber-400/15 text-amber-200"
                              : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
                          }`}
                        >
                          {preset.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Photo Filters Picker */}
                <div className="space-y-1.5">
                  <span className="block text-[11px] font-medium text-zinc-300">
                    Photo Filter Preset
                  </span>
                  <div className="grid grid-cols-3 gap-1.5">
                    {DUAL_PHOTO_FILTERS.map((f) => {
                      const isActive = activeFilter === f.id && !hasPerPhotoDiff;
                      return (
                        <button
                          key={f.id}
                          type="button"
                          onClick={() => applyFilter(f.id)}
                          className={`flex flex-col gap-1 rounded-xl border p-1.5 text-left transition-colors ${
                            isActive
                              ? "border-amber-400 bg-amber-400/15 ring-1 ring-amber-400/40"
                              : "border-zinc-800 bg-zinc-950/90 hover:border-zinc-600"
                          }`}
                        >
                          <div
                            className={`h-3 w-full rounded-md bg-gradient-to-r ${f.swatchClass}`}
                          />
                          <span className="truncate text-[10px] font-semibold text-zinc-100">
                            {f.label}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            );
          })()}

          {/* Torn Edge Finish */}
          <div className="space-y-2.5 rounded-xl border border-zinc-800/90 bg-zinc-900/50 p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-zinc-300">
                Torn Edge Finish
              </span>
              <label className="flex cursor-pointer items-center gap-2 text-xs text-zinc-200 select-none">
                <input
                  type="checkbox"
                  checked={dualOverlay.edgeShadow}
                  onChange={(e) => dualOverlay.onChangeEdgeShadow(e.target.checked)}
                />
                <span>Drop Shadow</span>
              </label>
            </div>

            <div className="flex items-center gap-3">
              <label className="flex-1 space-y-1">
                <div className="flex justify-between text-[11px] text-zinc-400">
                  <span>Paper Fringe Border</span>
                  <span className="font-mono text-zinc-200">{dualOverlay.edgeBorderPx} px</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={20}
                  step={1}
                  value={dualOverlay.edgeBorderPx}
                  onChange={(e) => dualOverlay.onChangeEdgeBorderPx(parseInt(e.target.value, 10))}
                  className="w-full accent-amber-400"
                />
              </label>
              <label className="flex flex-col items-center gap-1 text-[10px] text-zinc-400">
                <span>Fringe</span>
                <input
                  type="color"
                  value={dualOverlay.edgeBorderColor}
                  onChange={(e) => dualOverlay.onChangeEdgeBorderColor(e.target.value)}
                  className="h-7 w-10 cursor-pointer rounded border border-zinc-700 bg-zinc-950 p-0.5"
                  title="Paper fringe border color"
                />
              </label>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
