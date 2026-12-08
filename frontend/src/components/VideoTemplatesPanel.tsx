"use client";

import React, { useState } from "react";
import { Check, LayoutGrid } from "lucide-react";

export type VideoFrameLayout =
  | "rounded_square_card"
  | "rounded_portrait_card"
  | "fullscreen_vertical"
  | "polaroid_cinema"
  | "neon_glow_frame"
  | "cinema_widescreen";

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

interface VideoTemplatesPanelProps {
  activeFrameLayout: VideoFrameLayout;
  onSelectTemplate: (template: VideoTemplatePreset, frameOnly: boolean) => void;
}

export default function VideoTemplatesPanel({
  activeFrameLayout,
  onSelectTemplate,
}: VideoTemplatesPanelProps) {
  const [frameOnly, setFrameOnly] = useState<boolean>(false);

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
    </div>
  );
}
