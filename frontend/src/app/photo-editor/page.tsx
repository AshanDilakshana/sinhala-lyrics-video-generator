"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import UpdateNotifier from "../../components/UpdateNotifier";
import ComponentsManager from "../../components/ComponentsManager";
import { API_BASE } from "../../lib/apiBase";
import SinhalaTextStudio from "./SinhalaTextStudio";
import {
  ArrowLeft,
  ArrowLeftRight,
  Download,
  Eye,
  FlipHorizontal2,
  Image as ImageIcon,
  Layers,
  LayoutGrid,
  Loader2,
  Move,
  Plus,
  Redo2,
  RotateCcw,
  Sliders,
  Sparkles,
  Trash2,
  Type,
  Undo2,
  Upload,
  Wand2,
  ZoomIn,
} from "lucide-react";

const PHOTO_OVERLAY_STORAGE_KEY = "tk_photo_editor_overlay_settings_v1";

type ActiveLayerId = "photo1" | "photo2" | "logo";
type LeftTab = "photos" | "templates" | "adjust" | "logo";
type EnhancePreset = "natural" | "studio" | "ultra";

interface TemplateCatalogItem {
  id: string;
  name: string;
  category: string;
  description: string;
  is_custom: boolean;
  preview_url: string;
}
type LogoFontStyle =
  | "serif_italic"
  | "serif_bold"
  | "script"
  | "modern_bold"
  | "modern_light"
  | "mono";

interface PhotoLayerConfig {
  offset_x: number; // % of canvas width (-100 .. 100)
  offset_y: number; // % of canvas height (-100 .. 100)
  scale: number; // 0.25 .. 4.0
  rotation: number; // -180 .. 180 deg
  flip_h: boolean;
  brightness: number; // 0.4 .. 1.8
  contrast: number; // 0.4 .. 1.8
  saturation: number; // 0.0 .. 2.2
  warmth: number; // -0.5 .. 0.5
  blur: number; // 0 .. 16
}

interface TemplateConfig {
  invert_mask: boolean;
  offset_y: number; // -35 .. 35 (%)
  edge_shadow: number; // 0 .. 1
  edge_border_px: number; // 0 .. 20
  edge_border_color: string;
  edge_feather: number; // 0 .. 12
}

interface LogoConfig {
  visible: boolean;
  text: string;
  font_style: LogoFontStyle;
  font_size: number; // px at 1080w
  color: string;
  opacity: number; // 0.1 .. 1.0
  rotation: number; // -45 .. 45
  shadow: number; // 0 .. 1
  bg_pill: boolean;
  pos_x: number; // 0 .. 100 (%)
  pos_y: number; // 0 .. 100 (%)
  image_width_px: number; // px at 1080w for custom PNG logo
}

interface EditorSnapshot {
  photo1: PhotoLayerConfig;
  photo2: PhotoLayerConfig;
  template: TemplateConfig;
  logo: LogoConfig;
}

interface LoadedPhotoSlot {
  originalFile: File;
  originalUrl: string;
  originalImg: HTMLImageElement;
  enhancedFile: File | null;
  enhancedUrl: string | null;
  enhancedImg: HTMLImageElement | null;
  useEnhanced: boolean;
  origDims: string;
  enhancedDims: string | null;
}

const DEFAULT_PHOTO_LAYER: PhotoLayerConfig = {
  offset_x: 0,
  offset_y: 0,
  scale: 1.0,
  rotation: 0,
  flip_h: false,
  brightness: 1.0,
  contrast: 1.0,
  saturation: 1.0,
  warmth: 0.0,
  blur: 0.0,
};

const DEFAULT_TEMPLATE: TemplateConfig = {
  invert_mask: false,
  offset_y: 0,
  edge_shadow: 0.55,
  edge_border_px: 0,
  edge_border_color: "#FFFFFF",
  edge_feather: 0,
};

const DEFAULT_LOGO: LogoConfig = {
  visible: true,
  text: "The_Black Hart 🖤",
  font_style: "serif_italic",
  font_size: 44,
  color: "#FFFFFF",
  opacity: 0.92,
  rotation: 0,
  shadow: 0.78,
  bg_pill: false,
  pos_x: 50,
  pos_y: 93,
  image_width_px: 260,
};

const FONT_STYLE_CSS: Record<LogoFontStyle, { css: string; label: string }> = {
  serif_italic: { css: 'italic 500 {size}px Georgia, "Times New Roman", serif', label: "Georgia Serif Italic" },
  serif_bold: { css: '700 {size}px Georgia, "Times New Roman", serif', label: "Georgia Serif Bold" },
  script: { css: 'italic 600 {size}px "Segoe Script", "Brush Script MT", Georgia, cursive', label: "Elegant Script" },
  modern_bold: { css: '800 {size}px "Segoe UI", Arial, sans-serif', label: "Modern Bold Sans" },
  modern_light: { css: '300 {size}px "Segoe UI", Arial, sans-serif', label: "Modern Clean Light" },
  mono: { css: '700 {size}px Consolas, "Courier New", monospace', label: "Classic Mono" },
};

function loadImageElement(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = (err) => reject(err);
    img.src = url;
  });
}

function drawCrispHeartCanvas(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  size: number,
  fillStyle: string
) {
  ctx.save();
  ctx.beginPath();
  const scale = size / 32;
  for (let deg = 0; deg <= 360; deg += 4) {
    const t = (deg * Math.PI) / 180;
    const x = 16 * Math.pow(Math.sin(t), 3);
    const y = -(
      13 * Math.cos(t) -
      5 * Math.cos(2 * t) -
      2 * Math.cos(3 * t) -
      Math.cos(4 * t)
    );
    const px = cx + x * scale;
    const py = cy + y * scale;
    if (deg === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.fillStyle = fillStyle;
  ctx.fill();
  ctx.restore();
}

export default function PhotoEditorPage() {
  const [editorMode, setEditorMode] = useState<"overlay" | "sinhala_text">("overlay");
  const [leftTab, setLeftTab] = useState<LeftTab>("photos");
  const [activeLayer, setActiveLayer] = useState<ActiveLayerId>("photo1");
  const [autoPickLayerOnClick, setAutoPickLayerOnClick] = useState<boolean>(true);
  const [previewBackdrop, setPreviewBackdrop] = useState<"checker" | "dark">("checker");

  const [slot1, setSlot1] = useState<LoadedPhotoSlot | null>(null);
  const [slot2, setSlot2] = useState<LoadedPhotoSlot | null>(null);

  const [photo1Cfg, setPhoto1Cfg] = useState<PhotoLayerConfig>({ ...DEFAULT_PHOTO_LAYER });
  const [photo2Cfg, setPhoto2Cfg] = useState<PhotoLayerConfig>({ ...DEFAULT_PHOTO_LAYER });
  const [templateCfg, setTemplateCfg] = useState<TemplateConfig>({ ...DEFAULT_TEMPLATE });
  const [logoCfg, setLogoCfg] = useState<LogoConfig>({ ...DEFAULT_LOGO });

  const [templateCatalog, setTemplateCatalog] = useState<TemplateCatalogItem[]>([]);
  const [activeTemplateId, setActiveTemplateId] = useState<string>("classic_torn_paper");
  const [templateCategoryFilter, setTemplateCategoryFilter] = useState<string>("All");
  const [customTemplateNameInput, setCustomTemplateNameInput] = useState<string>("");
  const [isUploadingTemplate, setIsUploadingTemplate] = useState<boolean>(false);
  const [customTemplateFile, setCustomTemplateFile] = useState<File | null>(null);
  const [templateImg, setTemplateImg] = useState<HTMLImageElement | null>(null);
  const [templateReady, setTemplateReady] = useState<boolean>(false);

  const [logoImageFile, setLogoImageFile] = useState<File | null>(null);
  const [logoImageEl, setLogoImageEl] = useState<HTMLImageElement | null>(null);

  const [enhancePreset, setEnhancePreset] = useState<EnhancePreset>("studio");
  const [enhanceStrength, setEnhanceStrength] = useState<number>(1.0);
  const [enhancingSlot, setEnhancingSlot] = useState<"photo1" | "photo2" | "both" | null>(null);
  const [showOriginalCompare, setShowOriginalCompare] = useState<boolean>(false);

  const [exportResolution, setExportResolution] = useState<"hd" | "4k">("hd");
  const [exportFormat, setExportFormat] = useState<"png" | "jpg">("png");
  const [isExporting, setIsExporting] = useState<boolean>(false);

  const [toast, setToast] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const hasHydratedOverlayRef = useRef<boolean>(false);
  const savedTemplateIdRef = useRef<string | null>(null);

  // Undo / Redo history for all layer transforms, template & logo configs
  const [undoStack, setUndoStack] = useState<EditorSnapshot[]>([]);
  const [redoStack, setRedoStack] = useState<EditorSnapshot[]>([]);
  const isApplyingHistoryRef = useRef<boolean>(false);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const maskBundleRef = useRef<{
    outer: HTMLCanvasElement;
    top: HTMLCanvasElement;
    bottom: HTMLCanvasElement;
    topBox: [number, number, number, number];
    botBox: [number, number, number, number];
  } | null>(null);
  const dragRef = useRef<{
    layer: ActiveLayerId;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
    rectW: number;
    rectH: number;
    pushedHistory: boolean;
  } | null>(null);
  const [isDraggingCanvas, setIsDraggingCanvas] = useState<boolean>(false);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 3200);
  }, []);

  const currentSnapshot = useCallback(
    (): EditorSnapshot => ({
      photo1: { ...photo1Cfg },
      photo2: { ...photo2Cfg },
      template: { ...templateCfg },
      logo: { ...logoCfg },
    }),
    [photo1Cfg, photo2Cfg, templateCfg, logoCfg]
  );

  const pushUndoSnapshot = useCallback(() => {
    if (isApplyingHistoryRef.current) return;
    const snap = currentSnapshot();
    setUndoStack((prev) => [...prev.slice(-39), snap]);
    setRedoStack([]);
  }, [currentSnapshot]);

  const handleUndo = useCallback(() => {
    setUndoStack((prev) => {
      if (prev.length === 0) return prev;
      const last = prev[prev.length - 1];
      const cur = currentSnapshot();
      setRedoStack((r) => [...r.slice(-39), cur]);
      isApplyingHistoryRef.current = true;
      setPhoto1Cfg(last.photo1);
      setPhoto2Cfg(last.photo2);
      setTemplateCfg(last.template);
      setLogoCfg(last.logo);
      setTimeout(() => {
        isApplyingHistoryRef.current = false;
      }, 0);
      showToast("Undo applied");
      return prev.slice(0, -1);
    });
  }, [currentSnapshot, showToast]);

  const handleRedo = useCallback(() => {
    setRedoStack((prev) => {
      if (prev.length === 0) return prev;
      const next = prev[prev.length - 1];
      const cur = currentSnapshot();
      setUndoStack((u) => [...u.slice(-39), cur]);
      isApplyingHistoryRef.current = true;
      setPhoto1Cfg(next.photo1);
      setPhoto2Cfg(next.photo2);
      setTemplateCfg(next.template);
      setLogoCfg(next.logo);
      setTimeout(() => {
        isApplyingHistoryRef.current = false;
      }, 0);
      showToast("Redo applied");
      return prev.slice(0, -1);
    });
  }, [currentSnapshot, showToast]);

  // Fetch full Template Collection (built-in + saved custom templates) & load default template
  const loadTemplateById = useCallback(
    async (templateId: string, previewUrl?: string, silent = false) => {
      setTemplateReady(false);
      const url = previewUrl
        ? `${API_BASE}${previewUrl}`
        : `${API_BASE}/api/photo-editor/templates/${encodeURIComponent(templateId)}`;
      try {
        const img = await loadImageElement(url);
        setCustomTemplateFile(null);
        setActiveTemplateId(templateId);
        setTemplateImg(img);
        setTemplateReady(true);
        if (!silent) {
          const found = templateCatalog.find((t) => t.id === templateId);
          showToast(`Applied template: ${found?.name || templateId}`);
        }
      } catch {
        setTemplateReady(false);
        showToast("Could not load selected template from backend");
      }
    },
    [showToast, templateCatalog]
  );

  // Restore recently used Photo Editor settings from localStorage on mount
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(PHOTO_OVERLAY_STORAGE_KEY);
      if (raw) {
        const s = JSON.parse(raw);
        if (s && typeof s === "object") {
          if (s.editorMode === "overlay" || s.editorMode === "sinhala_text") {
            setEditorMode(s.editorMode);
          }
          if (s.previewBackdrop === "checker" || s.previewBackdrop === "dark") {
            setPreviewBackdrop(s.previewBackdrop);
          }
          if (typeof s.autoPickLayerOnClick === "boolean") {
            setAutoPickLayerOnClick(s.autoPickLayerOnClick);
          }
          if (s.photo1Cfg && typeof s.photo1Cfg === "object") {
            setPhoto1Cfg({ ...DEFAULT_PHOTO_LAYER, ...s.photo1Cfg });
          }
          if (s.photo2Cfg && typeof s.photo2Cfg === "object") {
            setPhoto2Cfg({ ...DEFAULT_PHOTO_LAYER, ...s.photo2Cfg });
          }
          if (s.templateCfg && typeof s.templateCfg === "object") {
            setTemplateCfg({ ...DEFAULT_TEMPLATE, ...s.templateCfg });
          }
          if (s.logoCfg && typeof s.logoCfg === "object") {
            setLogoCfg({ ...DEFAULT_LOGO, ...s.logoCfg });
          }
          if (typeof s.activeTemplateId === "string" && s.activeTemplateId.trim()) {
            savedTemplateIdRef.current = s.activeTemplateId;
            setActiveTemplateId(s.activeTemplateId);
          }
          if (s.enhancePreset === "natural" || s.enhancePreset === "studio" || s.enhancePreset === "ultra") {
            setEnhancePreset(s.enhancePreset);
          }
          if (typeof s.enhanceStrength === "number") {
            setEnhanceStrength(s.enhanceStrength);
          }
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
      hasHydratedOverlayRef.current = true;
    }
  }, []);

  // Auto-save recent Overlay Photo Editor settings whenever changed
  useEffect(() => {
    if (!hasHydratedOverlayRef.current) return;
    try {
      window.localStorage.setItem(
        PHOTO_OVERLAY_STORAGE_KEY,
        JSON.stringify({
          editorMode,
          previewBackdrop,
          autoPickLayerOnClick,
          photo1Cfg,
          photo2Cfg,
          templateCfg,
          logoCfg,
          activeTemplateId,
          enhancePreset,
          enhanceStrength,
          exportResolution,
          exportFormat,
        })
      );
    } catch {
      // ignore quota errors
    }
  }, [
    editorMode,
    previewBackdrop,
    autoPickLayerOnClick,
    photo1Cfg,
    photo2Cfg,
    templateCfg,
    logoCfg,
    activeTemplateId,
    enhancePreset,
    enhanceStrength,
    exportResolution,
    exportFormat,
  ]);

  useEffect(() => {
    let cancelled = false;
    const initCollection = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/photo-editor/templates`);
        if (res.ok) {
          const data = await res.json();
          const list: TemplateCatalogItem[] = Array.isArray(data.templates) ? data.templates : [];
          if (!cancelled) {
            setTemplateCatalog(list);
          }
          // Restore last used template from collection if still available
          const savedId = savedTemplateIdRef.current;
          const initial = (savedId && list.find((t) => t.id === savedId)) || list[0];
          const initUrl = initial
            ? `${API_BASE}${initial.preview_url}`
            : `${API_BASE}/api/photo-editor/default-template`;
          const img = await loadImageElement(initUrl);
          if (!cancelled) {
            setActiveTemplateId(initial?.id || "classic_torn_paper");
            setTemplateImg(img);
            setTemplateReady(true);
          }
          return;
        }
      } catch {
        // fallback below
      }
      try {
        const img = await loadImageElement(`${API_BASE}/api/photo-editor/default-template`);
        if (!cancelled) {
          setTemplateImg(img);
          setTemplateReady(true);
        }
      } catch {
        if (!cancelled) {
          setTemplateReady(false);
          showToast("Could not load templates from backend (is FastAPI running?)");
        }
      }
    };
    initCollection();
    return () => {
      cancelled = true;
    };
  }, [showToast]);

  // Upload a photo into Slot 1 or Slot 2
  const handleSelectPhotoFile = async (slot: "photo1" | "photo2", file: File) => {
    if (!file.type.startsWith("image/")) {
      showToast("Please select a valid image file (PNG, JPG, WebP)");
      return;
    }
    const url = URL.createObjectURL(file);
    try {
      const img = await loadImageElement(url);
      const entry: LoadedPhotoSlot = {
        originalFile: file,
        originalUrl: url,
        originalImg: img,
        enhancedFile: null,
        enhancedUrl: null,
        enhancedImg: null,
        useEnhanced: false,
        origDims: `${img.naturalWidth}×${img.naturalHeight}`,
        enhancedDims: null,
      };
      if (slot === "photo1") {
        if (slot1?.originalUrl) URL.revokeObjectURL(slot1.originalUrl);
        if (slot1?.enhancedUrl) URL.revokeObjectURL(slot1.enhancedUrl);
        setSlot1(entry);
        // Preserve recent color/tone adjustments while centering the new photo cleanly
        setPhoto1Cfg((prev) => ({ ...prev, offset_x: 0, offset_y: 0, scale: 1.0, rotation: 0 }));
        setActiveLayer("photo1");
      } else {
        if (slot2?.originalUrl) URL.revokeObjectURL(slot2.originalUrl);
        if (slot2?.enhancedUrl) URL.revokeObjectURL(slot2.enhancedUrl);
        setSlot2(entry);
        // Preserve recent color/tone adjustments while centering the new photo cleanly
        setPhoto2Cfg((prev) => ({ ...prev, offset_x: 0, offset_y: 0, scale: 1.0, rotation: 0 }));
        setActiveLayer("photo2");
      }
      showToast(
        `Loaded ${slot === "photo1" ? "Photo 1 (Top Section)" : "Photo 2 (Bottom Section)"} (${img.naturalWidth}×${img.naturalHeight})`
      );
    } catch {
      URL.revokeObjectURL(url);
      showToast("Failed to decode image file");
    }
  };

  // AI Quality Enhancement via /api/photo-editor/enhance
  const runAiEnhanceSingle = async (
    slot: "photo1" | "photo2",
    targetSlot: LoadedPhotoSlot
  ): Promise<boolean> => {
    const formData = new FormData();
    formData.append("image", targetSlot.originalFile);
    formData.append("preset", enhancePreset);
    formData.append("strength", String(enhanceStrength));

    const res = await fetch(`${API_BASE}/api/photo-editor/enhance`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || `Enhance failed (${res.status})`);
    }
    const enhancedDims = res.headers.get("X-Enhanced-Size");
    const blob = await res.blob();
    const enhUrl = URL.createObjectURL(blob);
    const enhImg = await loadImageElement(enhUrl);
    const enhFile = new File([blob], `enhanced_${targetSlot.originalFile.name.replace(/\.[^.]+$/, "")}.png`, {
      type: "image/png",
    });

    const updater = (prev: LoadedPhotoSlot | null): LoadedPhotoSlot | null => {
      if (!prev) return prev;
      if (prev.enhancedUrl) URL.revokeObjectURL(prev.enhancedUrl);
      return {
        ...prev,
        enhancedFile: enhFile,
        enhancedUrl: enhUrl,
        enhancedImg: enhImg,
        useEnhanced: true,
        enhancedDims: enhancedDims || `${enhImg.naturalWidth}×${enhImg.naturalHeight}`,
      };
    };

    if (slot === "photo1") setSlot1(updater);
    else setSlot2(updater);
    return true;
  };

  const handleAiEnhance = async (target: "photo1" | "photo2" | "both") => {
    if (target === "photo1" && !slot1) {
      showToast("Upload Photo 1 first");
      return;
    }
    if (target === "photo2" && !slot2) {
      showToast("Upload Photo 2 first");
      return;
    }
    if (target === "both" && !slot1 && !slot2) {
      showToast("Upload at least one photo to enhance");
      return;
    }
    setEnhancingSlot(target);
    try {
      if ((target === "photo1" || target === "both") && slot1) {
        await runAiEnhanceSingle("photo1", slot1);
      }
      if ((target === "photo2" || target === "both") && slot2) {
        await runAiEnhanceSingle("photo2", slot2);
      }
      setShowOriginalCompare(false);
      showToast(
        target === "both"
          ? `AI Enhanced both photos (${enhancePreset.toUpperCase()} HD)!`
          : `AI Enhanced ${target === "photo1" ? "Photo 1" : "Photo 2"}!`
      );
    } catch (err: any) {
      showToast(`AI Enhance error: ${err?.message || "Unknown error"}`);
    } finally {
      setEnhancingSlot(null);
    }
  };

  const handleSwapPhotos = () => {
    if (!slot1 && !slot2) return;
    pushUndoSnapshot();
    const s1 = slot1;
    const s2 = slot2;
    const c1 = { ...photo1Cfg };
    const c2 = { ...photo2Cfg };
    setSlot1(s2);
    setSlot2(s1);
    setPhoto1Cfg(c2);
    setPhoto2Cfg(c1);
    showToast("Swapped Photo 1 ↔ Photo 2");
  };

  const handleUploadCustomTemplate = async (file: File) => {
    setIsUploadingTemplate(true);
    try {
      const formData = new FormData();
      formData.append("template_file", file);
      if (customTemplateNameInput.trim()) {
        formData.append("name", customTemplateNameInput.trim());
      }
      const res = await fetch(`${API_BASE}/api/photo-editor/templates/upload`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `Upload failed (${res.status})`);
      }
      const data = await res.json();
      const created: TemplateCatalogItem | undefined = data.template;
      if (created) {
        setTemplateCatalog((prev) => [created, ...prev]);
        setCustomTemplateNameInput("");
        setCustomTemplateFile(null);
        const img = await loadImageElement(`${API_BASE}${created.preview_url}`);
        setActiveTemplateId(created.id);
        setTemplateImg(img);
        setTemplateReady(true);
        showToast(`Saved "${created.name}" to your Template Collection!`);
      }
    } catch (err: any) {
      showToast(`Template upload error: ${err?.message || "Invalid image"}`);
    } finally {
      setIsUploadingTemplate(false);
    }
  };

  const handleDeleteCustomTemplate = async (tpl: TemplateCatalogItem) => {
    try {
      const res = await fetch(
        `${API_BASE}/api/photo-editor/templates/${encodeURIComponent(tpl.id)}`,
        { method: "DELETE" }
      );
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || "Could not delete template");
      }
      setTemplateCatalog((prev) => prev.filter((item) => item.id !== tpl.id));
      if (activeTemplateId === tpl.id) {
        await loadTemplateById("classic_torn_paper", "/api/photo-editor/templates/classic_torn_paper", true);
      }
      showToast(`Deleted custom template "${tpl.name}"`);
    } catch (err: any) {
      showToast(err?.message || "Delete failed");
    }
  };

  const handleResetDefaultTemplate = async () => {
    setCustomTemplateFile(null);
    pushUndoSnapshot();
    setTemplateCfg({ ...DEFAULT_TEMPLATE });
    await loadTemplateById("classic_torn_paper", "/api/photo-editor/templates/classic_torn_paper", true);
    showToast("Restored default Classic Torn Paper template");
  };

  const handleUploadLogoImage = async (file: File) => {
    const url = URL.createObjectURL(file);
    try {
      const img = await loadImageElement(url);
      setLogoImageFile(file);
      setLogoImageEl(img);
      setLogoCfg((prev) => ({ ...prev, visible: true }));
      setActiveLayer("logo");
      showToast(`Loaded custom logo "${file.name}"`);
    } catch {
      URL.revokeObjectURL(url);
      showToast("Could not decode logo image");
    }
  };

  // Build split Top & Bottom torn-paper masks (540x960) with empty transparent middle cutout
  const buildSplitMasks = useCallback(
    (
      w: number,
      h: number
    ): {
      outer: HTMLCanvasElement;
      top: HTMLCanvasElement;
      bottom: HTMLCanvasElement;
      topBox: [number, number, number, number];
      botBox: [number, number, number, number];
    } | null => {
      if (!templateImg) return null;
      const outer = document.createElement("canvas");
      outer.width = w;
      outer.height = h;
      const oCtx = outer.getContext("2d");
      if (!oCtx) return null;

      const shiftY = Math.round((templateCfg.offset_y / 100) * h);
      oCtx.clearRect(0, 0, w, h);
      oCtx.drawImage(templateImg, 0, shiftY, w, h);

      if (shiftY > 0) {
        oCtx.drawImage(templateImg, 0, 0, templateImg.naturalWidth, 2, 0, 0, w, shiftY);
      } else if (shiftY < 0) {
        oCtx.drawImage(
          templateImg,
          0,
          Math.max(0, templateImg.naturalHeight - 2),
          templateImg.naturalWidth,
          2,
          0,
          h + shiftY,
          w,
          -shiftY
        );
      }

      const imgData = oCtx.getImageData(0, 0, w, h);
      const data = imgData.data;

      let transparentCount = 0;
      let opaqueCount = 0;
      for (let i = 3; i < data.length; i += 16) {
        if (data[i] < 245) transparentCount++;
        if (data[i] > 10) opaqueCount++;
      }
      const usesAlpha = transparentCount > 25 && opaqueCount > 25;

      const maskAlpha = new Uint8ClampedArray(w * h);
      for (let p = 0; p < w * h; p++) {
        const idx = p * 4;
        let v = usesAlpha
          ? data[idx + 3]
          : Math.round(0.299 * data[idx] + 0.587 * data[idx + 1] + 0.114 * data[idx + 2]);
        if (templateCfg.invert_mask) v = 255 - v;
        maskAlpha[p] = v;
        data[idx] = 255;
        data[idx + 1] = 255;
        data[idx + 2] = 255;
        data[idx + 3] = v;
      }
      oCtx.putImageData(imgData, 0, 0);

      // Compute midpoint of the transparent center gap per column to split Top vs Bottom cleanly
      const splitY = new Int32Array(w);
      for (let x = 0; x < w; x++) {
        let firstEmpty = -1;
        let lastEmpty = -1;
        for (let y = 0; y < h; y++) {
          if (maskAlpha[y * w + x] < 128) {
            if (firstEmpty === -1) firstEmpty = y;
            lastEmpty = y;
          }
        }
        splitY[x] = firstEmpty !== -1 ? Math.floor((firstEmpty + lastEmpty) / 2) : Math.floor(h / 2);
      }

      const topCanvas = document.createElement("canvas");
      topCanvas.width = w;
      topCanvas.height = h;
      const tCtx = topCanvas.getContext("2d")!;
      const topImgData = tCtx.createImageData(w, h);

      const botCanvas = document.createElement("canvas");
      botCanvas.width = w;
      botCanvas.height = h;
      const bCtx = botCanvas.getContext("2d")!;
      const botImgData = bCtx.createImageData(w, h);

      let topMinY = h;
      let topMaxY = 0;
      let botMinY = h;
      let botMaxY = 0;

      for (let y = 0; y < h; y++) {
        for (let x = 0; x < w; x++) {
          const p = y * w + x;
          const idx = p * 4;
          const v = maskAlpha[p];
          if (y < splitY[x]) {
            topImgData.data[idx] = 255;
            topImgData.data[idx + 1] = 255;
            topImgData.data[idx + 2] = 255;
            topImgData.data[idx + 3] = v;
            if (v > 10) {
              if (y < topMinY) topMinY = y;
              if (y > topMaxY) topMaxY = y;
            }
          } else {
            botImgData.data[idx] = 255;
            botImgData.data[idx + 1] = 255;
            botImgData.data[idx + 2] = 255;
            botImgData.data[idx + 3] = v;
            if (v > 10) {
              if (y < botMinY) botMinY = y;
              if (y > botMaxY) botMaxY = y;
            }
          }
        }
      }
      tCtx.putImageData(topImgData, 0, 0);
      bCtx.putImageData(botImgData, 0, 0);

      const maybeFeather = (srcCanvas: HTMLCanvasElement): HTMLCanvasElement => {
        if (templateCfg.edge_feather <= 0.2) return srcCanvas;
        const out = document.createElement("canvas");
        out.width = w;
        out.height = h;
        const ctx2 = out.getContext("2d");
        if (ctx2) {
          ctx2.filter = `blur(${(templateCfg.edge_feather * (w / 1080)).toFixed(1)}px)`;
          ctx2.drawImage(srcCanvas, 0, 0);
          return out;
        }
        return srcCanvas;
      };

      const topBox: [number, number, number, number] = [
        0,
        topMinY < h ? topMinY : 0,
        w,
        topMaxY > 0 ? topMaxY + 1 : Math.floor(h / 3),
      ];
      const botBox: [number, number, number, number] = [
        0,
        botMinY < h ? botMinY : Math.floor((2 * h) / 3),
        w,
        botMaxY > 0 ? botMaxY + 1 : h,
      ];

      return {
        outer: maybeFeather(outer),
        top: maybeFeather(topCanvas),
        bottom: maybeFeather(botCanvas),
        topBox,
        botBox,
      };
    },
    [templateImg, templateCfg.invert_mask, templateCfg.offset_y, templateCfg.edge_feather]
  );

  // Live 60fps Canvas Renderer (1:1 parity with backend transparent PNG overlay export)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const W = 540;
    const H = 960;
    if (canvas.width !== W || canvas.height !== H) {
      canvas.width = W;
      canvas.height = H;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const scaleFactor = W / 1080;

    // 1. Preview backdrop showing the transparent empty middle video cutout
    ctx.clearRect(0, 0, W, H);
    if (previewBackdrop === "checker") {
      const tile = 18;
      for (let y = 0; y < H; y += tile) {
        for (let x = 0; x < W; x += tile) {
          const even = ((x / tile) + (y / tile)) % 2 === 0;
          ctx.fillStyle = even ? "#1d1d22" : "#141418";
          ctx.fillRect(x, y, tile, tile);
        }
      }
    } else {
      ctx.fillStyle = "#09090b";
      ctx.fillRect(0, 0, W, H);
    }

    // Subtle UI-only label inside the empty middle video window (NEVER exported into PNG!)
    ctx.save();
    ctx.fillStyle = "rgba(255,255,255,0.22)";
    ctx.font = '700 15px "Segoe UI", sans-serif';
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("TRANSPARENT VIDEO WINDOW", W / 2, H * 0.485);
    ctx.fillStyle = "rgba(255,255,255,0.14)";
    ctx.font = '500 12px "Segoe UI", sans-serif';
    ctx.fillText("Empty cutout • Exports as transparent PNG overlay", W / 2, H * 0.52);
    ctx.restore();

    const drawTransformedPhotoInBox = (
      targetCtx: CanvasRenderingContext2D,
      slot: LoadedPhotoSlot | null,
      cfg: PhotoLayerConfig,
      box: [number, number, number, number],
      fallbackTop: string,
      fallbackBot: string,
      placeholderLabel: string
    ) => {
      const [rx0, ry0, rx1, ry1] = box;
      const boxW = Math.max(1, rx1 - rx0);
      const boxH = Math.max(1, ry1 - ry0);
      const boxCx = (rx0 + rx1) / 2;
      const boxCy = (ry0 + ry1) / 2;

      const grad = targetCtx.createLinearGradient(0, ry0, 0, ry1);
      grad.addColorStop(0, fallbackTop);
      grad.addColorStop(1, fallbackBot);
      targetCtx.fillStyle = grad;
      targetCtx.fillRect(0, 0, W, H);

      const img =
        slot &&
        (slot.useEnhanced && !showOriginalCompare && slot.enhancedImg
          ? slot.enhancedImg
          : slot.originalImg);

      if (!img) {
        targetCtx.save();
        targetCtx.fillStyle = "rgba(255,255,255,0.45)";
        targetCtx.font = '700 16px "Segoe UI", sans-serif';
        targetCtx.textAlign = "center";
        targetCtx.textBaseline = "middle";
        targetCtx.fillText(placeholderLabel, boxCx, boxCy);
        targetCtx.restore();
        return;
      }

      const coverScale = Math.max(boxW / Math.max(1, img.naturalWidth), boxH / Math.max(1, img.naturalHeight));
      const finalW = img.naturalWidth * coverScale * cfg.scale;
      const finalH = img.naturalHeight * coverScale * cfg.scale;
      const cx = boxCx + (cfg.offset_x / 100) * W;
      const cy = boxCy + (cfg.offset_y / 100) * H;

      targetCtx.save();
      const warmthSepia = cfg.warmth > 0 ? cfg.warmth * 0.45 : 0;
      const coolHue = cfg.warmth < 0 ? cfg.warmth * 24 : 0;
      const blurPx = cfg.blur * scaleFactor;
      targetCtx.filter = `brightness(${cfg.brightness.toFixed(2)}) contrast(${cfg.contrast.toFixed(2)}) saturate(${cfg.saturation.toFixed(2)}) sepia(${warmthSepia.toFixed(2)}) hue-rotate(${coolHue.toFixed(1)}deg)${blurPx > 0.1 ? ` blur(${blurPx.toFixed(1)}px)` : ""}`;
      targetCtx.translate(cx, cy);
      if (Math.abs(cfg.rotation) > 0.05) {
        targetCtx.rotate((cfg.rotation * Math.PI) / 180);
      }
      if (cfg.flip_h) {
        targetCtx.scale(-1, 1);
      }
      targetCtx.drawImage(img, -finalW / 2, -finalH / 2, finalW, finalH);
      targetCtx.restore();
    };

    // 2. Build/use split Top & Bottom torn-paper masks
    const masks = buildSplitMasks(W, H);
    maskBundleRef.current = masks;

    if (masks) {
      // 2a. Realistic semi-transparent 3D drop shadow cast onto the video window
      if (templateCfg.edge_shadow > 0.02) {
        ctx.save();
        ctx.filter = `blur(${Math.max(4, 14 * scaleFactor)}px)`;
        ctx.globalAlpha = templateCfg.edge_shadow * 0.82;
        const shCanvas = document.createElement("canvas");
        shCanvas.width = W;
        shCanvas.height = H;
        const shCtx = shCanvas.getContext("2d");
        if (shCtx) {
          shCtx.drawImage(masks.outer, 0, 0);
          shCtx.globalCompositeOperation = "source-in";
          shCtx.fillStyle = "#000000";
          shCtx.fillRect(0, 0, W, H);
          ctx.drawImage(shCanvas, 0, 0);
        }
        ctx.restore();
      }

      // 2b. Optional white/tinted ripped-paper fringe border along top & bottom torn edges
      if (templateCfg.edge_border_px >= 0.8) {
        const bPx = templateCfg.edge_border_px * scaleFactor;
        const frCanvas = document.createElement("canvas");
        frCanvas.width = W;
        frCanvas.height = H;
        const frCtx = frCanvas.getContext("2d");
        if (frCtx) {
          const offsets = [
            [-bPx, 0],
            [bPx, 0],
            [0, -bPx],
            [0, bPx],
            [-bPx * 0.7, -bPx * 0.7],
            [bPx * 0.7, -bPx * 0.7],
            [-bPx * 0.7, bPx * 0.7],
            [bPx * 0.7, bPx * 0.7],
          ];
          for (const [ox, oy] of offsets) {
            frCtx.drawImage(masks.outer, ox, oy);
          }
          frCtx.globalCompositeOperation = "source-in";
          frCtx.fillStyle = templateCfg.edge_border_color || "#FFFFFF";
          frCtx.fillRect(0, 0, W, H);
          ctx.drawImage(frCanvas, 0, 0);
        }
      }

      // 2c. Masked Photo 1 (TOP torn-paper section)
      const p1Canvas = document.createElement("canvas");
      p1Canvas.width = W;
      p1Canvas.height = H;
      const p1Ctx = p1Canvas.getContext("2d");
      if (p1Ctx) {
        drawTransformedPhotoInBox(
          p1Ctx,
          slot1,
          photo1Cfg,
          masks.topBox,
          "#303038",
          "#1f1f26",
          "Upload Photo 1 (Top Section)"
        );
        p1Ctx.globalCompositeOperation = "destination-in";
        p1Ctx.drawImage(masks.top, 0, 0);
        ctx.drawImage(p1Canvas, 0, 0);
      }

      // 2d. Masked Photo 2 (BOTTOM torn-paper section)
      const p2Canvas = document.createElement("canvas");
      p2Canvas.width = W;
      p2Canvas.height = H;
      const p2Ctx = p2Canvas.getContext("2d");
      if (p2Ctx) {
        drawTransformedPhotoInBox(
          p2Ctx,
          slot2,
          photo2Cfg,
          masks.botBox,
          "#26262e",
          "#18181f",
          "Upload Photo 2 (Bottom Section)"
        );
        p2Ctx.globalCompositeOperation = "destination-in";
        p2Ctx.drawImage(masks.bottom, 0, 0);
        ctx.drawImage(p2Canvas, 0, 0);
      }
    }

    // 3. Logo / "The_Black Hart 🖤" Watermark Layer
    if (logoCfg.visible) {
      const lx = (logoCfg.pos_x / 100) * W;
      const ly = (logoCfg.pos_y / 100) * H;

      ctx.save();
      ctx.translate(lx, ly);
      if (Math.abs(logoCfg.rotation) > 0.05) {
        ctx.rotate((logoCfg.rotation * Math.PI) / 180);
      }
      ctx.globalAlpha = logoCfg.opacity;

      if (logoImageEl) {
        const lw = Math.max(16, logoCfg.image_width_px * scaleFactor);
        const lh = (lw / Math.max(1, logoImageEl.naturalWidth)) * logoImageEl.naturalHeight;
        if (logoCfg.shadow > 0.02) {
          ctx.shadowColor = `rgba(0,0,0,${(0.85 * logoCfg.shadow).toFixed(2)})`;
          ctx.shadowBlur = 10 * scaleFactor;
          ctx.shadowOffsetY = 3 * scaleFactor;
        }
        ctx.drawImage(logoImageEl, -lw / 2, -lh / 2, lw, lh);
      } else if (logoCfg.text.trim()) {
        const rawText = logoCfg.text.trim();
        const hasHeart = /[🖤♥❤♡]/.test(rawText);
        const cleanText = rawText.replace(/[🖤❤️❤♥♡]/g, "").trim();
        const fSize = Math.max(8, logoCfg.font_size * scaleFactor);
        const fontSpec = (FONT_STYLE_CSS[logoCfg.font_style] || FONT_STYLE_CSS.serif_italic).css.replace(
          "{size}",
          fSize.toFixed(1)
        );
        ctx.font = fontSpec;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";

        const textW = cleanText ? ctx.measureText(cleanText).width : 0;
        const heartSize = hasHeart ? fSize * 0.72 : 0;
        const heartGap = hasHeart && cleanText ? fSize * 0.28 : 0;
        const totalW = textW + heartGap + heartSize;

        if (logoCfg.bg_pill) {
          const px = fSize * 0.55;
          const py = fSize * 0.35;
          const rw = totalW + px * 2;
          const rh = Math.max(fSize, heartSize) + py * 2;
          const rx = -rw / 2;
          const ry = -rh / 2;
          const rad = Math.min(rh / 2, fSize * 0.65);
          ctx.save();
          ctx.beginPath();
          ctx.roundRect(rx, ry, rw, rh, rad);
          ctx.fillStyle = "rgba(10,10,12,0.58)";
          ctx.fill();
          ctx.strokeStyle = "rgba(255,255,255,0.28)";
          ctx.lineWidth = 1;
          ctx.stroke();
          ctx.restore();
        }

        if (logoCfg.shadow > 0.02) {
          ctx.shadowColor = `rgba(0,0,0,${(0.92 * logoCfg.shadow).toFixed(2)})`;
          ctx.shadowBlur = 9 * scaleFactor;
          ctx.shadowOffsetX = 2 * scaleFactor;
          ctx.shadowOffsetY = 3 * scaleFactor;
        }

        const startX = -totalW / 2;
        if (cleanText) {
          ctx.fillStyle = logoCfg.color;
          ctx.fillText(cleanText, startX, 0);
        }
        if (hasHeart) {
          const hcx = startX + textW + heartGap + heartSize * 0.5;
          if (rawText.includes("🖤")) {
            drawCrispHeartCanvas(ctx, hcx, 1, heartSize * 1.12, "rgba(255,255,255,0.88)");
            drawCrispHeartCanvas(ctx, hcx, 1, heartSize, "#121216");
          } else {
            drawCrispHeartCanvas(ctx, hcx, 1, heartSize, logoCfg.color);
          }
        }
      }

      // Subtle dashed selection box when Logo layer is active
      if (activeLayer === "logo") {
        ctx.shadowColor = "transparent";
        ctx.globalAlpha = 0.85;
        ctx.strokeStyle = "#fbbf24";
        ctx.lineWidth = 1.5;
        ctx.setLineDash([4, 3]);
        const boxW = logoImageEl
          ? Math.max(36, logoCfg.image_width_px * scaleFactor) + 16
          : Math.max(120, logoCfg.text.length * logoCfg.font_size * scaleFactor * 0.58) + 26;
        const boxH = logoImageEl
          ? (Math.max(36, logoCfg.image_width_px * scaleFactor) / Math.max(1, logoImageEl.naturalWidth)) *
              logoImageEl.naturalHeight +
            16
          : logoCfg.font_size * scaleFactor * 1.65;
        ctx.strokeRect(-boxW / 2, -boxH / 2, boxW, boxH);
      }
      ctx.restore();
    }
  }, [
    slot1,
    slot2,
    photo1Cfg,
    photo2Cfg,
    templateCfg,
    logoCfg,
    logoImageEl,
    activeLayer,
    showOriginalCompare,
    previewBackdrop,
    buildSplitMasks,
  ]);

  // Direct Canvas Pointer Drag (moves Photo 1 Top, Photo 2 Bottom, or The_Black Hart Logo!)
  const handleCanvasPointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas || e.button !== 0) return;
    e.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const relX = (e.clientX - rect.left) / Math.max(1, rect.width);
    const relY = (e.clientY - rect.top) / Math.max(1, rect.height);

    let chosenLayer: ActiveLayerId = activeLayer;

    if (autoPickLayerOnClick) {
      // 1. Check if clicking directly on the Logo area
      const logoDistX = Math.abs(relX * 100 - logoCfg.pos_x);
      const logoDistY = Math.abs(relY * 100 - logoCfg.pos_y);
      if (logoCfg.visible && logoDistX < 24 && logoDistY < 5.5) {
        chosenLayer = "logo";
      } else if (maskBundleRef.current) {
        // 2. Hit-test split Top vs Bottom masks (empty transparent center keeps current layer)
        const { top, bottom } = maskBundleRef.current;
        const mx = Math.max(0, Math.min(top.width - 1, Math.floor(relX * top.width)));
        const my = Math.max(0, Math.min(top.height - 1, Math.floor(relY * top.height)));
        const topA = top.getContext("2d")?.getImageData(mx, my, 1, 1).data[3] ?? 0;
        const botA = bottom.getContext("2d")?.getImageData(mx, my, 1, 1).data[3] ?? 0;
        if (topA > 128) chosenLayer = "photo1";
        else if (botA > 128) chosenLayer = "photo2";
      }
      setActiveLayer(chosenLayer);
    }

    const origX =
      chosenLayer === "photo1"
        ? photo1Cfg.offset_x
        : chosenLayer === "photo2"
          ? photo2Cfg.offset_x
          : logoCfg.pos_x;
    const origY =
      chosenLayer === "photo1"
        ? photo1Cfg.offset_y
        : chosenLayer === "photo2"
          ? photo2Cfg.offset_y
          : logoCfg.pos_y;

    dragRef.current = {
      layer: chosenLayer,
      startX: e.clientX,
      startY: e.clientY,
      origX,
      origY,
      rectW: Math.max(1, rect.width),
      rectH: Math.max(1, rect.height),
      pushedHistory: false,
    };
    setIsDraggingCanvas(true);
  };

  useEffect(() => {
    if (!isDraggingCanvas) return;
    const onMove = (e: PointerEvent) => {
      const d = dragRef.current;
      if (!d) return;
      const dxPct = ((e.clientX - d.startX) / d.rectW) * 100;
      const dyPct = ((e.clientY - d.startY) / d.rectH) * 100;
      if (!d.pushedHistory && (Math.abs(dxPct) > 0.3 || Math.abs(dyPct) > 0.3)) {
        d.pushedHistory = true;
        pushUndoSnapshot();
      }
      if (d.layer === "photo1") {
        setPhoto1Cfg((prev) => ({
          ...prev,
          offset_x: Number(Math.max(-100, Math.min(100, d.origX + dxPct)).toFixed(1)),
          offset_y: Number(Math.max(-100, Math.min(100, d.origY + dyPct)).toFixed(1)),
        }));
      } else if (d.layer === "photo2") {
        setPhoto2Cfg((prev) => ({
          ...prev,
          offset_x: Number(Math.max(-100, Math.min(100, d.origX + dxPct)).toFixed(1)),
          offset_y: Number(Math.max(-100, Math.min(100, d.origY + dyPct)).toFixed(1)),
        }));
      } else {
        setLogoCfg((prev) => ({
          ...prev,
          pos_x: Number(Math.max(2, Math.min(98, d.origX + dxPct)).toFixed(1)),
          pos_y: Number(Math.max(2, Math.min(98, d.origY + dyPct)).toFixed(1)),
        }));
      }
    };
    const onUp = () => {
      dragRef.current = null;
      setIsDraggingCanvas(false);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  }, [isDraggingCanvas, pushUndoSnapshot]);

  // Mouse wheel zooms active photo or resizes logo
  const handleCanvasWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const step = e.deltaY < 0 ? 0.05 : -0.05;
    if (activeLayer === "photo1") {
      setPhoto1Cfg((prev) => ({
        ...prev,
        scale: Number(Math.max(0.25, Math.min(4.0, prev.scale + step)).toFixed(2)),
      }));
    } else if (activeLayer === "photo2") {
      setPhoto2Cfg((prev) => ({
        ...prev,
        scale: Number(Math.max(0.25, Math.min(4.0, prev.scale + step)).toFixed(2)),
      }));
    } else {
      setLogoCfg((prev) => ({
        ...prev,
        font_size: Math.max(16, Math.min(110, Math.round(prev.font_size + (e.deltaY < 0 ? 2 : -2)))),
        image_width_px: Math.max(60, Math.min(800, Math.round(prev.image_width_px + (e.deltaY < 0 ? 12 : -12)))),
      }));
    }
  };

  // Keyboard shortcuts: Ctrl+Z / Ctrl+Y Undo/Redo & Arrow nudge for active layer
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) handleRedo();
        else handleUndo();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
        e.preventDefault();
        handleRedo();
        return;
      }
      const delta = e.shiftKey ? 0.25 : 1.0;
      if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.code)) {
        e.preventDefault();
        const dx = e.code === "ArrowLeft" ? -delta : e.code === "ArrowRight" ? delta : 0;
        const dy = e.code === "ArrowUp" ? -delta : e.code === "ArrowDown" ? delta : 0;
        if (activeLayer === "photo1") {
          setPhoto1Cfg((p) => ({ ...p, offset_x: Number((p.offset_x + dx).toFixed(2)), offset_y: Number((p.offset_y + dy).toFixed(2)) }));
        } else if (activeLayer === "photo2") {
          setPhoto2Cfg((p) => ({ ...p, offset_x: Number((p.offset_x + dx).toFixed(2)), offset_y: Number((p.offset_y + dy).toFixed(2)) }));
        } else {
          setLogoCfg((l) => ({
            ...l,
            pos_x: Number(Math.max(2, Math.min(98, l.pos_x + dx)).toFixed(2)),
            pos_y: Number(Math.max(2, Math.min(98, l.pos_y + dy)).toFixed(2)),
          }));
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeLayer, handleUndo, handleRedo]);

  // Full-Resolution Export via /api/photo-editor/export
  const handleExportCollage = async () => {
    if (!slot1 && !slot2) {
      showToast("Upload at least one photo before exporting");
      return;
    }
    setIsExporting(true);
    try {
      const formData = new FormData();
      const file1 = slot1 ? (slot1.useEnhanced && slot1.enhancedFile ? slot1.enhancedFile : slot1.originalFile) : null;
      const file2 = slot2 ? (slot2.useEnhanced && slot2.enhancedFile ? slot2.enhancedFile : slot2.originalFile) : null;
      if (file1) formData.append("photo1", file1);
      if (file2) formData.append("photo2", file2);
      formData.append("template_id", activeTemplateId || "classic_torn_paper");
      if (customTemplateFile) formData.append("custom_template", customTemplateFile);
      if (logoImageFile) formData.append("logo_image", logoImageFile);

      formData.append(
        "config_json",
        JSON.stringify({
          resolution: exportResolution,
          format: exportFormat,
          photo1: photo1Cfg,
          photo2: photo2Cfg,
          template: templateCfg,
          logo: logoCfg,
        })
      );

      const res = await fetch(`${API_BASE}/api/photo-editor/export`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `Export failed (${res.status})`);
      }

      const savedPath = res.headers.get("X-Saved-Path");
      const blob = await res.blob();
      const dlUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = dlUrl;
      a.download = `The_Black_Hart_Photo_${exportResolution.toUpperCase()}.${exportFormat}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(dlUrl), 3000);

      showToast(
        savedPath
          ? `Exported ${exportResolution === "4k" ? "4K UHD" : "Full HD"} ${exportFormat.toUpperCase()} & saved to Downloads/Titok video meker/photos!`
          : `Exported ${exportResolution === "4k" ? "4K UHD" : "Full HD"} ${exportFormat.toUpperCase()}!`
      );
    } catch (err: any) {
      showToast(`Export error: ${err?.message || "Unknown error"}`);
    } finally {
      setIsExporting(false);
    }
  };

  const activePhotoCfg = activeLayer === "photo1" ? photo1Cfg : photo2Cfg;
  const setActivePhotoCfg = (updater: (prev: PhotoLayerConfig) => PhotoLayerConfig) => {
    if (activeLayer === "photo1") setPhoto1Cfg(updater);
    else if (activeLayer === "photo2") setPhoto2Cfg(updater);
  };

  const hasAnyEnhanced = Boolean(slot1?.enhancedImg || slot2?.enhancedImg);

  return (
    <div className="flex min-h-screen lg:h-screen flex-col bg-zinc-950 text-zinc-100 lg:overflow-hidden">
      {/* Floating Toast */}
      {toast && (
        <div className="pointer-events-none fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-full border border-amber-400/40 bg-zinc-900/95 px-4 py-1.5 text-xs font-semibold text-amber-300 shadow-2xl backdrop-blur">
          <span className="inline-flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5 text-amber-400" />
            {toast}
          </span>
        </div>
      )}

      {/* TOP STUDIO HEADER BAR */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-zinc-800/90 bg-gradient-to-b from-zinc-900/95 to-zinc-950/95 px-4 py-2 shadow-[0_4px_20px_rgba(0,0,0,0.45)] backdrop-blur-md">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            title="Click logo to switch back to TikTok Video Creator Studio"
            className="group relative flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-amber-300 via-amber-400 to-orange-500 font-black text-black shadow-lg shadow-amber-500/25 ring-1 ring-amber-200/40 transition hover:scale-105"
          >
            TK
            <span className="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full bg-emerald-400 ring-2 ring-zinc-950" />
          </Link>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-sm font-extrabold tracking-tight text-white sm:text-base">
                The_Black Hart <span className="text-amber-400">Photo Editor Pro</span>
              </h1>
              <ComponentsManager />
              <UpdateNotifier />
              {/* Studio Mode Switcher: 2-Photo Overlay vs Single Photo + Sinhala Text */}
              <div className="inline-flex rounded-xl border border-zinc-700/80 bg-zinc-950 p-0.5">
                <button
                  type="button"
                  onClick={() => setEditorMode("overlay")}
                  className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-bold transition ${
                    editorMode === "overlay"
                      ? "bg-amber-400 text-black shadow"
                      : "text-zinc-400 hover:text-white"
                  }`}
                >
                  <LayoutGrid className="h-3 w-3" />
                  Overlay Collage
                </button>
                <button
                  type="button"
                  onClick={() => setEditorMode("sinhala_text")}
                  className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-bold transition ${
                    editorMode === "sinhala_text"
                      ? "bg-amber-400 text-black shadow"
                      : "text-zinc-400 hover:text-white"
                  }`}
                >
                  <Type className="h-3 w-3" />
                  Photo + Sinhala Text
                </button>
              </div>
            </div>
            <p className="text-[11px] text-zinc-400">
              {editorMode === "overlay"
                ? "Top + Bottom Transparent Video Overlay • Template Collection • AI Enhance & 4K PNG"
                : "Upload Any Photo • All Video Editor Sinhala Fonts & Styles • HarfBuzz 4K Export"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-xl border border-zinc-700/80 bg-zinc-900 px-3 py-1.5 text-xs font-semibold text-zinc-200 transition hover:border-amber-400/60 hover:text-amber-300"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Video Editor
          </Link>

          {editorMode === "overlay" && (
            <>
              <div className="inline-flex rounded-xl border border-zinc-800 bg-zinc-900 p-0.5">
                <button
                  type="button"
                  disabled={undoStack.length === 0}
                  onClick={handleUndo}
                  title="Undo (Ctrl+Z)"
                  className="rounded-lg p-1.5 text-zinc-300 hover:bg-zinc-800 hover:text-white disabled:opacity-35"
                >
                  <Undo2 className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  disabled={redoStack.length === 0}
                  onClick={handleRedo}
                  title="Redo (Ctrl+Y)"
                  className="rounded-lg p-1.5 text-zinc-300 hover:bg-zinc-800 hover:text-white disabled:opacity-35"
                >
                  <Redo2 className="h-3.5 w-3.5" />
                </button>
              </div>

              {hasAnyEnhanced && (
                <button
                  type="button"
                  onMouseDown={() => setShowOriginalCompare(true)}
                  onMouseUp={() => setShowOriginalCompare(false)}
                  onMouseLeave={() => setShowOriginalCompare(false)}
                  onClick={() => setShowOriginalCompare((p) => !p)}
                  title="Toggle or hold to compare Original vs AI Enhanced quality"
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-bold transition ${
                    showOriginalCompare
                      ? "border-sky-400 bg-sky-500/20 text-sky-200"
                      : "border-zinc-700 bg-zinc-900 text-zinc-200 hover:border-sky-400/60"
                  }`}
                >
                  <Eye className="h-3.5 w-3.5" />
                  {showOriginalCompare ? "Viewing Original" : "Compare Before/After"}
                </button>
              )}

              <button
                type="button"
                disabled={isExporting || (!slot1 && !slot2)}
                onClick={handleExportCollage}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 px-4 py-1.5 text-xs font-extrabold text-black shadow-lg shadow-amber-500/20 transition hover:brightness-110 disabled:opacity-45"
              >
                {isExporting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                {isExporting ? "Exporting..." : `Export ${exportResolution === "4k" ? "4K" : "HD"} ${exportFormat.toUpperCase()}`}
              </button>
            </>
          )}
        </div>
      </header>

      {/* MODE 2: SINGLE PHOTO + SINHALA TEXT STUDIO (Uses all Video Editor Fonts & Styles) */}
      <div className={editorMode === "sinhala_text" ? "flex flex-1 flex-col lg:flex-row lg:overflow-hidden" : "hidden"}>
        <SinhalaTextStudio showToast={showToast} />
      </div>

      {/* MODE 1: MAIN 3-COLUMN TORN-PAPER OVERLAY WORKSPACE */}
      <div className={editorMode === "overlay" ? "flex flex-1 flex-col lg:flex-row lg:overflow-hidden" : "hidden"}>
        {/* LEFT INSPECTOR SIDEBAR */}
        <aside className="flex w-full shrink-0 flex-col border-b border-zinc-800 bg-zinc-900/70 lg:w-[360px] lg:border-b-0 lg:border-r">
          {/* Sidebar Tabs */}
          <div className="grid grid-cols-4 gap-1 border-b border-zinc-800 bg-zinc-950/70 p-2">
            <button
              type="button"
              onClick={() => setLeftTab("photos")}
              className={`inline-flex items-center justify-center gap-1 rounded-lg py-2 text-[11px] font-bold transition ${
                leftTab === "photos"
                  ? "bg-amber-400 text-black shadow"
                  : "text-zinc-400 hover:bg-zinc-800 hover:text-white"
              }`}
            >
              <ImageIcon className="h-3.5 w-3.5" />
              Photos
            </button>
            <button
              type="button"
              onClick={() => setLeftTab("templates")}
              className={`inline-flex items-center justify-center gap-1 rounded-lg py-2 text-[11px] font-bold transition ${
                leftTab === "templates"
                  ? "bg-amber-400 text-black shadow"
                  : "text-zinc-400 hover:bg-zinc-800 hover:text-white"
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
              Templates
            </button>
            <button
              type="button"
              onClick={() => setLeftTab("adjust")}
              className={`inline-flex items-center justify-center gap-1 rounded-lg py-2 text-[11px] font-bold transition ${
                leftTab === "adjust"
                  ? "bg-amber-400 text-black shadow"
                  : "text-zinc-400 hover:bg-zinc-800 hover:text-white"
              }`}
            >
              <Sliders className="h-3.5 w-3.5" />
              Adjust
            </button>
            <button
              type="button"
              onClick={() => {
                setLeftTab("logo");
                setActiveLayer("logo");
              }}
              className={`inline-flex items-center justify-center gap-1 rounded-lg py-2 text-[11px] font-bold transition ${
                leftTab === "logo"
                  ? "bg-amber-400 text-black shadow"
                  : "text-zinc-400 hover:bg-zinc-800 hover:text-white"
              }`}
            >
              <Type className="h-3.5 w-3.5" />
              Logo
            </button>
          </div>

          {/* Tab Body */}
          <div className="flex-1 space-y-4 overflow-y-auto p-4">
            {leftTab === "photos" && (
              <>
                {/* Photo 1 Upload Card (Outer Top & Bottom) */}
                <div
                  className={`rounded-2xl border p-3 transition ${
                    activeLayer === "photo1"
                      ? "border-amber-400/60 bg-zinc-950/90"
                      : "border-zinc-800 bg-zinc-950/60"
                  }`}
                >
                  <div className="mb-2 flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() => setActiveLayer("photo1")}
                      className="text-left text-xs font-extrabold text-amber-300"
                    >
                      1. Photo 1 — Top Section
                    </button>
                    {slot1 && (
                      <button
                        type="button"
                        onClick={() => {
                          if (slot1.originalUrl) URL.revokeObjectURL(slot1.originalUrl);
                          if (slot1.enhancedUrl) URL.revokeObjectURL(slot1.enhancedUrl);
                          setSlot1(null);
                        }}
                        className="rounded p-1 text-zinc-400 hover:bg-red-500/15 hover:text-red-300"
                        title="Remove Photo 1"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>

                  {slot1 ? (
                    <div className="space-y-2">
                      <div className="flex items-center gap-3">
                        <img
                          src={slot1.useEnhanced && slot1.enhancedUrl ? slot1.enhancedUrl : slot1.originalUrl}
                          alt="Photo 1 preview"
                          onClick={() => setActiveLayer("photo1")}
                          className="h-16 w-12 cursor-pointer rounded-lg border border-zinc-700 object-cover"
                        />
                        <div className="min-w-0 flex-1 text-[11px]">
                          <div className="truncate font-semibold text-white">{slot1.originalFile.name}</div>
                          <div className="text-zinc-400">
                            Original: <span className="font-mono text-zinc-300">{slot1.origDims}</span>
                          </div>
                          {slot1.enhancedDims && (
                            <div className="text-emerald-300 font-semibold">
                              AI HD: <span className="font-mono">{slot1.enhancedDims}</span>
                            </div>
                          )}
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          disabled={enhancingSlot !== null}
                          onClick={() => handleAiEnhance("photo1")}
                          className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-violet-500/25 border border-violet-400/50 px-2.5 py-1.5 text-[11px] font-bold text-violet-200 hover:bg-violet-500/35 disabled:opacity-45"
                        >
                          {enhancingSlot === "photo1" || enhancingSlot === "both" ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <Wand2 className="h-3 w-3" />
                          )}
                          AI Enhance #1
                        </button>
                        {slot1.enhancedImg && (
                          <button
                            type="button"
                            onClick={() =>
                              setSlot1((p) => (p ? { ...p, useEnhanced: !p.useEnhanced } : p))
                            }
                            className={`rounded-lg border px-2 py-1.5 text-[10px] font-bold ${
                              slot1.useEnhanced
                                ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                                : "border-zinc-700 bg-zinc-900 text-zinc-400"
                            }`}
                          >
                            {slot1.useEnhanced ? "AI ON" : "Original"}
                          </button>
                        )}
                        <label className="cursor-pointer rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-1.5 text-[10px] font-semibold text-zinc-300 hover:text-white">
                          Replace
                          <input
                            type="file"
                            accept="image/*"
                            className="hidden"
                            onChange={(e) => {
                              const f = e.target.files?.[0];
                              if (f) handleSelectPhotoFile("photo1", f);
                              e.target.value = "";
                            }}
                          />
                        </label>
                      </div>
                    </div>
                  ) : (
                    <label
                      onDragOver={(e) => e.preventDefault()}
                      onDrop={(e) => {
                        e.preventDefault();
                        const f = e.dataTransfer.files?.[0];
                        if (f) handleSelectPhotoFile("photo1", f);
                      }}
                      className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-zinc-700 bg-zinc-900/60 px-4 py-5 text-center transition hover:border-amber-400/60 hover:bg-zinc-900"
                    >
                      <Upload className="mb-1.5 h-5 w-5 text-amber-400" />
                      <span className="text-xs font-bold text-zinc-200">Upload Photo 1 (Top Section)</span>
                      <span className="mt-0.5 text-[10px] text-zinc-400">Drag &amp; drop or click to browse</span>
                      <input
                        type="file"
                        accept="image/*"
                        className="hidden"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) handleSelectPhotoFile("photo1", f);
                          e.target.value = "";
                        }}
                      />
                    </label>
                  )}
                </div>

                {/* Swap Photos Button */}
                <div className="flex justify-center">
                  <button
                    type="button"
                    disabled={!slot1 && !slot2}
                    onClick={handleSwapPhotos}
                    className="inline-flex items-center gap-1.5 rounded-full border border-zinc-700 bg-zinc-900 px-3 py-1 text-[11px] font-bold text-zinc-300 transition hover:border-amber-400 hover:text-amber-300 disabled:opacity-40"
                  >
                    <ArrowLeftRight className="h-3 w-3" />
                    Swap Photo 1 ↔ Photo 2
                  </button>
                </div>

                {/* Photo 2 Upload Card (Center Torn Band) */}
                <div
                  className={`rounded-2xl border p-3 transition ${
                    activeLayer === "photo2"
                      ? "border-sky-400/60 bg-zinc-950/90"
                      : "border-zinc-800 bg-zinc-950/60"
                  }`}
                >
                  <div className="mb-2 flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() => setActiveLayer("photo2")}
                      className="text-left text-xs font-extrabold text-sky-300"
                    >
                      2. Photo 2 — Bottom Section
                    </button>
                    {slot2 && (
                      <button
                        type="button"
                        onClick={() => {
                          if (slot2.originalUrl) URL.revokeObjectURL(slot2.originalUrl);
                          if (slot2.enhancedUrl) URL.revokeObjectURL(slot2.enhancedUrl);
                          setSlot2(null);
                        }}
                        className="rounded p-1 text-zinc-400 hover:bg-red-500/15 hover:text-red-300"
                        title="Remove Photo 2"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>

                  {slot2 ? (
                    <div className="space-y-2">
                      <div className="flex items-center gap-3">
                        <img
                          src={slot2.useEnhanced && slot2.enhancedUrl ? slot2.enhancedUrl : slot2.originalUrl}
                          alt="Photo 2 preview"
                          onClick={() => setActiveLayer("photo2")}
                          className="h-16 w-12 cursor-pointer rounded-lg border border-zinc-700 object-cover"
                        />
                        <div className="min-w-0 flex-1 text-[11px]">
                          <div className="truncate font-semibold text-white">{slot2.originalFile.name}</div>
                          <div className="text-zinc-400">
                            Original: <span className="font-mono text-zinc-300">{slot2.origDims}</span>
                          </div>
                          {slot2.enhancedDims && (
                            <div className="text-emerald-300 font-semibold">
                              AI HD: <span className="font-mono">{slot2.enhancedDims}</span>
                            </div>
                          )}
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          disabled={enhancingSlot !== null}
                          onClick={() => handleAiEnhance("photo2")}
                          className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-violet-500/25 border border-violet-400/50 px-2.5 py-1.5 text-[11px] font-bold text-violet-200 hover:bg-violet-500/35 disabled:opacity-45"
                        >
                          {enhancingSlot === "photo2" || enhancingSlot === "both" ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <Wand2 className="h-3 w-3" />
                          )}
                          AI Enhance #2
                        </button>
                        {slot2.enhancedImg && (
                          <button
                            type="button"
                            onClick={() =>
                              setSlot2((p) => (p ? { ...p, useEnhanced: !p.useEnhanced } : p))
                            }
                            className={`rounded-lg border px-2 py-1.5 text-[10px] font-bold ${
                              slot2.useEnhanced
                                ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                                : "border-zinc-700 bg-zinc-900 text-zinc-400"
                            }`}
                          >
                            {slot2.useEnhanced ? "AI ON" : "Original"}
                          </button>
                        )}
                        <label className="cursor-pointer rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-1.5 text-[10px] font-semibold text-zinc-300 hover:text-white">
                          Replace
                          <input
                            type="file"
                            accept="image/*"
                            className="hidden"
                            onChange={(e) => {
                              const f = e.target.files?.[0];
                              if (f) handleSelectPhotoFile("photo2", f);
                              e.target.value = "";
                            }}
                          />
                        </label>
                      </div>
                    </div>
                  ) : (
                    <label
                      onDragOver={(e) => e.preventDefault()}
                      onDrop={(e) => {
                        e.preventDefault();
                        const f = e.dataTransfer.files?.[0];
                        if (f) handleSelectPhotoFile("photo2", f);
                      }}
                      className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-zinc-700 bg-zinc-900/60 px-4 py-5 text-center transition hover:border-sky-400/60 hover:bg-zinc-900"
                    >
                      <Upload className="mb-1.5 h-5 w-5 text-sky-400" />
                      <span className="text-xs font-bold text-zinc-200">Upload Photo 2 (Bottom Section)</span>
                      <span className="mt-0.5 text-[10px] text-zinc-400">Drag &amp; drop or click to browse</span>
                      <input
                        type="file"
                        accept="image/*"
                        className="hidden"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) handleSelectPhotoFile("photo2", f);
                          e.target.value = "";
                        }}
                      />
                    </label>
                  )}
                </div>

                {/* AI Quality Enhancement Engine Box */}
                <div className="rounded-2xl border border-violet-500/35 bg-gradient-to-b from-violet-950/35 to-zinc-950/90 p-3.5 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-extrabold text-violet-200">
                      <Sparkles className="h-3.5 w-3.5 text-violet-400" />
                      AI Quality Enhancer
                    </span>
                    <span className="text-[10px] font-mono text-violet-300">
                      {Math.round(enhanceStrength * 100)}%
                    </span>
                  </div>

                  <div className="grid grid-cols-3 gap-1.5">
                    {(
                      [
                        { id: "natural", label: "Natural HD" },
                        { id: "studio", label: "Studio Pro" },
                        { id: "ultra", label: "Ultra 4K" },
                      ] as { id: EnhancePreset; label: string }[]
                    ).map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => setEnhancePreset(p.id)}
                        className={`rounded-lg border py-1.5 text-[11px] font-bold transition ${
                          enhancePreset === p.id
                            ? "border-violet-400 bg-violet-500/30 text-white shadow"
                            : "border-zinc-800 bg-zinc-900 text-zinc-400 hover:text-white"
                        }`}
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>

                  <div>
                    <div className="mb-1 flex justify-between text-[10px] text-zinc-400">
                      <span>Enhancement Strength</span>
                      <span>Subtle → Intense</span>
                    </div>
                    <input
                      type="range"
                      min="0.4"
                      max="1.5"
                      step="0.05"
                      value={enhanceStrength}
                      onChange={(e) => setEnhanceStrength(parseFloat(e.target.value))}
                      className="w-full accent-violet-400"
                    />
                  </div>

                  <button
                    type="button"
                    disabled={enhancingSlot !== null || (!slot1 && !slot2)}
                    onClick={() => handleAiEnhance("both")}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-violet-500 to-fuchsia-500 py-2 text-xs font-extrabold text-white shadow-lg shadow-violet-500/20 transition hover:brightness-110 disabled:opacity-45"
                  >
                    {enhancingSlot === "both" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Wand2 className="h-4 w-4" />
                    )}
                    {enhancingSlot === "both" ? "Enhancing Photos..." : "AI Enhance Both Photos"}
                  </button>
                </div>
              </>
            )}

            {leftTab === "templates" && (
              <div className="space-y-3.5">
                {/* Template Collection Header & Category Pills */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-extrabold text-amber-300">
                      <LayoutGrid className="h-3.5 w-3.5" />
                      Template Collection ({templateCatalog.length})
                    </span>
                    <button
                      type="button"
                      onClick={handleResetDefaultTemplate}
                      className="rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[10px] font-semibold text-zinc-300 hover:text-white"
                    >
                      Reset Default
                    </button>
                  </div>

                  <div className="flex flex-wrap gap-1">
                    {["All", "Torn Paper", "Geometric", "Frames", "My Custom"].map((cat) => {
                      const count =
                        cat === "All"
                          ? templateCatalog.length
                          : templateCatalog.filter((t) => t.category === cat).length;
                      return (
                        <button
                          key={cat}
                          type="button"
                          onClick={() => setTemplateCategoryFilter(cat)}
                          className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold transition ${
                            templateCategoryFilter === cat
                              ? "border-amber-400 bg-amber-400/20 text-amber-200"
                              : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-white"
                          }`}
                        >
                          {cat} ({count})
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Visual 2-Column Template Gallery */}
                <div className="grid grid-cols-2 gap-2.5">
                  {templateCatalog
                    .filter(
                      (tpl) =>
                        templateCategoryFilter === "All" ||
                        tpl.category === templateCategoryFilter
                    )
                    .map((tpl) => {
                      const isActive = activeTemplateId === tpl.id;
                      return (
                        <div
                          key={tpl.id}
                          onClick={() => loadTemplateById(tpl.id, tpl.preview_url)}
                          className={`group relative cursor-pointer overflow-hidden rounded-xl border p-2 transition ${
                            isActive
                              ? "border-amber-400 bg-amber-400/15 shadow-lg shadow-amber-500/10 ring-1 ring-amber-400/50"
                              : "border-zinc-800 bg-zinc-950/80 hover:border-zinc-600"
                          }`}
                        >
                          {/* Checkerboard Preview Showing Transparent Video Window */}
                          <div
                            className="relative mx-auto aspect-[9/16] w-full overflow-hidden rounded-lg border border-zinc-800"
                            style={{
                              backgroundImage:
                                "linear-gradient(45deg, #27272a 25%, transparent 25%), linear-gradient(-45deg, #27272a 25%, transparent 25%), linear-gradient(45deg, transparent 75%, #27272a 75%), linear-gradient(-45deg, transparent 75%, #27272a 75%)",
                              backgroundSize: "12px 12px",
                              backgroundPosition: "0 0, 0 6px, 6px -6px, -6px 0px",
                              backgroundColor: "#141418",
                            }}
                          >
                            <img
                              src={`${API_BASE}${tpl.preview_url}`}
                              alt={tpl.name}
                              className="h-full w-full object-cover opacity-90 transition group-hover:scale-[1.03]"
                            />
                            {isActive && (
                              <span className="absolute top-1.5 left-1.5 rounded bg-amber-400 px-1.5 py-0.5 text-[9px] font-black text-black shadow">
                                ACTIVE
                              </span>
                            )}
                            {tpl.is_custom && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleDeleteCustomTemplate(tpl);
                                }}
                                title="Delete custom template"
                                className="absolute top-1.5 right-1.5 rounded bg-black/75 p-1 text-red-300 opacity-85 hover:bg-red-600 hover:text-white"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            )}
                          </div>
                          <div className="mt-1.5">
                            <div className="truncate text-[11px] font-bold text-white">{tpl.name}</div>
                            <div className="truncate text-[9px] text-zinc-400">{tpl.category}</div>
                          </div>
                        </div>
                      );
                    })}
                </div>

                {/* Add New Custom Template Permanently to Collection */}
                <div className="rounded-2xl border border-dashed border-amber-400/40 bg-zinc-950/90 p-3 space-y-2">
                  <div className="inline-flex items-center gap-1.5 text-xs font-extrabold text-amber-300">
                    <Plus className="h-3.5 w-3.5" />
                    Add Custom Template to Collection
                  </div>
                  <input
                    type="text"
                    placeholder="Template name (optional)..."
                    value={customTemplateNameInput}
                    onChange={(e) => setCustomTemplateNameInput(e.target.value)}
                    className="w-full rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs text-white placeholder-zinc-500 focus:border-amber-400 focus:outline-none"
                  />
                  <label className="flex cursor-pointer items-center justify-center gap-1.5 rounded-xl bg-amber-400/20 border border-amber-400/50 py-2 text-xs font-bold text-amber-200 transition hover:bg-amber-400/30">
                    {isUploadingTemplate ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Upload className="h-3.5 w-3.5" />
                    )}
                    {isUploadingTemplate ? "Saving Template..." : "Upload PNG / B&W Mask"}
                    <input
                      type="file"
                      accept="image/*"
                      disabled={isUploadingTemplate}
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleUploadCustomTemplate(f);
                        e.target.value = "";
                      }}
                    />
                  </label>
                  <p className="text-[10px] text-zinc-400">
                    Saved templates stay permanently in your collection. Transparent PNGs or Black-and-White masks both work.
                  </p>
                </div>

                {/* Template Edge FX Sliders */}
                <div className="rounded-2xl border border-zinc-800 bg-zinc-950/80 p-3.5 space-y-2.5">
                  <div className="text-xs font-extrabold text-white">Template Edge FX</div>
                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Torn Edge 3D Shadow</span>
                      <span className="font-mono text-zinc-200">{Math.round(templateCfg.edge_shadow * 100)}%</span>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="1"
                      step="0.05"
                      value={templateCfg.edge_shadow}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setTemplateCfg((t) => ({ ...t, edge_shadow: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                  <div>
                    <div className="mb-0.5 flex items-center justify-between text-[10px]">
                      <span className="text-zinc-400">Ripped Paper Fringe Border</span>
                      <div className="flex items-center gap-1.5">
                        <input
                          type="color"
                          value={templateCfg.edge_border_color}
                          onChange={(e) => setTemplateCfg((t) => ({ ...t, edge_border_color: e.target.value }))}
                          className="h-4 w-5 cursor-pointer rounded border border-zinc-700 bg-transparent"
                        />
                        <span className="font-mono text-zinc-200">{templateCfg.edge_border_px.toFixed(0)}px</span>
                      </div>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="18"
                      step="1"
                      value={templateCfg.edge_border_px}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setTemplateCfg((t) => ({ ...t, edge_border_px: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Template Vertical Shift</span>
                      <span className="font-mono text-zinc-200">{templateCfg.offset_y.toFixed(0)}%</span>
                    </div>
                    <input
                      type="range"
                      min="-30"
                      max="30"
                      step="1"
                      value={templateCfg.offset_y}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setTemplateCfg((t) => ({ ...t, offset_y: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Edge Softness / Feather</span>
                      <span className="font-mono text-zinc-200">{templateCfg.edge_feather.toFixed(1)}px</span>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="12"
                      step="0.5"
                      value={templateCfg.edge_feather}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setTemplateCfg((t) => ({ ...t, edge_feather: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                </div>
              </div>
            )}

            {leftTab === "adjust" && (
              <>
                {/* Layer Target Selector */}
                <div className="rounded-xl border border-zinc-800 bg-zinc-950/80 p-2">
                  <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-zinc-400">
                    Active Photo Layer
                  </div>
                  <div className="grid grid-cols-2 gap-1.5">
                    <button
                      type="button"
                      onClick={() => setActiveLayer("photo1")}
                      className={`rounded-lg py-1.5 text-xs font-bold transition ${
                        activeLayer === "photo1"
                          ? "bg-amber-400 text-black"
                          : "bg-zinc-900 text-zinc-400 hover:text-white"
                      }`}
                    >
                      Photo 1 (Top)
                    </button>
                    <button
                      type="button"
                      onClick={() => setActiveLayer("photo2")}
                      className={`rounded-lg py-1.5 text-xs font-bold transition ${
                        activeLayer === "photo2"
                          ? "bg-sky-400 text-black"
                          : "bg-zinc-900 text-zinc-400 hover:text-white"
                      }`}
                    >
                      Photo 2 (Bottom)
                    </button>
                  </div>
                </div>

                {/* Transform Controls */}
                <div className="rounded-2xl border border-zinc-800 bg-zinc-950/80 p-3.5 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-extrabold text-white">
                      <Move className="h-3.5 w-3.5 text-amber-400" />
                      Position, Zoom &amp; Rotate
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => {
                          pushUndoSnapshot();
                          setActivePhotoCfg((p) => ({ ...p, flip_h: !p.flip_h }));
                        }}
                        title="Flip Horizontally"
                        className={`rounded-lg border px-2 py-1 text-[10px] font-bold ${
                          activePhotoCfg.flip_h
                            ? "border-amber-400 bg-amber-400/20 text-amber-300"
                            : "border-zinc-700 bg-zinc-900 text-zinc-300"
                        }`}
                      >
                        <FlipHorizontal2 className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          pushUndoSnapshot();
                          setActivePhotoCfg(() => ({ ...DEFAULT_PHOTO_LAYER }));
                        }}
                        title="Reset Layer Transform & Color"
                        className="inline-flex items-center gap-1 rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-1 text-[10px] font-semibold text-zinc-300 hover:text-white"
                      >
                        <RotateCcw className="h-2.5 w-2.5" />
                        Reset
                      </button>
                    </div>
                  </div>

                  <div>
                    <div className="mb-0.5 flex justify-between text-[11px]">
                      <span className="text-zinc-400">Zoom / Scale</span>
                      <span className="font-mono text-amber-300">{activePhotoCfg.scale.toFixed(2)}x</span>
                    </div>
                    <input
                      type="range"
                      min="0.25"
                      max="4.0"
                      step="0.02"
                      value={activePhotoCfg.scale}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setActivePhotoCfg((p) => ({ ...p, scale: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-2.5">
                    <div>
                      <div className="mb-0.5 flex justify-between text-[10px]">
                        <span className="text-zinc-400">Move X</span>
                        <span className="font-mono text-zinc-200">{activePhotoCfg.offset_x.toFixed(0)}%</span>
                      </div>
                      <input
                        type="range"
                        min="-80"
                        max="80"
                        step="0.5"
                        value={activePhotoCfg.offset_x}
                        onMouseDown={pushUndoSnapshot}
                        onChange={(e) => setActivePhotoCfg((p) => ({ ...p, offset_x: parseFloat(e.target.value) }))}
                        className="w-full accent-amber-400"
                      />
                    </div>
                    <div>
                      <div className="mb-0.5 flex justify-between text-[10px]">
                        <span className="text-zinc-400">Move Y</span>
                        <span className="font-mono text-zinc-200">{activePhotoCfg.offset_y.toFixed(0)}%</span>
                      </div>
                      <input
                        type="range"
                        min="-80"
                        max="80"
                        step="0.5"
                        value={activePhotoCfg.offset_y}
                        onMouseDown={pushUndoSnapshot}
                        onChange={(e) => setActivePhotoCfg((p) => ({ ...p, offset_y: parseFloat(e.target.value) }))}
                        className="w-full accent-amber-400"
                      />
                    </div>
                  </div>

                  <div>
                    <div className="mb-0.5 flex justify-between text-[11px]">
                      <span className="text-zinc-400">Rotation</span>
                      <span className="font-mono text-zinc-200">{activePhotoCfg.rotation.toFixed(0)}°</span>
                    </div>
                    <input
                      type="range"
                      min="-180"
                      max="180"
                      step="1"
                      value={activePhotoCfg.rotation}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setActivePhotoCfg((p) => ({ ...p, rotation: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                </div>

                {/* Color & Tone Controls */}
                <div className="rounded-2xl border border-zinc-800 bg-zinc-950/80 p-3.5 space-y-2.5">
                  <div className="text-xs font-extrabold text-white">Color &amp; Tone</div>
                  {[
                    { key: "brightness" as const, label: "Brightness", min: 0.4, max: 1.8, step: 0.02, fmt: (v: number) => `${Math.round(v * 100)}%` },
                    { key: "contrast" as const, label: "Contrast", min: 0.4, max: 1.8, step: 0.02, fmt: (v: number) => `${Math.round(v * 100)}%` },
                    { key: "saturation" as const, label: "Saturation", min: 0.0, max: 2.2, step: 0.02, fmt: (v: number) => `${Math.round(v * 100)}%` },
                    { key: "warmth" as const, label: "Warmth / Tint", min: -0.5, max: 0.5, step: 0.02, fmt: (v: number) => `${v >= 0 ? "+" : ""}${Math.round(v * 100)}` },
                    { key: "blur" as const, label: "Soft Blur", min: 0, max: 16, step: 0.5, fmt: (v: number) => `${v.toFixed(1)}px` },
                  ].map((ctrl) => (
                    <div key={ctrl.key}>
                      <div className="mb-0.5 flex justify-between text-[10px]">
                        <span className="text-zinc-400">{ctrl.label}</span>
                        <span className="font-mono text-zinc-200">{ctrl.fmt(activePhotoCfg[ctrl.key])}</span>
                      </div>
                      <input
                        type="range"
                        min={ctrl.min}
                        max={ctrl.max}
                        step={ctrl.step}
                        value={activePhotoCfg[ctrl.key]}
                        onMouseDown={pushUndoSnapshot}
                        onChange={(e) =>
                          setActivePhotoCfg((p) => ({ ...p, [ctrl.key]: parseFloat(e.target.value) }))
                        }
                        className="w-full accent-sky-400"
                      />
                    </div>
                  ))}
                </div>

                {/* Torn-Paper Template & Edge FX */}
                <div className="rounded-2xl border border-zinc-800 bg-zinc-950/80 p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-extrabold text-amber-300">Torn Paper Template FX</span>
                    <div className="flex items-center gap-1">
                      <label className="cursor-pointer rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[10px] font-semibold text-zinc-300 hover:text-white">
                        Custom Mask
                        <input
                          type="file"
                          accept="image/*"
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) handleUploadCustomTemplate(f);
                            e.target.value = "";
                          }}
                        />
                      </label>
                      <button
                        type="button"
                        onClick={handleResetDefaultTemplate}
                        className="rounded-lg border border-zinc-700 bg-zinc-900 px-1.5 py-0.5 text-[10px] text-zinc-300 hover:text-white"
                      >
                        Default
                      </button>
                    </div>
                  </div>

                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Torn Edge 3D Shadow</span>
                      <span className="font-mono text-zinc-200">{Math.round(templateCfg.edge_shadow * 100)}%</span>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="1"
                      step="0.05"
                      value={templateCfg.edge_shadow}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setTemplateCfg((t) => ({ ...t, edge_shadow: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>

                  <div>
                    <div className="mb-0.5 flex items-center justify-between text-[10px]">
                      <span className="text-zinc-400">Ripped Paper Fringe Border</span>
                      <div className="flex items-center gap-1.5">
                        <input
                          type="color"
                          value={templateCfg.edge_border_color}
                          onChange={(e) => setTemplateCfg((t) => ({ ...t, edge_border_color: e.target.value }))}
                          className="h-4 w-5 cursor-pointer rounded border border-zinc-700 bg-transparent"
                        />
                        <span className="font-mono text-zinc-200">{templateCfg.edge_border_px.toFixed(0)}px</span>
                      </div>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="18"
                      step="1"
                      value={templateCfg.edge_border_px}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setTemplateCfg((t) => ({ ...t, edge_border_px: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>

                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Template Vertical Shift</span>
                      <span className="font-mono text-zinc-200">{templateCfg.offset_y.toFixed(0)}%</span>
                    </div>
                    <input
                      type="range"
                      min="-30"
                      max="30"
                      step="1"
                      value={templateCfg.offset_y}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setTemplateCfg((t) => ({ ...t, offset_y: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>

                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Edge Softness / Feather</span>
                      <span className="font-mono text-zinc-200">{templateCfg.edge_feather.toFixed(1)}px</span>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="12"
                      step="0.5"
                      value={templateCfg.edge_feather}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setTemplateCfg((t) => ({ ...t, edge_feather: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>

                  <label className="flex cursor-pointer items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/70 px-2.5 py-1.5 text-[11px] font-semibold text-zinc-300">
                    <span>Invert Template Mask</span>
                    <input
                      type="checkbox"
                      checked={templateCfg.invert_mask}
                      onChange={(e) => {
                        pushUndoSnapshot();
                        setTemplateCfg((t) => ({ ...t, invert_mask: e.target.checked }));
                      }}
                      className="accent-amber-400"
                    />
                  </label>
                </div>
              </>
            )}

            {leftTab === "logo" && (
              <div className="space-y-3.5">
                <div className="rounded-2xl border border-amber-400/35 bg-zinc-950/90 p-3.5 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-extrabold text-amber-300">
                      The_Black Hart 🖤 Logo Layer
                    </span>
                    <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] font-bold text-zinc-300">
                      <input
                        type="checkbox"
                        checked={logoCfg.visible}
                        onChange={(e) => {
                          pushUndoSnapshot();
                          setLogoCfg((l) => ({ ...l, visible: e.target.checked }));
                        }}
                        className="accent-amber-400"
                      />
                      Show
                    </label>
                  </div>

                  {/* Custom PNG Logo Upload OR Text Watermark */}
                  <div className="flex items-center gap-2">
                    <label className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 py-1.5 text-[11px] font-bold text-zinc-200 hover:border-amber-400">
                      <Upload className="h-3.5 w-3.5 text-amber-400" />
                      {logoImageFile ? "Change PNG Logo" : "Upload PNG Logo"}
                      <input
                        type="file"
                        accept="image/*"
                        className="hidden"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) handleUploadLogoImage(f);
                          e.target.value = "";
                        }}
                      />
                    </label>
                    {logoImageFile && (
                      <button
                        type="button"
                        onClick={() => {
                          setLogoImageFile(null);
                          setLogoImageEl(null);
                          showToast("Switched back to The_Black Hart 🖤 text logo");
                        }}
                        className="rounded-lg border border-red-500/40 bg-red-500/15 px-2.5 py-1.5 text-[11px] font-bold text-red-300 hover:bg-red-500/25"
                      >
                        Use Text
                      </button>
                    )}
                  </div>

                  {!logoImageEl ? (
                    <>
                      <div>
                        <label className="mb-1 block text-[10px] font-bold uppercase text-zinc-400">
                          Logo Text
                        </label>
                        <input
                          type="text"
                          value={logoCfg.text}
                          onChange={(e) => setLogoCfg((l) => ({ ...l, text: e.target.value }))}
                          className="w-full rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 py-1.5 text-xs text-white focus:border-amber-400 focus:outline-none"
                        />
                      </div>

                      <div>
                        <label className="mb-1 block text-[10px] font-bold uppercase text-zinc-400">
                          Typography Style
                        </label>
                        <select
                          value={logoCfg.font_style}
                          onChange={(e) =>
                            setLogoCfg((l) => ({ ...l, font_style: e.target.value as LogoFontStyle }))
                          }
                          className="w-full rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 py-1.5 text-xs text-white focus:border-amber-400 focus:outline-none"
                        >
                          {(Object.keys(FONT_STYLE_CSS) as LogoFontStyle[]).map((k) => (
                            <option key={k} value={k}>
                              {FONT_STYLE_CSS[k].label}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <div className="mb-1 flex items-center justify-between text-[10px] text-zinc-400">
                          <span>Color</span>
                          <div className="flex items-center gap-1.5">
                            {["#FFFFFF", "#FBBF24", "#111111", "#FDA4AF", "#38BDF8"].map((hex) => (
                              <button
                                key={hex}
                                type="button"
                                onClick={() => setLogoCfg((l) => ({ ...l, color: hex }))}
                                className={`h-4 w-4 rounded-full border ${
                                  logoCfg.color.toUpperCase() === hex ? "border-amber-400 scale-110" : "border-zinc-600"
                                }`}
                                style={{ backgroundColor: hex }}
                              />
                            ))}
                            <input
                              type="color"
                              value={logoCfg.color}
                              onChange={(e) => setLogoCfg((l) => ({ ...l, color: e.target.value }))}
                              className="h-4 w-5 cursor-pointer rounded border border-zinc-700 bg-transparent"
                            />
                          </div>
                        </div>
                      </div>

                      <div>
                        <div className="mb-0.5 flex justify-between text-[10px]">
                          <span className="text-zinc-400">Font Size</span>
                          <span className="font-mono text-amber-300">{logoCfg.font_size}px</span>
                        </div>
                        <input
                          type="range"
                          min="16"
                          max="110"
                          step="1"
                          value={logoCfg.font_size}
                          onMouseDown={pushUndoSnapshot}
                          onChange={(e) => setLogoCfg((l) => ({ ...l, font_size: parseInt(e.target.value, 10) }))}
                          className="w-full accent-amber-400"
                        />
                      </div>

                      <label className="flex cursor-pointer items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/70 px-2.5 py-1.5 text-[11px] font-semibold text-zinc-300">
                        <span>Dark Glass Badge Behind Logo</span>
                        <input
                          type="checkbox"
                          checked={logoCfg.bg_pill}
                          onChange={(e) => setLogoCfg((l) => ({ ...l, bg_pill: e.target.checked }))}
                          className="accent-amber-400"
                        />
                      </label>
                    </>
                  ) : (
                    <div>
                      <div className="mb-0.5 flex justify-between text-[10px]">
                        <span className="text-zinc-400">PNG Logo Width</span>
                        <span className="font-mono text-amber-300">{logoCfg.image_width_px}px</span>
                      </div>
                      <input
                        type="range"
                        min="60"
                        max="800"
                        step="5"
                        value={logoCfg.image_width_px}
                        onMouseDown={pushUndoSnapshot}
                        onChange={(e) =>
                          setLogoCfg((l) => ({ ...l, image_width_px: parseInt(e.target.value, 10) }))
                        }
                        className="w-full accent-amber-400"
                      />
                    </div>
                  )}

                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Opacity</span>
                      <span className="font-mono text-zinc-200">{Math.round(logoCfg.opacity * 100)}%</span>
                    </div>
                    <input
                      type="range"
                      min="0.1"
                      max="1"
                      step="0.02"
                      value={logoCfg.opacity}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setLogoCfg((l) => ({ ...l, opacity: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>

                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Drop Shadow</span>
                      <span className="font-mono text-zinc-200">{Math.round(logoCfg.shadow * 100)}%</span>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="1"
                      step="0.05"
                      value={logoCfg.shadow}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setLogoCfg((l) => ({ ...l, shadow: parseFloat(e.target.value) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>

                  <div>
                    <div className="mb-0.5 flex justify-between text-[10px]">
                      <span className="text-zinc-400">Rotation</span>
                      <span className="font-mono text-zinc-200">{logoCfg.rotation}°</span>
                    </div>
                    <input
                      type="range"
                      min="-45"
                      max="45"
                      step="1"
                      value={logoCfg.rotation}
                      onMouseDown={pushUndoSnapshot}
                      onChange={(e) => setLogoCfg((l) => ({ ...l, rotation: parseInt(e.target.value, 10) }))}
                      className="w-full accent-amber-400"
                    />
                  </div>

                  {/* Quick Snap Position Grid */}
                  <div>
                    <div className="mb-1.5 flex items-center justify-between text-[10px] text-zinc-400">
                      <span>Quick Position Snap (or drag on canvas)</span>
                      <span className="font-mono text-zinc-300">
                        {logoCfg.pos_x.toFixed(0)}%, {logoCfg.pos_y.toFixed(0)}%
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-1">
                      {[
                        { label: "Top-L", x: 22, y: 7 },
                        { label: "Top-C", x: 50, y: 7 },
                        { label: "Top-R", x: 78, y: 7 },
                        { label: "Mid-L", x: 22, y: 50 },
                        { label: "Center", x: 50, y: 50 },
                        { label: "Mid-R", x: 78, y: 50 },
                        { label: "Bot-L", x: 22, y: 93 },
                        { label: "Bot-C", x: 50, y: 93 },
                        { label: "Bot-R", x: 78, y: 93 },
                      ].map((pos) => (
                        <button
                          key={pos.label}
                          type="button"
                          onClick={() => {
                            pushUndoSnapshot();
                            setLogoCfg((l) => ({ ...l, pos_x: pos.x, pos_y: pos.y }));
                          }}
                          className="rounded border border-zinc-800 bg-zinc-900 py-1 text-[10px] font-semibold text-zinc-300 hover:border-amber-400 hover:text-amber-300"
                        >
                          {pos.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        </aside>

        {/* CENTER INTERACTIVE 9:16 CANVAS STAGE */}
        <main className="relative flex flex-1 flex-col items-center justify-between bg-[radial-gradient(circle_at_center,rgba(39,39,42,0.55)_0%,rgba(9,9,11,1)_75%)] p-4">
          {/* Top Canvas Instruction Strip */}
          <div className="flex flex-wrap items-center justify-center gap-2 rounded-xl border border-zinc-800 bg-zinc-950/85 px-3 py-1.5 text-[11px] text-zinc-300 shadow">
            <span className="font-bold text-amber-300">
              Active:{" "}
              {activeLayer === "photo1"
                ? "Photo 1 (Top Section)"
                : activeLayer === "photo2"
                  ? "Photo 2 (Bottom Section)"
                  : "The_Black Hart 🖤 Logo"}
            </span>
            <span className="text-zinc-600">•</span>
            <span className="inline-flex items-center gap-1 text-zinc-400">
              <Move className="h-3 w-3" /> Drag to Move
            </span>
            <span className="text-zinc-600">•</span>
            <span className="inline-flex items-center gap-1 text-zinc-400">
              <ZoomIn className="h-3 w-3" /> Scroll to Zoom
            </span>
            <span className="text-zinc-600">•</span>
            <label className="inline-flex cursor-pointer items-center gap-1 text-zinc-300">
              <input
                type="checkbox"
                checked={autoPickLayerOnClick}
                onChange={(e) => setAutoPickLayerOnClick(e.target.checked)}
                className="accent-amber-400"
              />
              Auto-Select
            </label>
            <span className="text-zinc-600">•</span>
            <button
              type="button"
              onClick={() => setPreviewBackdrop((b) => (b === "checker" ? "dark" : "checker"))}
              title="Preview center window as Transparent Grid or Dark Video Backdrop (never exported)"
              className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[10px] font-semibold text-zinc-300 hover:border-amber-400 hover:text-amber-300"
            >
              Bg: {previewBackdrop === "checker" ? "Transparent Grid" : "Dark"}
            </button>
          </div>

          {/* Interactive 9:16 Live Canvas */}
          <div className="relative my-3 flex flex-1 items-center justify-center">
            <div className="relative aspect-[9/16] h-[64vh] max-h-[680px] overflow-hidden rounded-2xl border border-zinc-700/80 bg-zinc-900 shadow-[0_20px_60px_rgba(0,0,0,0.85)]">
              <canvas
                ref={canvasRef}
                onPointerDown={handleCanvasPointerDown}
                onWheel={handleCanvasWheel}
                className={`h-full w-full select-none ${
                  isDraggingCanvas ? "cursor-grabbing" : "cursor-grab"
                }`}
              />

              {/* Live Drag Coordinates HUD */}
              {isDraggingCanvas && (
                <div className="pointer-events-none absolute top-2.5 right-2.5 rounded-lg bg-black/80 px-2.5 py-1 font-mono text-[10px] font-bold text-amber-300 ring-1 ring-amber-400/50 backdrop-blur">
                  {activeLayer === "logo"
                    ? `Logo • X:${logoCfg.pos_x.toFixed(0)}% Y:${logoCfg.pos_y.toFixed(0)}%`
                    : `${activeLayer === "photo1" ? "Photo 1" : "Photo 2"} • X:${activePhotoCfg.offset_x.toFixed(0)}% Y:${activePhotoCfg.offset_y.toFixed(0)}% • ${activePhotoCfg.scale.toFixed(2)}x`}
                </div>
              )}

              {showOriginalCompare && (
                <div className="pointer-events-none absolute top-2.5 left-2.5 rounded-lg bg-sky-500/90 px-2.5 py-1 text-[10px] font-extrabold text-black shadow">
                  ORIGINAL (BEFORE AI)
                </div>
              )}

              {!templateReady && (
                <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/50 text-xs text-zinc-300">
                  Loading torn-paper template...
                </div>
              )}
            </div>
          </div>

          {/* Bottom Quick Layer Switcher */}
          <div className="flex flex-wrap items-center justify-center gap-2">
            {(
              [
                { id: "photo1", label: "Photo 1 (Top)", activeCls: "border-amber-400 bg-amber-400/20 text-amber-200" },
                { id: "photo2", label: "Photo 2 (Bottom)", activeCls: "border-sky-400 bg-sky-400/20 text-sky-200" },
                { id: "logo", label: "The_Black Hart 🖤 Logo", activeCls: "border-fuchsia-400 bg-fuchsia-400/20 text-fuchsia-200" },
              ] as { id: ActiveLayerId; label: string; activeCls: string }[]
            ).map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setActiveLayer(item.id);
                  if (item.id === "logo") setLeftTab("logo");
                }}
                className={`rounded-xl border px-3 py-1.5 text-xs font-bold transition ${
                  activeLayer === item.id
                    ? item.activeCls
                    : "border-zinc-800 bg-zinc-900 text-zinc-400 hover:text-white"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </main>

        {/* RIGHT LAYERS & EXPORT PANEL */}
        <aside className="flex w-full shrink-0 flex-col justify-between border-t border-zinc-800 bg-zinc-900/70 p-4 lg:w-[270px] lg:border-l lg:border-t-0">
          <div className="space-y-4">
            <div>
              <div className="mb-2 flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-zinc-400">
                <Layers className="h-3.5 w-3.5 text-amber-400" />
                Layer Stack
              </div>
              <div className="space-y-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setActiveLayer("logo");
                    setLeftTab("logo");
                  }}
                  className={`flex w-full items-center justify-between rounded-xl border px-3 py-2 text-left text-xs transition ${
                    activeLayer === "logo"
                      ? "border-fuchsia-400 bg-fuchsia-500/15 text-white font-bold"
                      : "border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700"
                  }`}
                >
                  <span className="truncate">🖤 {logoImageFile ? "Custom PNG Logo" : logoCfg.text || "Logo"}</span>
                  <span className="text-[10px] text-zinc-400">{logoCfg.visible ? "ON" : "OFF"}</span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setActiveLayer("photo1");
                    setLeftTab("adjust");
                  }}
                  className={`flex w-full items-center justify-between rounded-xl border px-3 py-2 text-left text-xs transition ${
                    activeLayer === "photo1"
                      ? "border-amber-400 bg-amber-500/15 text-white font-bold"
                      : "border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700"
                  }`}
                >
                  <span className="truncate">🖼 Photo 1 (Top Section)</span>
                  <span className="font-mono text-[10px] text-amber-300">{photo1Cfg.scale.toFixed(1)}x</span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setActiveLayer("photo2");
                    setLeftTab("adjust");
                  }}
                  className={`flex w-full items-center justify-between rounded-xl border px-3 py-2 text-left text-xs transition ${
                    activeLayer === "photo2"
                      ? "border-sky-400 bg-sky-500/15 text-white font-bold"
                      : "border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700"
                  }`}
                >
                  <span className="truncate">🎞 Photo 2 (Bottom Section)</span>
                  <span className="font-mono text-[10px] text-sky-300">{photo2Cfg.scale.toFixed(1)}x</span>
                </button>
              </div>
            </div>

            <div className="rounded-xl border border-zinc-800 bg-zinc-950/70 p-3 text-[11px] text-zinc-400 space-y-1">
              <div className="font-bold text-zinc-200">Quick Shortcuts</div>
              <div className="flex justify-between"><span>Drag on Canvas</span><span className="font-mono text-zinc-300">Move</span></div>
              <div className="flex justify-between"><span>Mouse Wheel</span><span className="font-mono text-zinc-300">Zoom</span></div>
              <div className="flex justify-between"><span>Arrow Keys</span><span className="font-mono text-zinc-300">Nudge</span></div>
              <div className="flex justify-between"><span>Undo / Redo</span><span className="font-mono text-zinc-300">Ctrl+Z / Y</span></div>
            </div>
          </div>

          {/* Export Settings Box */}
          <div className="mt-4 rounded-2xl border border-zinc-800 bg-zinc-950/90 p-3.5 space-y-3">
            <div className="text-xs font-extrabold text-amber-300">Export Quality</div>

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
                Full HD (1080×1920)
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
                4K UHD (2160×3840)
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
                PNG (Transparent)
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
                JPG (Solid Bg)
              </button>
            </div>
            <p className="text-[10px] text-zinc-400">
              Use <span className="font-semibold text-emerald-300">PNG (Transparent)</span> to keep the center window empty for video overlays.
            </p>

            <button
              type="button"
              disabled={isExporting || (!slot1 && !slot2)}
              onClick={handleExportCollage}
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 py-2.5 text-xs font-extrabold text-black shadow-lg shadow-amber-500/20 transition hover:brightness-110 disabled:opacity-45"
            >
              {isExporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
              {isExporting ? "Rendering High-Res..." : "Export & Download"}
            </button>
          </div>
        </aside>
      </div>
    </div>
  );
}
