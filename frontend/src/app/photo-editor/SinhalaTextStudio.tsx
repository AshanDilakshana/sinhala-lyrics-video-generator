"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  Copy,
  Download,
  Eye,
  EyeOff,
  FlipHorizontal2,
  Image as ImageIcon,
  Layers,
  Loader2,
  Move,
  Plus,
  RotateCcw,
  Search,
  Sliders,
  Sparkles,
  Trash2,
  Type,
  Upload,
  Wand2,
  ZoomIn,
} from "lucide-react";
import { API_BASE } from "../../lib/apiBase";
import {
  StudioFontEntry,
  VIDEO_EDITOR_STYLE_PRESETS,
  applyBrightnessToHex,
  buildFontFaceCss,
  segmentSinhalaForPreview,
} from "./sinhalaFontHelper";

const SINHALA_STUDIO_STORAGE_KEY = "tk_photo_editor_sinhala_settings_v1";

type AspectRatioKey = "original" | "9:16" | "4:5" | "1:1";
type StudioTab = "text" | "fonts" | "photo";

export interface SinhalaTextLayer {
  id: string;
  text: string;
  font_family: string;
  font_size: number;
  color: string;
  font_thickness: number;
  font_brightness: number;
  outline_width: number;
  shadow_depth: number;
  bold: boolean;
  italic: boolean;
  opacity: number;
  pos_x: number;
  pos_y: number;
  rotation: number;
  align: "left" | "center" | "right";
  visible: boolean;
}

interface SinglePhotoState {
  originalFile: File;
  originalUrl: string;
  enhancedFile: File | null;
  enhancedUrl: string | null;
  useEnhanced: boolean;
  width: number;
  height: number;
  enhancedDims: string | null;
}

interface PhotoAdjustConfig {
  scale: number;
  offset_x: number;
  offset_y: number;
  rotation: number;
  flip_h: boolean;
  brightness: number;
  contrast: number;
  saturation: number;
  warmth: number;
  blur: number;
  dark_overlay: number;
  vignette: boolean;
}

const DEFAULT_PHOTO_ADJ: PhotoAdjustConfig = {
  scale: 1.0,
  offset_x: 0,
  offset_y: 0,
  rotation: 0,
  flip_h: false,
  brightness: 1.0,
  contrast: 1.0,
  saturation: 1.0,
  warmth: 0.0,
  blur: 0.0,
  dark_overlay: 0.2,
  vignette: false,
};

interface SinhalaTextStudioProps {
  showToast: (msg: string) => void;
}

export default function SinhalaTextStudio({ showToast }: SinhalaTextStudioProps) {
  const [activeTab, setActiveTab] = useState<StudioTab>("text");
  const [photo, setPhoto] = useState<SinglePhotoState | null>(null);
  const [photoAdj, setPhotoAdj] = useState<PhotoAdjustConfig>({ ...DEFAULT_PHOTO_ADJ });
  const [aspectRatio, setAspectRatio] = useState<AspectRatioKey>("9:16");

  // Fonts fetched directly from the Video Editor's installed font library (/api/fonts)
  const [installedFonts, setInstalledFonts] = useState<StudioFontEntry[]>([]);
  const [fontSearch, setFontSearch] = useState<string>("");
  const [autoApplyFontProfile, setAutoApplyFontProfile] = useState<boolean>(true);
  const [isUploadingFont, setIsUploadingFont] = useState<boolean>(false);

  // Multiple draggable Sinhala Text Layers
  const [textLayers, setTextLayers] = useState<SinhalaTextLayer[]>([
    {
      id: "layer_1",
      text: "තවමත් මං ඔය ඇස් වල",
      font_family: "Abhaya Libre Bold",
      font_size: 56,
      color: "#FFFFFF",
      font_thickness: 0.0,
      font_brightness: 1.1,
      outline_width: 1.2,
      shadow_depth: 2.8,
      bold: true,
      italic: false,
      opacity: 1.0,
      pos_x: 50,
      pos_y: 52,
      rotation: 0,
      align: "center",
      visible: true,
    },
  ]);
  const [selectedId, setSelectedId] = useState<string>("layer_1"); // layer.id | "logo" | "photo"

  // Optional "The_Black Hart 🖤" Watermark Logo
  const [showLogo, setShowLogo] = useState<boolean>(true);
  const [logoText, setLogoText] = useState<string>("The_Black Hart 🖤");
  const [logoSize, setLogoSize] = useState<number>(34);
  const [logoOpacity, setLogoOpacity] = useState<number>(0.88);
  const [logoPosX, setLogoPosX] = useState<number>(50);
  const [logoPosY, setLogoPosY] = useState<number>(93);

  // Enhance & Export states
  const [isEnhancing, setIsEnhancing] = useState<boolean>(false);
  const [showOriginalCompare, setShowOriginalCompare] = useState<boolean>(false);
  const [exportResolution, setExportResolution] = useState<"hd" | "4k">("hd");
  const [exportFormat, setExportFormat] = useState<"png" | "jpg">("png");
  const [isExporting, setIsExporting] = useState<boolean>(false);

  const stageRef = useRef<HTMLDivElement | null>(null);
  const hasHydratedRef = useRef<boolean>(false);
  const [stageWidthPx, setStageWidthPx] = useState<number>(360);
  const dragRef = useRef<{
    target: string;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
    rectW: number;
    rectH: number;
  } | null>(null);
  const [isDragging, setIsDragging] = useState<boolean>(false);

  // Restore last recently used Sinhala Text Studio settings on mount
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(SINHALA_STUDIO_STORAGE_KEY);
      if (raw) {
        const s = JSON.parse(raw);
        if (s && typeof s === "object") {
          if (s.aspectRatio === "original" || s.aspectRatio === "9:16" || s.aspectRatio === "4:5" || s.aspectRatio === "1:1") {
            setAspectRatio(s.aspectRatio);
          }
          if (s.photoAdj && typeof s.photoAdj === "object") {
            setPhotoAdj({ ...DEFAULT_PHOTO_ADJ, ...s.photoAdj });
          }
          if (Array.isArray(s.textLayers) && s.textLayers.length > 0) {
            setTextLayers(s.textLayers);
            setSelectedId(s.textLayers[0].id || "layer_1");
          }
          if (typeof s.autoApplyFontProfile === "boolean") {
            setAutoApplyFontProfile(s.autoApplyFontProfile);
          }
          if (typeof s.showLogo === "boolean") setShowLogo(s.showLogo);
          if (typeof s.logoText === "string") setLogoText(s.logoText);
          if (typeof s.logoSize === "number") setLogoSize(s.logoSize);
          if (typeof s.logoOpacity === "number") setLogoOpacity(s.logoOpacity);
          if (typeof s.logoPosX === "number") setLogoPosX(s.logoPosX);
          if (typeof s.logoPosY === "number") setLogoPosY(s.logoPosY);
          if (s.exportResolution === "hd" || s.exportResolution === "4k") {
            setExportResolution(s.exportResolution);
          }
          if (s.exportFormat === "png" || s.exportFormat === "jpg") {
            setExportFormat(s.exportFormat);
          }
        }
      }
    } catch {
      // ignore corrupted storage
    } finally {
      hasHydratedRef.current = true;
    }
  }, []);

  // Auto-save recent Sinhala Text Studio settings whenever changed
  useEffect(() => {
    if (!hasHydratedRef.current) return;
    try {
      window.localStorage.setItem(
        SINHALA_STUDIO_STORAGE_KEY,
        JSON.stringify({
          aspectRatio,
          photoAdj,
          textLayers,
          autoApplyFontProfile,
          showLogo,
          logoText,
          logoSize,
          logoOpacity,
          logoPosX,
          logoPosY,
          exportResolution,
          exportFormat,
        })
      );
    } catch {
      // ignore quota errors
    }
  }, [
    aspectRatio,
    photoAdj,
    textLayers,
    autoApplyFontProfile,
    showLogo,
    logoText,
    logoSize,
    logoOpacity,
    logoPosX,
    logoPosY,
    exportResolution,
    exportFormat,
  ]);

  // Fetch all Video Editor fonts from /api/fonts
  const loadInstalledFonts = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/fonts`);
      if (!res.ok) return;
      const data = await res.json();
      const list: StudioFontEntry[] = Array.isArray(data.installed) ? data.installed : [];
      setInstalledFonts(list);
      if (list.length > 0) {
        const defFont = data.default_font || list[0].family;
        setTextLayers((prev) =>
          prev.map((l) =>
            list.some((f) => f.family === l.font_family) ? l : { ...l, font_family: defFont }
          )
        );
      }
    } catch {
      // Backend offline
    }
  }, []);

  useEffect(() => {
    loadInstalledFonts();
  }, [loadInstalledFonts]);

  // Inject @font-face CSS once into document.head
  const fontFaceCss = useMemo(() => buildFontFaceCss(installedFonts, API_BASE), [installedFonts]);
  useEffect(() => {
    if (typeof document === "undefined" || !fontFaceCss) return;
    let el = document.getElementById("pe-sinhala-fonts-css") as HTMLStyleElement | null;
    if (!el) {
      el = document.createElement("style");
      el.id = "pe-sinhala-fonts-css";
      document.head.appendChild(el);
    }
    if (el.textContent !== fontFaceCss) el.textContent = fontFaceCss;
  }, [fontFaceCss]);

  // Track preview stage pixel width so live font sizes match 1080px export scale 1:1
  useEffect(() => {
    const el = stageRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect?.width;
      if (w && w > 50) setStageWidthPx(w);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [aspectRatio, photo]);

  const liveScale = stageWidthPx / 1080;

  const selectedLayer = useMemo(
    () => textLayers.find((l) => l.id === selectedId) || textLayers[0] || null,
    [textLayers, selectedId]
  );

  const updateSelectedLayer = useCallback(
    (updater: (l: SinhalaTextLayer) => SinhalaTextLayer) => {
      const targetId = selectedLayer?.id;
      if (!targetId) return;
      setTextLayers((prev) => prev.map((l) => (l.id === targetId ? updater(l) : l)));
    },
    [selectedLayer?.id]
  );

  const handleSelectPhoto = (file: File) => {
    if (!file.type.startsWith("image/")) {
      showToast("Please select a valid image file");
      return;
    }
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      if (photo?.originalUrl) URL.revokeObjectURL(photo.originalUrl);
      if (photo?.enhancedUrl) URL.revokeObjectURL(photo.enhancedUrl);
      setPhoto({
        originalFile: file,
        originalUrl: url,
        enhancedFile: null,
        enhancedUrl: null,
        useEnhanced: false,
        width: img.naturalWidth,
        height: img.naturalHeight,
        enhancedDims: null,
      });
      // Keep saved mood/color/text/font/logo settings when editing a new photo; only recenter framing
      setPhotoAdj((prev) => ({ ...prev, offset_x: 0, offset_y: 0, scale: 1.0, rotation: 0 }));
      showToast(`Loaded photo "${file.name}" (${img.naturalWidth}×${img.naturalHeight}) with your saved settings`);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      showToast("Failed to load image file");
    };
    img.src = url;
  };

  const handleAiEnhancePhoto = async () => {
    if (!photo) {
      showToast("Upload a photo first");
      return;
    }
    setIsEnhancing(true);
    try {
      const fd = new FormData();
      fd.append("image", photo.originalFile);
      fd.append("preset", "studio");
      fd.append("strength", "1.0");
      const res = await fetch(`${API_BASE}/api/photo-editor/enhance`, {
        method: "POST",
        body: fd,
      });
      if (!res.ok) throw new Error("Enhancement failed");
      const dims = res.headers.get("X-Enhanced-Size");
      const blob = await res.blob();
      const enhUrl = URL.createObjectURL(blob);
      const enhFile = new File([blob], `enhanced_${photo.originalFile.name.replace(/\.[^.]+$/, "")}.png`, {
        type: "image/png",
      });
      setPhoto((prev) => {
        if (!prev) return prev;
        if (prev.enhancedUrl) URL.revokeObjectURL(prev.enhancedUrl);
        return {
          ...prev,
          enhancedFile: enhFile,
          enhancedUrl: enhUrl,
          useEnhanced: true,
          enhancedDims: dims,
        };
      });
      setShowOriginalCompare(false);
      showToast("Photo quality enhanced!");
    } catch (err: any) {
      showToast(err?.message || "Enhance failed");
    } finally {
      setIsEnhancing(false);
    }
  };

  const handleSelectFont = (font: StudioFontEntry) => {
    updateSelectedLayer((l) => {
      const prof = autoApplyFontProfile ? font.recommended_style : undefined;
      return {
        ...l,
        font_family: font.family,
        ...(prof
          ? {
              font_thickness: prof.font_thickness,
              font_brightness: prof.font_brightness,
              outline_width: prof.outline_width,
              shadow_depth: prof.shadow_depth,
              bold: prof.bold_text,
            }
          : {}),
      };
    });
    showToast(`Applied font: ${font.family}`);
  };

  const handleUploadCustomFont = async (file: File) => {
    setIsUploadingFont(true);
    try {
      const fd = new FormData();
      fd.append("font_file", file);
      const res = await fetch(`${API_BASE}/api/fonts/upload`, {
        method: "POST",
        body: fd,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Font upload failed");
      }
      const data = await res.json();
      await loadInstalledFonts();
      if (data.font?.family) {
        handleSelectFont(data.font);
      }
      showToast(`Installed font "${data.font?.family || file.name}"!`);
    } catch (err: any) {
      showToast(err?.message || "Could not install font");
    } finally {
      setIsUploadingFont(false);
    }
  };

  const handleAddTextLayer = () => {
    const newId = `layer_${Date.now().toString(36)}`;
    const baseFont = selectedLayer?.font_family || installedFonts[0]?.family || "Abhaya Libre Bold";
    const newLayer: SinhalaTextLayer = {
      id: newId,
      text: "නව සිංහල පද පේළිය",
      font_family: baseFont,
      font_size: 46,
      color: "#FFFFFF",
      font_thickness: 0.0,
      font_brightness: 1.05,
      outline_width: 1.2,
      shadow_depth: 2.8,
      bold: true,
      italic: false,
      opacity: 1.0,
      pos_x: 50,
      pos_y: Math.min(82, (selectedLayer?.pos_y ?? 45) + 12),
      rotation: 0,
      align: "center",
      visible: true,
    };
    setTextLayers((prev) => [...prev, newLayer]);
    setSelectedId(newId);
    setActiveTab("text");
    showToast("Added new Sinhala text layer");
  };

  const handleDuplicateSelectedLayer = () => {
    if (!selectedLayer) return;
    const newId = `layer_${Date.now().toString(36)}`;
    const copy: SinhalaTextLayer = {
      ...selectedLayer,
      id: newId,
      pos_y: Math.min(88, selectedLayer.pos_y + 9),
    };
    setTextLayers((prev) => [...prev, copy]);
    setSelectedId(newId);
    showToast("Duplicated text layer");
  };

  const handleDeleteLayer = (id: string) => {
    setTextLayers((prev) => {
      if (prev.length <= 1) {
        showToast("Keep at least one text layer (or clear its text)");
        return prev;
      }
      const next = prev.filter((l) => l.id !== id);
      if (selectedId === id) setSelectedId(next[0].id);
      return next;
    });
  };

  // Drag handler for Text Layers, Logo, and Photo Pan
  const startDrag = (target: string, e: React.PointerEvent) => {
    if (e.button !== 0 || !stageRef.current) return;
    e.stopPropagation();
    e.preventDefault();
    const rect = stageRef.current.getBoundingClientRect();
    let origX = 50;
    let origY = 50;
    if (target === "logo") {
      origX = logoPosX;
      origY = logoPosY;
    } else if (target === "photo") {
      origX = photoAdj.offset_x;
      origY = photoAdj.offset_y;
    } else {
      const layer = textLayers.find((l) => l.id === target);
      if (layer) {
        origX = layer.pos_x;
        origY = layer.pos_y;
      }
    }
    setSelectedId(target);
    dragRef.current = {
      target,
      startX: e.clientX,
      startY: e.clientY,
      origX,
      origY,
      rectW: Math.max(1, rect.width),
      rectH: Math.max(1, rect.height),
    };
    setIsDragging(true);
  };

  useEffect(() => {
    if (!isDragging) return;
    const onMove = (e: PointerEvent) => {
      const d = dragRef.current;
      if (!d) return;
      const dxPct = ((e.clientX - d.startX) / d.rectW) * 100;
      const dyPct = ((e.clientY - d.startY) / d.rectH) * 100;
      if (d.target === "logo") {
        setLogoPosX(Number(Math.max(4, Math.min(96, d.origX + dxPct)).toFixed(1)));
        setLogoPosY(Number(Math.max(4, Math.min(96, d.origY + dyPct)).toFixed(1)));
      } else if (d.target === "photo") {
        setPhotoAdj((p) => ({
          ...p,
          offset_x: Number(Math.max(-80, Math.min(80, d.origX + dxPct)).toFixed(1)),
          offset_y: Number(Math.max(-80, Math.min(80, d.origY + dyPct)).toFixed(1)),
        }));
      } else {
        setTextLayers((prev) =>
          prev.map((l) =>
            l.id === d.target
              ? {
                  ...l,
                  pos_x: Number(Math.max(0, Math.min(100, d.origX + dxPct)).toFixed(1)),
                  pos_y: Number(Math.max(0, Math.min(100, d.origY + dyPct)).toFixed(1)),
                }
              : l
          )
        );
      }
    };
    const onUp = () => {
      dragRef.current = null;
      setIsDragging(false);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  }, [isDragging]);

  // Export via FFmpeg HarfBuzz backend endpoint (/api/photo-editor/export-text-photo)
  const handleExportTextPhoto = async () => {
    if (!photo) {
      showToast("Upload a photo first before exporting");
      return;
    }
    setIsExporting(true);
    try {
      const fd = new FormData();
      const activeFile = photo.useEnhanced && photo.enhancedFile ? photo.enhancedFile : photo.originalFile;
      fd.append("photo", activeFile);
      fd.append(
        "config_json",
        JSON.stringify({
          resolution: exportResolution,
          aspect_ratio: aspectRatio,
          format: exportFormat,
          photo: photoAdj,
          text_layers: textLayers,
          logo: {
            visible: showLogo,
            text: logoText,
            font_style: "serif_italic",
            font_size: logoSize,
            color: "#FFFFFF",
            opacity: logoOpacity,
            rotation: 0,
            shadow: 0.78,
            bg_pill: false,
            pos_x: logoPosX,
            pos_y: logoPosY,
          },
        })
      );

      const res = await fetch(`${API_BASE}/api/photo-editor/export-text-photo`, {
        method: "POST",
        body: fd,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Export failed (${res.status})`);
      }
      const savedPath = res.headers.get("X-Saved-Path");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `The_Black_Hart_Sinhala_Photo_${exportResolution.toUpperCase()}.${exportFormat}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 3000);
      showToast(
        savedPath
          ? `Exported HarfBuzz Sinhala Photo (${exportResolution.toUpperCase()}) & saved to Downloads!`
          : `Exported HarfBuzz Sinhala Photo (${exportResolution.toUpperCase()})!`
      );
    } catch (err: any) {
      showToast(`Export error: ${err?.message || "Unknown error"}`);
    } finally {
      setIsExporting(false);
    }
  };

  const filteredFonts = useMemo(() => {
    const q = fontSearch.trim().toLowerCase();
    if (!q) return installedFonts;
    return installedFonts.filter(
      (f) =>
        f.family.toLowerCase().includes(q) ||
        f.label.toLowerCase().includes(q) ||
        (f.style_tag || "").toLowerCase().includes(q)
    );
  }, [installedFonts, fontSearch]);

  const activePhotoSrc = photo
    ? photo.useEnhanced && !showOriginalCompare && photo.enhancedUrl
      ? photo.enhancedUrl
      : photo.originalUrl
    : null;

  const stageAspectStyle = useMemo((): React.CSSProperties => {
    if (aspectRatio === "9:16") return { aspectRatio: "9 / 16", height: "66vh", maxHeight: "680px" };
    if (aspectRatio === "4:5") return { aspectRatio: "4 / 5", height: "64vh", maxHeight: "650px" };
    if (aspectRatio === "1:1") return { aspectRatio: "1 / 1", height: "60vh", maxHeight: "600px" };
    if (photo && photo.width > 0 && photo.height > 0) {
      const r = photo.width / photo.height;
      return r >= 1
        ? { aspectRatio: `${photo.width} / ${photo.height}`, width: "min(90%, 660px)" }
        : { aspectRatio: `${photo.width} / ${photo.height}`, height: "64vh", maxHeight: "660px" };
    }
    return { aspectRatio: "9 / 16", height: "66vh", maxHeight: "680px" };
  }, [aspectRatio, photo]);

  const buildTextCss = (layer: SinhalaTextLayer): React.CSSProperties => {
    const fontEntry = installedFonts.find((f) => f.family === layer.font_family);
    const hasRealBold =
      !fontEntry ||
      fontEntry.source === "system" ||
      Boolean(fontEntry.bold_url) ||
      (fontEntry.subfamily || "").toLowerCase().includes("bold") ||
      fontEntry.family.toLowerCase().includes("bold");
    const fontWeight =
      layer.bold && hasRealBold && !layer.font_family.toLowerCase().includes("regular") ? 700 : 400;
    const effColor = applyBrightnessToHex(layer.color, layer.font_brightness);
    const fontSizePx = Math.max(8, Number((layer.font_size * liveScale).toFixed(2)));
    const isHardOutline = layer.outline_width > 2.2;
    const shY = Math.max(0.8, Number((layer.shadow_depth * 1.1 * liveScale).toFixed(1)));
    const shBlur = Math.max(2, Number(((3.2 + layer.shadow_depth * 2.1) * liveScale * 1.35).toFixed(1)));
    const glowBoost = Math.max(0, Math.min(1, layer.font_brightness - 1.0));
    const glowShadow =
      glowBoost > 0.03
        ? `0 0 ${Math.max(3, Number(((5 + glowBoost * 9) * liveScale * 1.8).toFixed(1)))}px ${effColor}, `
        : "";
    const baseShadow = isHardOutline
      ? `0 ${shY}px ${shBlur}px rgba(0,0,0,0.95), -1px -1px 0 rgba(0,0,0,0.9), 1px -1px 0 rgba(0,0,0,0.9), -1px 1px 0 rgba(0,0,0,0.9), 1px 1px 0 rgba(0,0,0,0.9)`
      : layer.shadow_depth > 0.1
        ? `0 ${shY}px ${shBlur}px rgba(0,0,0,0.72), 0 0 ${Math.max(4, Number((shBlur * 1.6).toFixed(1)))}px rgba(0,0,0,0.45)`
        : "none";
    const textShadow =
      baseShadow === "none" ? glowShadow.replace(/,\s*$/, "") || "none" : `${glowShadow}${baseShadow}`;
    const stroke =
      layer.font_thickness > 0.05 && !isHardOutline
        ? `${(layer.font_thickness * 1.6 * liveScale).toFixed(2)}px ${effColor}`
        : undefined;

    return {
      fontFamily: `"${layer.font_family}", "Nirmala UI", "Iskoola Pota", sans-serif`,
      fontSize: `${fontSizePx}px`,
      fontWeight,
      fontStyle: layer.italic ? "italic" : "normal",
      color: effColor,
      opacity: layer.opacity,
      textShadow,
      WebkitTextStroke: stroke,
      paintOrder: "stroke fill",
      textAlign: layer.align,
      lineHeight: 1.35,
      whiteSpace: "pre-wrap",
    };
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col lg:flex-row lg:overflow-hidden">
      {/* LEFT INSPECTOR SIDEBAR */}
      <aside className="flex w-full shrink-0 flex-col border-b border-zinc-800/80 bg-zinc-900/40 lg:min-h-0 lg:w-[320px] xl:w-[375px] lg:border-b-0 lg:border-r">
        <div className="grid grid-cols-3 gap-1 border-b border-zinc-800/80 bg-zinc-950/80 p-1.5">
          <button
            type="button"
            onClick={() => setActiveTab("text")}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition-colors ${
              activeTab === "text"
                ? "bg-zinc-800 text-white shadow-sm"
                : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
            }`}
          >
            <Type className={`h-3.5 w-3.5 ${activeTab === "text" ? "text-amber-400" : ""}`} />
            Sinhala Text
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("fonts")}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition-colors ${
              activeTab === "fonts"
                ? "bg-zinc-800 text-white shadow-sm"
                : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
            }`}
          >
            <Sparkles className={`h-3.5 w-3.5 ${activeTab === "fonts" ? "text-amber-400" : ""}`} />
            Fonts ({installedFonts.length})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("photo")}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-semibold transition-colors ${
              activeTab === "photo"
                ? "bg-zinc-800 text-white shadow-sm"
                : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
            }`}
          >
            <Sliders className={`h-3.5 w-3.5 ${activeTab === "photo" ? "text-amber-400" : ""}`} />
            Photo &amp; AI
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-4">
          {activeTab === "text" && (
            <>
              {/* Quick Photo Upload Banner if no photo yet */}
              {!photo && (
                <label
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    const f = e.dataTransfer.files?.[0];
                    if (f) handleSelectPhoto(f);
                  }}
                  className="flex cursor-pointer flex-col items-center justify-center rounded-2xl border border-dashed border-amber-400/50 bg-amber-400/5 px-4 py-4 text-center transition hover:bg-amber-400/10"
                >
                  <Upload className="mb-1 h-5 w-5 text-amber-400" />
                  <span className="text-xs font-extrabold text-amber-200">Upload Any Photo First</span>
                  <span className="mt-0.5 text-[10px] text-zinc-400">
                    Drag &amp; drop or click to choose an image
                  </span>
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) handleSelectPhoto(f);
                      e.target.value = "";
                    }}
                  />
                </label>
              )}

              {/* Sinhala Text Input & Multi-Layer Controls */}
              {selectedLayer && (
                <div className="rounded-2xl border border-zinc-800 bg-zinc-950/90 p-3.5 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-extrabold text-amber-300">
                      Sinhala Text Content
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={handleAddTextLayer}
                        title="Add another Sinhala text layer"
                        className="inline-flex items-center gap-1 rounded-lg bg-amber-400/20 border border-amber-400/40 px-2 py-0.5 text-[10px] font-bold text-amber-200 hover:bg-amber-400/30"
                      >
                        <Plus className="h-3 w-3" />
                        Add Text
                      </button>
                      <button
                        type="button"
                        onClick={handleDuplicateSelectedLayer}
                        title="Duplicate selected text layer"
                        className="rounded-lg border border-zinc-700 bg-zinc-900 p-1 text-zinc-300 hover:text-white"
                      >
                        <Copy className="h-3 w-3" />
                      </button>
                    </div>
                  </div>

                  <textarea
                    rows={3}
                    value={selectedLayer.text}
                    onChange={(e) => updateSelectedLayer((l) => ({ ...l, text: e.target.value }))}
                    placeholder="Type or paste Sinhala Unicode text here..."
                    className="w-full rounded-xl border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white focus:border-amber-400 focus:outline-none"
                  />

                  {/* Active Font Shortcut Pill */}
                  <button
                    type="button"
                    onClick={() => setActiveTab("fonts")}
                    className="flex w-full items-center justify-between rounded-xl border border-zinc-800 bg-zinc-900/90 px-3 py-2 text-left transition hover:border-amber-400/60"
                  >
                    <div className="min-w-0">
                      <div className="text-[10px] text-zinc-400">Selected Font</div>
                      <div className="truncate text-xs font-bold text-amber-300">
                        {selectedLayer.font_family}
                      </div>
                    </div>
                    <span className="rounded-lg bg-amber-400/15 px-2 py-1 text-[10px] font-bold text-amber-300">
                      Change Font →
                    </span>
                  </button>

                  {/* Video Editor Style Presets */}
                  <div>
                    <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-zinc-400">
                      Video Editor Style Presets
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      {VIDEO_EDITOR_STYLE_PRESETS.map((preset) => (
                        <button
                          key={preset.id}
                          type="button"
                          onClick={() => {
                            updateSelectedLayer((l) => ({
                              ...l,
                              color: preset.color,
                              outline_width: preset.outline_width,
                              shadow_depth: preset.shadow_depth,
                              font_thickness: preset.font_thickness,
                              font_brightness: preset.font_brightness,
                              bold: preset.bold,
                              italic: preset.italic,
                            }));
                            showToast(`Applied style: ${preset.label}`);
                          }}
                          className="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-left text-[11px] font-bold text-zinc-200 transition hover:border-amber-400 hover:text-white"
                        >
                          <span
                            className={`h-3 w-3 shrink-0 rounded-full bg-gradient-to-br ${preset.badgeColor}`}
                          />
                          <span className="truncate">{preset.label}</span>
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Color, Align, Bold/Italic */}
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                    <div className="flex items-center gap-1.5">
                      {["#FFFFFF", "#FFFBEB", "#FACC15", "#22D3EE", "#FDA4AF", "#111111"].map((hex) => (
                        <button
                          key={hex}
                          type="button"
                          onClick={() => updateSelectedLayer((l) => ({ ...l, color: hex }))}
                          className={`h-5 w-5 rounded-full border ${
                            selectedLayer.color.toUpperCase() === hex
                              ? "border-amber-400 scale-110"
                              : "border-zinc-600"
                          }`}
                          style={{ backgroundColor: hex }}
                        />
                      ))}
                      <input
                        type="color"
                        value={selectedLayer.color}
                        onChange={(e) => updateSelectedLayer((l) => ({ ...l, color: e.target.value }))}
                        className="h-5 w-6 cursor-pointer rounded border border-zinc-700 bg-transparent"
                      />
                    </div>

                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => updateSelectedLayer((l) => ({ ...l, bold: !l.bold }))}
                        className={`rounded border px-2 py-0.5 text-xs font-black ${
                          selectedLayer.bold
                            ? "border-amber-400 bg-amber-400/20 text-amber-300"
                            : "border-zinc-700 bg-zinc-900 text-zinc-400"
                        }`}
                      >
                        B
                      </button>
                      <button
                        type="button"
                        onClick={() => updateSelectedLayer((l) => ({ ...l, italic: !l.italic }))}
                        className={`rounded border px-2 py-0.5 text-xs italic font-bold ${
                          selectedLayer.italic
                            ? "border-amber-400 bg-amber-400/20 text-amber-300"
                            : "border-zinc-700 bg-zinc-900 text-zinc-400"
                        }`}
                      >
                        I
                      </button>
                      {(
                        [
                          { id: "left", Icon: AlignLeft },
                          { id: "center", Icon: AlignCenter },
                          { id: "right", Icon: AlignRight },
                        ] as const
                      ).map(({ id, Icon }) => (
                        <button
                          key={id}
                          type="button"
                          onClick={() => updateSelectedLayer((l) => ({ ...l, align: id }))}
                          className={`rounded border p-1 ${
                            selectedLayer.align === id
                              ? "border-amber-400 bg-amber-400/20 text-amber-300"
                              : "border-zinc-700 bg-zinc-900 text-zinc-400"
                          }`}
                        >
                          <Icon className="h-3 w-3" />
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Typography & Calligraphy Glow Sliders */}
                  <div className="space-y-2.5 pt-1">
                    <div>
                      <div className="mb-0.5 flex justify-between text-[10px]">
                        <span className="text-zinc-400">Font Size</span>
                        <span className="font-mono text-amber-300">{selectedLayer.font_size}px</span>
                      </div>
                      <input
                        type="range"
                        min="18"
                        max="150"
                        step="1"
                        value={selectedLayer.font_size}
                        onChange={(e) =>
                          updateSelectedLayer((l) => ({ ...l, font_size: parseInt(e.target.value, 10) }))
                        }
                        className="w-full accent-amber-400"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-2.5">
                      <div>
                        <div className="mb-0.5 flex justify-between text-[10px]">
                          <span className="text-zinc-400">Glow / Brightness</span>
                          <span className="font-mono text-zinc-200">{selectedLayer.font_brightness.toFixed(2)}x</span>
                        </div>
                        <input
                          type="range"
                          min="0.5"
                          max="2.0"
                          step="0.05"
                          value={selectedLayer.font_brightness}
                          onChange={(e) =>
                            updateSelectedLayer((l) => ({
                              ...l,
                              font_brightness: parseFloat(e.target.value),
                            }))
                          }
                          className="w-full accent-amber-400"
                        />
                      </div>
                      <div>
                        <div className="mb-0.5 flex justify-between text-[10px]">
                          <span className="text-zinc-400">Shadow Depth</span>
                          <span className="font-mono text-zinc-200">{selectedLayer.shadow_depth.toFixed(1)}</span>
                        </div>
                        <input
                          type="range"
                          min="0"
                          max="8"
                          step="0.2"
                          value={selectedLayer.shadow_depth}
                          onChange={(e) =>
                            updateSelectedLayer((l) => ({
                              ...l,
                              shadow_depth: parseFloat(e.target.value),
                            }))
                          }
                          className="w-full accent-amber-400"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2.5">
                      <div>
                        <div className="mb-0.5 flex justify-between text-[10px]">
                          <span className="text-zinc-400">Outline Width</span>
                          <span className="font-mono text-zinc-200">{selectedLayer.outline_width.toFixed(1)}</span>
                        </div>
                        <input
                          type="range"
                          min="0"
                          max="6"
                          step="0.2"
                          value={selectedLayer.outline_width}
                          onChange={(e) =>
                            updateSelectedLayer((l) => ({
                              ...l,
                              outline_width: parseFloat(e.target.value),
                            }))
                          }
                          className="w-full accent-sky-400"
                        />
                      </div>
                      <div>
                        <div className="mb-0.5 flex justify-between text-[10px]">
                          <span className="text-zinc-400">Stroke Thickness</span>
                          <span className="font-mono text-zinc-200">{selectedLayer.font_thickness.toFixed(1)}</span>
                        </div>
                        <input
                          type="range"
                          min="0"
                          max="3"
                          step="0.1"
                          value={selectedLayer.font_thickness}
                          onChange={(e) =>
                            updateSelectedLayer((l) => ({
                              ...l,
                              font_thickness: parseFloat(e.target.value),
                            }))
                          }
                          className="w-full accent-sky-400"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2.5">
                      <div>
                        <div className="mb-0.5 flex justify-between text-[10px]">
                          <span className="text-zinc-400">Rotation</span>
                          <span className="font-mono text-zinc-200">{selectedLayer.rotation}°</span>
                        </div>
                        <input
                          type="range"
                          min="-45"
                          max="45"
                          step="1"
                          value={selectedLayer.rotation}
                          onChange={(e) =>
                            updateSelectedLayer((l) => ({
                              ...l,
                              rotation: parseInt(e.target.value, 10),
                            }))
                          }
                          className="w-full accent-amber-400"
                        />
                      </div>
                      <div>
                        <div className="mb-0.5 flex justify-between text-[10px]">
                          <span className="text-zinc-400">Opacity</span>
                          <span className="font-mono text-zinc-200">{Math.round(selectedLayer.opacity * 100)}%</span>
                        </div>
                        <input
                          type="range"
                          min="0.1"
                          max="1.0"
                          step="0.02"
                          value={selectedLayer.opacity}
                          onChange={(e) =>
                            updateSelectedLayer((l) => ({
                              ...l,
                              opacity: parseFloat(e.target.value),
                            }))
                          }
                          className="w-full accent-amber-400"
                        />
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* The_Black Hart 🖤 Watermark Quick Toggle */}
              <div className="rounded-2xl border border-zinc-800 bg-zinc-950/80 p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-zinc-200">Watermark Logo</span>
                  <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] font-bold text-amber-300">
                    <input
                      type="checkbox"
                      checked={showLogo}
                      onChange={(e) => setShowLogo(e.target.checked)}
                      className="accent-amber-400"
                    />
                    Show
                  </label>
                </div>
                {showLogo && (
                  <div className="space-y-2">
                    <input
                      type="text"
                      value={logoText}
                      onChange={(e) => setLogoText(e.target.value)}
                      className="w-full rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-xs text-white focus:border-amber-400 focus:outline-none"
                    />
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <div className="flex justify-between text-[10px] text-zinc-400">
                          <span>Size</span>
                          <span className="font-mono">{logoSize}px</span>
                        </div>
                        <input
                          type="range"
                          min="16"
                          max="80"
                          value={logoSize}
                          onChange={(e) => setLogoSize(parseInt(e.target.value, 10))}
                          className="w-full accent-amber-400"
                        />
                      </div>
                      <div>
                        <div className="flex justify-between text-[10px] text-zinc-400">
                          <span>Opacity</span>
                          <span className="font-mono">{Math.round(logoOpacity * 100)}%</span>
                        </div>
                        <input
                          type="range"
                          min="0.15"
                          max="1"
                          step="0.05"
                          value={logoOpacity}
                          onChange={(e) => setLogoOpacity(parseFloat(e.target.value))}
                          className="w-full accent-amber-400"
                        />
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </>
          )}

          {activeTab === "fonts" && (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
                  <input
                    type="text"
                    value={fontSearch}
                    onChange={(e) => setFontSearch(e.target.value)}
                    placeholder="Search Sinhala fonts..."
                    className="w-full rounded-xl border border-zinc-800 bg-zinc-950 pl-8 pr-3 py-1.5 text-xs text-white placeholder-zinc-500 focus:border-amber-400 focus:outline-none"
                  />
                </div>
                <label className="inline-flex cursor-pointer items-center gap-1 rounded-xl border border-amber-400/40 bg-amber-400/15 px-2.5 py-1.5 text-[11px] font-bold text-amber-200 hover:bg-amber-400/25">
                  {isUploadingFont ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Upload className="h-3.5 w-3.5" />
                  )}
                  Add Font
                  <input
                    type="file"
                    accept=".ttf,.otf"
                    disabled={isUploadingFont}
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) handleUploadCustomFont(f);
                      e.target.value = "";
                    }}
                  />
                </label>
              </div>

              <label className="flex cursor-pointer items-center justify-between rounded-xl border border-zinc-800 bg-zinc-950/70 px-3 py-1.5 text-[11px] text-zinc-300">
                <span>Auto-apply studio calligraphy profile per font</span>
                <input
                  type="checkbox"
                  checked={autoApplyFontProfile}
                  onChange={(e) => setAutoApplyFontProfile(e.target.checked)}
                  className="accent-amber-400"
                />
              </label>

              {/* Installed Video Editor Fonts Gallery */}
              <div className="space-y-2">
                {filteredFonts.map((font) => {
                  const isActive = selectedLayer?.font_family === font.family;
                  const sampleLine = (
                    selectedLayer?.text ||
                    font.sample_si ||
                    "තවමත් මං ඔය ඇස් වල"
                  ).split("\n")[0];
                  const sampleSegs = segmentSinhalaForPreview(sampleLine, font);
                  return (
                    <button
                      key={`${font.family}-${font.filename}`}
                      type="button"
                      onClick={() => handleSelectFont(font)}
                      className={`w-full rounded-xl border p-2.5 text-left transition ${
                        isActive
                          ? "border-amber-400 bg-amber-400/15 shadow ring-1 ring-amber-400/40"
                          : "border-zinc-800 bg-zinc-950/80 hover:border-zinc-600"
                      }`}
                    >
                      <div className="mb-1 flex items-center justify-between gap-2">
                        <span className="truncate text-[11px] font-bold text-white">
                          {font.family}
                        </span>
                        <span
                          className={`shrink-0 rounded px-1.5 py-0.5 text-[9px] font-bold ${
                            font.encoding === "wijesekara_fm"
                              ? "bg-amber-500/20 text-amber-300"
                              : "bg-sky-500/20 text-sky-300"
                          }`}
                        >
                          {font.encoding === "wijesekara_fm" ? "FM Wijesekara" : "Unicode"}
                        </span>
                      </div>
                      <div
                        className="truncate text-lg text-zinc-100"
                        style={{
                          fontFamily: `"${font.family}", "Nirmala UI", sans-serif`,
                        }}
                      >
                        {sampleSegs.map((seg, si) => (
                          <span
                            key={si}
                            style={
                              seg.kind === "emoji"
                                ? { fontFamily: '"Segoe UI Emoji", "Apple Color Emoji", sans-serif' }
                                : seg.kind === "punct"
                                  ? { fontFamily: 'Georgia, "Segoe UI", sans-serif' }
                                  : undefined
                            }
                          >
                            {seg.text}
                          </span>
                        ))}
                      </div>
                    </button>
                  );
                })}
                {filteredFonts.length === 0 && (
                  <div className="py-8 text-center text-xs text-zinc-500">
                    No matching fonts found.
                  </div>
                )}
              </div>
            </div>
          )}

          {activeTab === "photo" && (
            <div className="space-y-3.5">
              {/* Upload / Replace Single Photo */}
              <div className="rounded-2xl border border-zinc-800 bg-zinc-950/90 p-3.5 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-extrabold text-amber-300">Background Photo</span>
                  {photo && (
                    <span className="font-mono text-[10px] text-zinc-400">
                      {photo.width}×{photo.height}
                    </span>
                  )}
                </div>

                {photo ? (
                  <div className="space-y-2">
                    <div className="flex items-center gap-3">
                      <img
                        src={activePhotoSrc || ""}
                        alt="Uploaded"
                        className="h-16 w-16 rounded-xl border border-zinc-700 object-cover"
                      />
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="truncate text-xs font-bold text-white">
                          {photo.originalFile.name}
                        </div>
                        {photo.enhancedDims && (
                          <div className="text-[10px] font-semibold text-emerald-300">
                            Enhanced: {photo.enhancedDims}
                          </div>
                        )}
                        <div className="flex flex-wrap gap-1">
                          <button
                            type="button"
                            disabled={isEnhancing}
                            onClick={handleAiEnhancePhoto}
                            className="inline-flex items-center gap-1 rounded-lg bg-violet-500/25 border border-violet-400/50 px-2 py-1 text-[10px] font-bold text-violet-200 hover:bg-violet-500/35 disabled:opacity-45"
                          >
                            {isEnhancing ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <Wand2 className="h-3 w-3" />
                            )}
                            AI Enhance
                          </button>
                          {photo.enhancedUrl && (
                            <button
                              type="button"
                              onClick={() => setShowOriginalCompare((p) => !p)}
                              className="rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-1 text-[10px] font-semibold text-zinc-300 hover:text-white"
                            >
                              {showOriginalCompare ? "Show Enhanced" : "Compare"}
                            </button>
                          )}
                          <label className="cursor-pointer rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-1 text-[10px] font-semibold text-zinc-300 hover:text-white">
                            Replace
                            <input
                              type="file"
                              accept="image/*"
                              className="hidden"
                              onChange={(e) => {
                                const f = e.target.files?.[0];
                                if (f) handleSelectPhoto(f);
                                e.target.value = "";
                              }}
                            />
                          </label>
                        </div>
                      </div>
                    </div>
                  </div>
                ) : (
                  <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-zinc-700 bg-zinc-900/60 py-6 text-center hover:border-amber-400/60">
                    <ImageIcon className="mb-1.5 h-5 w-5 text-amber-400" />
                    <span className="text-xs font-bold text-zinc-200">Click to Upload Photo</span>
                    <input
                      type="file"
                      accept="image/*"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleSelectPhoto(f);
                        e.target.value = "";
                      }}
                    />
                  </label>
                )}
              </div>

              {/* Aspect Ratio Picker */}
              <div className="rounded-2xl border border-zinc-800 bg-zinc-950/90 p-3.5 space-y-2">
                <div className="text-xs font-extrabold text-white">Canvas Aspect Ratio</div>
                <div className="grid grid-cols-4 gap-1.5">
                  {(
                    [
                      { id: "original", label: "Original" },
                      { id: "9:16", label: "9:16" },
                      { id: "4:5", label: "4:5" },
                      { id: "1:1", label: "1:1" },
                    ] as { id: AspectRatioKey; label: string }[]
                  ).map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => setAspectRatio(r.id)}
                      className={`rounded-lg border py-1.5 text-[11px] font-bold transition ${
                        aspectRatio === r.id
                          ? "border-amber-400 bg-amber-400/20 text-amber-200"
                          : "border-zinc-800 bg-zinc-900 text-zinc-400 hover:text-white"
                      }`}
                    >
                      {r.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Photo Framing, Mood Darken & Color Adjustments */}
              <div className="rounded-2xl border border-zinc-800 bg-zinc-950/90 p-3.5 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-extrabold text-white">Photo Framing &amp; Mood</span>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => setPhotoAdj((p) => ({ ...p, flip_h: !p.flip_h }))}
                      title="Flip Horizontally"
                      className={`rounded border px-2 py-0.5 text-[10px] ${
                        photoAdj.flip_h
                          ? "border-amber-400 bg-amber-400/20 text-amber-300"
                          : "border-zinc-700 bg-zinc-900 text-zinc-300"
                      }`}
                    >
                      <FlipHorizontal2 className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setPhotoAdj({ ...DEFAULT_PHOTO_ADJ })}
                      className="inline-flex items-center gap-1 rounded border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[10px] text-zinc-300 hover:text-white"
                    >
                      <RotateCcw className="h-2.5 w-2.5" />
                      Reset
                    </button>
                  </div>
                </div>

                {[
                  { key: "dark_overlay" as const, label: "Dark Tint (Text Pop)", min: 0, max: 0.75, step: 0.02, fmt: (v: number) => `${Math.round(v * 100)}%` },
                  { key: "scale" as const, label: "Zoom", min: 0.5, max: 3.0, step: 0.02, fmt: (v: number) => `${v.toFixed(2)}x` },
                  { key: "brightness" as const, label: "Brightness", min: 0.4, max: 1.7, step: 0.02, fmt: (v: number) => `${Math.round(v * 100)}%` },
                  { key: "contrast" as const, label: "Contrast", min: 0.5, max: 1.8, step: 0.02, fmt: (v: number) => `${Math.round(v * 100)}%` },
                  { key: "saturation" as const, label: "Saturation", min: 0.0, max: 2.0, step: 0.02, fmt: (v: number) => `${Math.round(v * 100)}%` },
                  { key: "blur" as const, label: "Background Blur", min: 0, max: 16, step: 0.5, fmt: (v: number) => `${v.toFixed(1)}px` },
                ].map((c) => (
                  <div key={c.key}>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">{c.label}</span>
                      <span className="font-mono text-zinc-200">{c.fmt(photoAdj[c.key])}</span>
                    </div>
                    <input
                      type="range"
                      min={c.min}
                      max={c.max}
                      step={c.step}
                      value={photoAdj[c.key]}
                      onChange={(e) => setPhotoAdj((p) => ({ ...p, [c.key]: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                ))}

                <label className="flex cursor-pointer items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/70 px-2.5 py-1.5 text-[11px] font-semibold text-zinc-300">
                  <span>Cinematic Dark Vignette</span>
                  <input
                    type="checkbox"
                    checked={photoAdj.vignette}
                    onChange={(e) => setPhotoAdj((p) => ({ ...p, vignette: e.target.checked }))}
                    className="accent-amber-400"
                  />
                </label>
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* CENTER INTERACTIVE LIVE PHOTO + SINHALA CALLIGRAPHY STAGE */}
      <main className="nle-stage-grid relative flex min-h-0 min-w-0 flex-1 flex-col items-center justify-between overflow-hidden p-3 sm:p-4">
        <div className="flex flex-wrap items-center justify-center gap-2 rounded-xl border border-zinc-800/80 bg-zinc-900/80 px-3 py-1.5 text-[11px] text-zinc-300 shadow backdrop-blur-md">
          <span className="font-semibold text-amber-300">
            Sinhala Text Studio · HarfBuzz Calligraphy Export
          </span>
          <span className="text-zinc-600">•</span>
          <span className="inline-flex items-center gap-1 text-zinc-400">
            <Move className="h-3 w-3" /> Drag Text, Logo or Photo
          </span>
          <span className="text-zinc-600">•</span>
          <span className="inline-flex items-center gap-1 text-zinc-400">
            <ZoomIn className="h-3 w-3" /> Scroll to Resize / Zoom
          </span>
        </div>

        <div className="relative my-3 flex min-h-[360px] sm:min-h-[440px] lg:min-h-0 flex-1 w-full items-center justify-center">
          <div
            ref={stageRef}
            onPointerDown={(e) => startDrag("photo", e)}
            onWheel={(e) => {
              e.preventDefault();
              if (selectedId === "photo") {
                setPhotoAdj((p) => ({
                  ...p,
                  scale: Number(Math.max(0.5, Math.min(3.0, p.scale + (e.deltaY < 0 ? 0.05 : -0.05))).toFixed(2)),
                }));
              } else if (selectedId === "logo") {
                setLogoSize((s) => Math.max(16, Math.min(90, s + (e.deltaY < 0 ? 2 : -2))));
              } else {
                updateSelectedLayer((l) => ({
                  ...l,
                  font_size: Math.max(18, Math.min(150, l.font_size + (e.deltaY < 0 ? 2 : -2))),
                }));
              }
            }}
            style={stageAspectStyle}
            className="relative overflow-hidden rounded-2xl border border-zinc-700/80 bg-zinc-900 shadow-[0_20px_60px_rgba(0,0,0,0.85)] select-none cursor-grab active:cursor-grabbing"
          >
            {/* Background Photo Layer */}
            {activePhotoSrc ? (
              <img
                src={activePhotoSrc}
                alt="Canvas Background"
                draggable={false}
                className="pointer-events-none h-full w-full object-cover"
                style={{
                  transform: `translate(${photoAdj.offset_x}%, ${photoAdj.offset_y}%) scale(${photoAdj.scale}) rotate(${photoAdj.rotation}deg) scaleX(${photoAdj.flip_h ? -1 : 1})`,
                  filter: `brightness(${photoAdj.brightness}) contrast(${photoAdj.contrast}) saturate(${photoAdj.saturation})${photoAdj.blur > 0.1 ? ` blur(${(photoAdj.blur * liveScale).toFixed(1)}px)` : ""}`,
                }}
              />
            ) : (
              <label
                onClick={(e) => e.stopPropagation()}
                onPointerDown={(e) => e.stopPropagation()}
                className="flex h-full w-full cursor-pointer flex-col items-center justify-center bg-gradient-to-b from-zinc-800 via-zinc-900 to-black p-6 text-center"
              >
                <Upload className="mb-2 h-8 w-8 text-amber-400" />
                <span className="text-sm font-extrabold text-white">Upload Any Photo</span>
                <span className="mt-1 text-xs text-zinc-400">
                  Add Sinhala quotes &amp; calligraphy using all Video Editor fonts
                </span>
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleSelectPhoto(f);
                    e.target.value = "";
                  }}
                />
              </label>
            )}

            {/* Dark Mood Tint */}
            {photoAdj.dark_overlay > 0.01 && (
              <div
                className="pointer-events-none absolute inset-0 bg-black"
                style={{ opacity: photoAdj.dark_overlay }}
              />
            )}

            {/* Vignette */}
            {photoAdj.vignette && (
              <div
                className="pointer-events-none absolute inset-0"
                style={{
                  background: "radial-gradient(circle, rgba(0,0,0,0) 45%, rgba(0,0,0,0.72) 100%)",
                }}
              />
            )}

            {/* Live Draggable Sinhala Text Layers */}
            {textLayers.map((layer) => {
              if (!layer.visible || !layer.text.trim()) return null;
              const fontEntry = installedFonts.find((f) => f.family === layer.font_family);
              const segs = segmentSinhalaForPreview(layer.text, fontEntry);
              const isSel = selectedId === layer.id;
              // Match backend ASS alignment anchor (\an4 left, \an5 center, \an6 right)
              // and use width: max-content so dragging into the right corner NEVER squishes text!
              const anchorX =
                layer.align === "left" ? "0%" : layer.align === "right" ? "-100%" : "-50%";
              return (
                <div
                  key={layer.id}
                  onPointerDown={(e) => startDrag(layer.id, e)}
                  style={{
                    left: `${layer.pos_x}%`,
                    top: `${layer.pos_y}%`,
                    width: "max-content",
                    maxWidth: "94%",
                    transform: `translate(${anchorX}, -50%) rotate(${layer.rotation}deg)`,
                  }}
                  className={`absolute z-20 cursor-move rounded-lg px-2 py-1 transition-shadow ${
                    isSel ? "ring-1 ring-dashed ring-amber-400/80 bg-black/10" : ""
                  }`}
                >
                  <div style={buildTextCss(layer)}>
                    {segs.map((seg, si) => (
                      <span
                        key={si}
                        style={
                          seg.kind === "emoji"
                            ? {
                                fontFamily: '"Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", sans-serif',
                                fontWeight: 400,
                                WebkitTextStroke: "0px transparent",
                              }
                            : seg.kind === "punct"
                              ? {
                                  fontFamily: 'Georgia, "Segoe UI", "Nirmala UI", sans-serif',
                                }
                              : undefined
                        }
                      >
                        {seg.text}
                      </span>
                    ))}
                  </div>
                </div>
              );
            })}

            {/* Live Draggable Watermark Logo */}
            {showLogo && logoText.trim() && (
              <div
                onPointerDown={(e) => startDrag("logo", e)}
                style={{
                  left: `${logoPosX}%`,
                  top: `${logoPosY}%`,
                  width: "max-content",
                  transform: "translate(-50%, -50%)",
                  fontFamily: 'Georgia, "Times New Roman", serif',
                  fontStyle: "italic",
                  fontSize: `${Math.max(8, Number((logoSize * liveScale).toFixed(1)))}px`,
                  opacity: logoOpacity,
                  textShadow: "0 2px 6px rgba(0,0,0,0.85)",
                }}
                className={`absolute z-20 cursor-move whitespace-nowrap px-1.5 py-0.5 text-white ${
                  selectedId === "logo" ? "rounded ring-1 ring-dashed ring-fuchsia-400" : ""
                }`}
              >
                {logoText}
              </div>
            )}
          </div>
        </div>

        {/* Bottom 9-Point Quick Corner & Edge Snap Bar for Active Text */}
        <div className="flex flex-wrap items-center justify-center gap-1.5">
          {[
            { label: "Top-Left", x: 6, y: 12, align: "left" as const },
            { label: "Top-Center", x: 50, y: 12, align: "center" as const },
            { label: "Top-Right", x: 94, y: 12, align: "right" as const },
            { label: "Center", x: 50, y: 50, align: "center" as const },
            { label: "Bot-Left", x: 6, y: 86, align: "left" as const },
            { label: "Bot-Center", x: 50, y: 86, align: "center" as const },
            { label: "Bot-Right", x: 94, y: 86, align: "right" as const },
          ].map((snap) => (
            <button
              key={snap.label}
              type="button"
              onClick={() =>
                updateSelectedLayer((l) => ({
                  ...l,
                  pos_x: snap.x,
                  pos_y: snap.y,
                  align: snap.align,
                }))
              }
              className="rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-[11px] font-semibold text-zinc-300 hover:border-amber-400 hover:text-amber-300"
            >
              {snap.label}
            </button>
          ))}
        </div>
      </main>

      {/* RIGHT LAYERS & EXPORT PANEL */}
      <aside className="flex w-full shrink-0 flex-col justify-between gap-4 border-t border-zinc-800/80 bg-zinc-900/40 p-4 lg:min-h-0 lg:w-[236px] xl:w-[272px] lg:overflow-y-auto lg:border-l lg:border-t-0">
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-zinc-400">
              <Layers className="h-3.5 w-3.5 text-amber-400" />
              Text Layers ({textLayers.length})
            </span>
            <button
              type="button"
              onClick={handleAddTextLayer}
              className="inline-flex items-center gap-1 rounded-lg bg-amber-400/20 px-2 py-0.5 text-[10px] font-bold text-amber-300 hover:bg-amber-400/30"
            >
              <Plus className="h-3 w-3" />
              New
            </button>
          </div>

          <div className="space-y-1.5 max-h-[260px] overflow-y-auto pr-0.5">
            {textLayers.map((layer, idx) => {
              const isSel = selectedId === layer.id;
              return (
                <div
                  key={layer.id}
                  onClick={() => {
                    setSelectedId(layer.id);
                    setActiveTab("text");
                  }}
                  className={`flex cursor-pointer items-center justify-between gap-2 rounded-xl border px-2.5 py-2 text-xs transition ${
                    isSel
                      ? "border-amber-400 bg-amber-400/15 text-white font-bold"
                      : "border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate">{layer.text || `Text Layer #${idx + 1}`}</div>
                    <div className="truncate text-[9px] text-zinc-400">{layer.font_family}</div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setTextLayers((prev) =>
                          prev.map((item) =>
                            item.id === layer.id ? { ...item, visible: !item.visible } : item
                          )
                        );
                      }}
                      className="rounded p-1 text-zinc-400 hover:text-white"
                      title="Toggle visibility"
                    >
                      {layer.visible ? <Eye className="h-3 w-3" /> : <EyeOff className="h-3 w-3" />}
                    </button>
                    {textLayers.length > 1 && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteLayer(layer.id);
                        }}
                        className="rounded p-1 text-zinc-400 hover:text-red-400"
                        title="Delete layer"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Export Box */}
        <div className="mt-4 rounded-2xl border border-zinc-800 bg-zinc-950/90 p-3.5 space-y-3">
          <div className="text-xs font-extrabold text-amber-300">Export Sinhala Photo</div>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => setExportResolution("hd")}
              className={`rounded-lg border py-1.5 text-[11px] font-bold ${
                exportResolution === "hd"
                  ? "border-amber-400 bg-amber-400/20 text-amber-200"
                  : "border-zinc-800 bg-zinc-900 text-zinc-400"
              }`}
            >
              Full HD
            </button>
            <button
              type="button"
              onClick={() => setExportResolution("4k")}
              className={`rounded-lg border py-1.5 text-[11px] font-bold ${
                exportResolution === "4k"
                  ? "border-amber-400 bg-amber-400/20 text-amber-200"
                  : "border-zinc-800 bg-zinc-900 text-zinc-400"
              }`}
            >
              4K UHD
            </button>
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => setExportFormat("png")}
              className={`rounded-lg border py-1 text-[11px] font-bold ${
                exportFormat === "png"
                  ? "border-emerald-400 bg-emerald-500/20 text-emerald-200"
                  : "border-zinc-800 bg-zinc-900 text-zinc-400"
              }`}
            >
              PNG (Lossless)
            </button>
            <button
              type="button"
              onClick={() => setExportFormat("jpg")}
              className={`rounded-lg border py-1 text-[11px] font-bold ${
                exportFormat === "jpg"
                  ? "border-emerald-400 bg-emerald-500/20 text-emerald-200"
                  : "border-zinc-800 bg-zinc-900 text-zinc-400"
              }`}
            >
              JPG (96% HQ)
            </button>
          </div>
          <button
            type="button"
            disabled={isExporting || !photo}
            onClick={handleExportTextPhoto}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 py-2.5 text-xs font-extrabold text-black shadow-lg shadow-amber-500/20 transition hover:brightness-110 disabled:opacity-45"
          >
            {isExporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
            {isExporting ? "Rendering HarfBuzz PNG..." : "Export & Download"}
          </button>
        </div>
      </aside>
    </div>
  );
}
