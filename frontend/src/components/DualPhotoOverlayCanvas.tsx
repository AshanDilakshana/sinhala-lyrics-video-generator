"use client";

import React, { useEffect, useRef } from "react";

export type DualPhotoFilterPreset =
  | "original"
  | "moody_dark"
  | "warm_vintage"
  | "bw_noir"
  | "dreamy_fade";

export function buildDualPhotoCssFilter(
  filterPreset: DualPhotoFilterPreset,
  brightness: number
): string {
  const parts: string[] = [];
  if (filterPreset === "moody_dark") {
    parts.push("contrast(1.18) saturate(0.78) brightness(0.88)");
  } else if (filterPreset === "warm_vintage") {
    parts.push("sepia(0.32) contrast(1.06) saturate(1.18)");
  } else if (filterPreset === "bw_noir") {
    parts.push("grayscale(1) contrast(1.22)");
  } else if (filterPreset === "dreamy_fade") {
    parts.push("contrast(0.92) saturate(1.15) brightness(1.06) sepia(0.10)");
  }

  const bMult = Math.max(0.2, Math.min(1.8, 1 + brightness));
  if (Math.abs(bMult - 1) > 0.001) {
    parts.push(`brightness(${bMult.toFixed(3)})`);
  }

  return parts.length > 0 ? parts.join(" ") : "none";
}

export interface DualPhotoOverlayCanvasProps {
  apiBase: string;
  maskId: string;
  topPhotoUrl: string | null;
  bottomPhotoUrl: string | null;
  topScale: number;
  topOffsetX: number;
  topOffsetY: number;
  bottomScale: number;
  bottomOffsetX: number;
  bottomOffsetY: number;
  edgeShadow: boolean;
  edgeBorderPx: number;
  edgeBorderColor: string;
  topBrightness: number;
  bottomBrightness: number;
  topFilter: DualPhotoFilterPreset;
  bottomFilter: DualPhotoFilterPreset;
}

const CANVAS_W = 540;
const CANVAS_H = 960;

interface BoxRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

function loadImage(src: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const img = new Image();
    if (/^https?:\/\//i.test(src)) {
      img.crossOrigin = "anonymous";
    }
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

function createCanvas(w: number, h: number): HTMLCanvasElement {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c;
}

function buildOuterMaskCanvas(maskImg: HTMLImageElement | null): HTMLCanvasElement {
  const outerCanvas = createCanvas(CANVAS_W, CANVAS_H);
  const ctx = outerCanvas.getContext("2d");
  if (!ctx) return outerCanvas;

  if (!maskImg) {
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, CANVAS_W, Math.floor(CANVAS_H / 4));
    ctx.fillRect(0, Math.floor((CANVAS_H * 3) / 4), CANVAS_W, CANVAS_H);
    return outerCanvas;
  }

  ctx.drawImage(maskImg, 0, 0, CANVAS_W, CANVAS_H);
  const imgData = ctx.getImageData(0, 0, CANVAS_W, CANVAS_H);
  const data = imgData.data;

  let minAlpha = 255;
  for (let i = 3; i < data.length; i += 4) {
    if (data[i] < minAlpha) minAlpha = data[i];
  }

  // Fallback for opaque grayscale masks: transfer luminance to alpha channel
  if (minAlpha >= 245) {
    for (let i = 0; i < data.length; i += 4) {
      const lum = Math.round(0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]);
      data[i] = 255;
      data[i + 1] = 255;
      data[i + 2] = 255;
      data[i + 3] = lum;
    }
    ctx.putImageData(imgData, 0, 0);
  }
  return outerCanvas;
}

function splitTopBottomMaskCanvases(outerCanvas: HTMLCanvasElement): {
  topMask: HTMLCanvasElement;
  botMask: HTMLCanvasElement;
  topBox: BoxRect;
  botBox: BoxRect;
} {
  const outerCtx = outerCanvas.getContext("2d");
  const topMask = createCanvas(CANVAS_W, CANVAS_H);
  const botMask = createCanvas(CANVAS_W, CANVAS_H);
  const topCtx = topMask.getContext("2d");
  const botCtx = botMask.getContext("2d");

  const defaultTop: BoxRect = { x: 0, y: 0, w: CANVAS_W, h: Math.floor(CANVAS_H / 2) };
  const defaultBot: BoxRect = {
    x: 0,
    y: Math.floor(CANVAS_H / 2),
    w: CANVAS_W,
    h: CANVAS_H - Math.floor(CANVAS_H / 2),
  };

  if (!outerCtx || !topCtx || !botCtx) {
    return { topMask, botMask, topBox: defaultTop, botBox: defaultBot };
  }

  const src = outerCtx.getImageData(0, 0, CANVAS_W, CANVAS_H).data;
  const topImg = topCtx.createImageData(CANVAS_W, CANVAS_H);
  const botImg = botCtx.createImageData(CANVAS_W, CANVAS_H);
  const tData = topImg.data;
  const bData = botImg.data;

  let tMinX = CANVAS_W,
    tMaxX = -1,
    tMinY = CANVAS_H,
    tMaxY = -1;
  let bMinX = CANVAS_W,
    bMaxX = -1,
    bMinY = CANVAS_H,
    bMaxY = -1;

  for (let x = 0; x < CANVAS_W; x++) {
    let firstEmpty = -1;
    let lastEmpty = -1;
    for (let y = 0; y < CANVAS_H; y++) {
      const a = src[(y * CANVAS_W + x) * 4 + 3];
      if (a < 128) {
        if (firstEmpty === -1) firstEmpty = y;
        lastEmpty = y;
      }
    }
    const splitY = firstEmpty >= 0 ? (firstEmpty + lastEmpty) >> 1 : CANVAS_H >> 1;

    for (let y = 0; y < CANVAS_H; y++) {
      const idx = (y * CANVAS_W + x) * 4;
      const a = src[idx + 3];
      if (y < splitY) {
        tData[idx] = 255;
        tData[idx + 1] = 255;
        tData[idx + 2] = 255;
        tData[idx + 3] = a;
        if (a > 8) {
          if (x < tMinX) tMinX = x;
          if (x > tMaxX) tMaxX = x;
          if (y < tMinY) tMinY = y;
          if (y > tMaxY) tMaxY = y;
        }
      } else {
        bData[idx] = 255;
        bData[idx + 1] = 255;
        bData[idx + 2] = 255;
        bData[idx + 3] = a;
        if (a > 8) {
          if (x < bMinX) bMinX = x;
          if (x > bMaxX) bMaxX = x;
          if (y < bMinY) bMinY = y;
          if (y > bMaxY) bMaxY = y;
        }
      }
    }
  }

  topCtx.putImageData(topImg, 0, 0);
  botCtx.putImageData(botImg, 0, 0);

  const topBox =
    tMaxX >= tMinX && tMaxY >= tMinY
      ? { x: tMinX, y: tMinY, w: Math.max(1, tMaxX - tMinX + 1), h: Math.max(1, tMaxY - tMinY + 1) }
      : defaultTop;

  const botBox =
    bMaxX >= bMinX && bMaxY >= bMinY
      ? { x: bMinX, y: bMinY, w: Math.max(1, bMaxX - bMinX + 1), h: Math.max(1, bMaxY - bMinY + 1) }
      : defaultBot;

  return { topMask, botMask, topBox, botBox };
}

function tintMaskCanvas(maskCanvas: HTMLCanvasElement, color: string): HTMLCanvasElement {
  const c = createCanvas(CANVAS_W, CANVAS_H);
  const ctx = c.getContext("2d");
  if (!ctx) return c;
  ctx.fillStyle = color;
  ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);
  ctx.globalCompositeOperation = "destination-in";
  ctx.drawImage(maskCanvas, 0, 0);
  return c;
}

function renderHalfPhotoLayer(
  photoImg: HTMLImageElement | null,
  halfMask: HTMLCanvasElement,
  box: BoxRect,
  scale: number,
  offsetX: number,
  offsetY: number,
  fallbackColor: string,
  brightness: number,
  filterPreset: DualPhotoFilterPreset
): HTMLCanvasElement {
  const layer = createCanvas(CANVAS_W, CANVAS_H);
  const ctx = layer.getContext("2d");
  if (!ctx) return layer;

  ctx.fillStyle = fallbackColor;
  ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);

  if (photoImg && photoImg.naturalWidth > 0 && photoImg.naturalHeight > 0) {
    const iw = photoImg.naturalWidth;
    const ih = photoImg.naturalHeight;
    const baseScale = Math.max(box.w / iw, box.h / ih);
    const finalScale = baseScale * Math.max(0.2, Math.min(4.0, scale));
    const newW = Math.max(1, iw * finalScale);
    const newH = Math.max(1, ih * finalScale);
    const cx = box.x + box.w / 2 + (offsetX / 100) * CANVAS_W;
    const cy = box.y + box.h / 2 + (offsetY / 100) * CANVAS_H;
    ctx.save();
    ctx.filter = buildDualPhotoCssFilter(filterPreset, brightness);
    ctx.drawImage(photoImg, cx - newW / 2, cy - newH / 2, newW, newH);
    ctx.restore();
  }

  ctx.globalCompositeOperation = "destination-in";
  ctx.drawImage(halfMask, 0, 0);
  return layer;
}

export const DualPhotoOverlayCanvas: React.FC<DualPhotoOverlayCanvasProps> = ({
  apiBase,
  maskId,
  topPhotoUrl,
  bottomPhotoUrl,
  topScale,
  topOffsetX,
  topOffsetY,
  bottomScale,
  bottomOffsetX,
  bottomOffsetY,
  edgeShadow,
  edgeBorderPx,
  edgeBorderColor,
  topBrightness,
  bottomBrightness,
  topFilter,
  bottomFilter,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const maskCacheRef = useRef<{
    key: string;
    outerMask: HTMLCanvasElement;
    topMask: HTMLCanvasElement;
    botMask: HTMLCanvasElement;
    topBox: BoxRect;
    botBox: BoxRect;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;

    const drawFrame = async () => {
      const effectiveMaskId = maskId || "classic_torn_paper";
      const maskUrl = `${apiBase}/api/photo-editor/templates/${encodeURIComponent(effectiveMaskId)}`;

      let maskEntry = maskCacheRef.current;
      if (!maskEntry || maskEntry.key !== maskUrl) {
        const maskImg = await loadImage(maskUrl);
        if (cancelled) return;
        const outerMask = buildOuterMaskCanvas(maskImg);
        const split = splitTopBottomMaskCanvases(outerMask);
        maskEntry = {
          key: maskUrl,
          outerMask,
          topMask: split.topMask,
          botMask: split.botMask,
          topBox: split.topBox,
          botBox: split.botBox,
        };
        maskCacheRef.current = maskEntry;
      }

      const [topImg, botImg] = await Promise.all([
        topPhotoUrl ? loadImage(topPhotoUrl) : Promise.resolve(null),
        bottomPhotoUrl ? loadImage(bottomPhotoUrl) : Promise.resolve(null),
      ]);
      if (cancelled) return;

      const target = canvasRef.current;
      if (!target) return;
      const ctx = target.getContext("2d");
      if (!ctx) return;

      ctx.clearRect(0, 0, CANVAS_W, CANVAS_H);

      if (edgeShadow) {
        const shadowMask = tintMaskCanvas(maskEntry.outerMask, "#000000");
        ctx.save();
        ctx.globalAlpha = 0.68;
        ctx.filter = "blur(9px)";
        ctx.drawImage(shadowMask, 0, 2);
        ctx.restore();
      }

      if (edgeBorderPx > 0) {
        const radius = Math.max(1, Math.min(10, edgeBorderPx * 0.5));
        const borderTint = tintMaskCanvas(maskEntry.outerMask, edgeBorderColor || "#f8fafc");
        const steps = 12;
        for (let i = 0; i < steps; i++) {
          const angle = (i / steps) * Math.PI * 2;
          ctx.drawImage(
            borderTint,
            Math.round(Math.cos(angle) * radius),
            Math.round(Math.sin(angle) * radius)
          );
        }
        ctx.drawImage(borderTint, 0, 0);
      }

      const topLayer = renderHalfPhotoLayer(
        topImg,
        maskEntry.topMask,
        maskEntry.topBox,
        topScale,
        topOffsetX,
        topOffsetY,
        "#14161e",
        topBrightness,
        topFilter
      );
      const botLayer = renderHalfPhotoLayer(
        botImg,
        maskEntry.botMask,
        maskEntry.botBox,
        bottomScale,
        bottomOffsetX,
        bottomOffsetY,
        "#101219",
        bottomBrightness,
        bottomFilter
      );

      ctx.drawImage(topLayer, 0, 0);
      ctx.drawImage(botLayer, 0, 0);
    };

    void drawFrame();
    return () => {
      cancelled = true;
    };
  }, [
    apiBase,
    maskId,
    topPhotoUrl,
    bottomPhotoUrl,
    topScale,
    topOffsetX,
    topOffsetY,
    bottomScale,
    bottomOffsetX,
    bottomOffsetY,
    edgeShadow,
    edgeBorderPx,
    edgeBorderColor,
    topBrightness,
    bottomBrightness,
    topFilter,
    bottomFilter,
  ]);

  return (
    <canvas
      ref={canvasRef}
      width={CANVAS_W}
      height={CANVAS_H}
      className="pointer-events-none absolute inset-0 z-10 h-full w-full"
    />
  );
};
