"""
Isolated Photo Editor Backend Service.
Completely decoupled from the TikTok Video Creator pipeline so there are zero file conflicts.

Capabilities:
- AI Quality Enhancement: progressive super-resolution upscaling, chroma/luma denoise,
  multi-scale HDR clarity & shadow/highlight recovery, halo-free micro-detail sharpening,
  and perceptual vibrance/color polish.
- Torn-Paper Collage Template Compositor: exact anti-aliased alpha or B&W mask compositing
  for 2 independent transformed photo layers + realistic torn-edge drop shadow & paper fringe
  + fully customizable "The_Black Hart 🖤" text or image logo layer.
"""

from __future__ import annotations

import io
import logging
import math
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import (
    Image,
    ImageDraw,
    ImageEnhance,
    ImageFilter,
    ImageFont,
    ImageOps,
)

from backend.photo_editor.templates_store import (
    DEFAULT_TEMPLATE_PATH,
    resolve_template_path,
)

logger = logging.getLogger("backend.photo_editor")

PHOTO_EDITOR_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PHOTO_EDITOR_DIR / "templates"
PHOTOS_EXPORT_DIR = Path.home() / "Downloads" / "Titok video meker" / "photos"


def _progressive_upscale(img: Image.Image, target_long_edge: int) -> Image.Image:
    """
    Multi-pass progressive Lanczos-3 super-resolution upscaling with gentle
    inter-pass edge cleanup so low-res images upscale smoothly without stair-stepping.
    """
    w, h = img.size
    long_edge = max(w, h)
    if long_edge >= target_long_edge:
        return img

    cur = img
    while max(cur.size) < target_long_edge:
        cw, ch = cur.size
        remaining = target_long_edge / max(cw, ch)
        step = min(1.45, remaining)
        nw = max(1, int(round(cw * step)))
        nh = max(1, int(round(ch * step)))
        cur = cur.resize((nw, nh), Image.Resampling.LANCZOS)
        # Subtle micro-detail reinforcement between passes
        cur = cur.filter(ImageFilter.UnsharpMask(radius=0.8, percent=28, threshold=3))
    return cur


def _apply_perceptual_vibrance(rgb: np.ndarray, amount: float) -> np.ndarray:
    """Boost muted colors more than already-saturated skin/highlights (0.0 .. 1.0)."""
    if abs(amount) < 1e-4:
        return rgb
    mx = np.max(rgb, axis=2, keepdims=True)
    mn = np.min(rgb, axis=2, keepdims=True)
    sat = (mx - mn) / (mx + 1e-5)
    # Protect already saturated tones (skin/red/neon) from clipping
    weight = (1.0 - sat) * amount
    luma = 0.299 * rgb[:, :, 0:1] + 0.587 * rgb[:, :, 1:2] + 0.114 * rgb[:, :, 2:3]
    out = rgb + (rgb - luma) * weight
    return np.clip(out, 0.0, 1.0)


def enhance_image_ai(
    image_bytes: bytes,
    preset: str = "studio",
    strength: float = 1.0,
) -> Tuple[bytes, Tuple[int, int], Tuple[int, int]]:
    """
    AI Studio Photo Quality Enhancer:
    1. EXIF orientation fix + progressive multi-pass super-resolution upscale (>= 1800px / 2200px).
    2. YCbCr chroma denoise (eliminates JPEG color blotches while preserving fine luminance edges).
    3. Multi-scale HDR local tone mapping (shadow lift, highlight roll-off, local clarity).
    4. Halo-free dual-radius unsharp detail recovery.
    5. Subtle white-balance normalization + perceptual vibrance.
    """
    src = Image.open(io.BytesIO(image_bytes))
    src = ImageOps.exif_transpose(src).convert("RGB")
    orig_size = src.size

    s = max(0.15, min(1.5, float(strength)))
    preset_key = (preset or "studio").lower().strip()

    if preset_key == "natural":
        target_long = 1600
        clarity_amt = 0.14 * s
        shadow_lift = 0.10 * s
        vibrance_amt = 0.14 * s
        contrast_boost = 1.0 + 0.07 * s
        sharp_fine = int(round(65 * s))
        sharp_med = int(round(30 * s))
        wb_blend = 0.10 * s
    elif preset_key == "ultra":
        target_long = 2200
        clarity_amt = 0.30 * s
        shadow_lift = 0.18 * s
        vibrance_amt = 0.30 * s
        contrast_boost = 1.0 + 0.16 * s
        sharp_fine = int(round(125 * s))
        sharp_med = int(round(60 * s))
        wb_blend = 0.18 * s
    else:  # "studio" (balanced DSLR HD)
        target_long = 1920
        clarity_amt = 0.22 * s
        shadow_lift = 0.14 * s
        vibrance_amt = 0.22 * s
        contrast_boost = 1.0 + 0.11 * s
        sharp_fine = int(round(95 * s))
        sharp_med = int(round(45 * s))
        wb_blend = 0.14 * s

    # 1. Smart Progressive Super-Resolution Upscale (cap huge inputs cleanly at 2800px for speed)
    if max(src.size) < target_long:
        img = _progressive_upscale(src, target_long)
    elif max(src.size) > 2800:
        ratio = 2800.0 / max(src.size)
        img = src.resize(
            (int(round(src.size[0] * ratio)), int(round(src.size[1] * ratio))),
            Image.Resampling.LANCZOS,
        )
    else:
        img = src

    # 2. YCbCr Chroma Denoise (cleans compression artifacts without blurring edges)
    ycbcr = img.convert("YCbCr")
    y_ch, cb_ch, cr_ch = ycbcr.split()
    cb_clean = cb_ch.filter(ImageFilter.GaussianBlur(radius=1.1))
    cr_clean = cr_ch.filter(ImageFilter.GaussianBlur(radius=1.1))
    # Gentle luminance noise suppression on flat regions only
    y_med = y_ch.filter(ImageFilter.MedianFilter(size=3))
    y_arr = np.asarray(y_ch, dtype=np.float32)
    y_med_arr = np.asarray(y_med, dtype=np.float32)
    edge_diff = np.abs(y_arr - y_med_arr)
    # Blend median only where local difference is small (flat noise, not edges/hair)
    noise_mask = np.clip(1.0 - edge_diff / 14.0, 0.0, 1.0) * min(0.45, 0.30 * s)
    y_clean_arr = y_arr * (1.0 - noise_mask) + y_med_arr * noise_mask
    y_clean = Image.fromarray(np.clip(y_clean_arr, 0, 255).astype(np.uint8), mode="L")
    img = Image.merge("YCbCr", (y_clean, cb_clean, cr_clean)).convert("RGB")

    # 3. Multi-scale HDR Tone Recovery + Local Clarity
    rgb = np.asarray(img, dtype=np.float32) / 255.0

    # Gentle gray-world white balance polish (protects intentional warm/cool lighting)
    ch_means = rgb.mean(axis=(0, 1)) + 1e-5
    gray_ref = float(ch_means.mean())
    wb_gains = np.clip(gray_ref / ch_means, 0.88, 1.12)
    rgb = np.clip(rgb * (1.0 - wb_blend + wb_blend * wb_gains[None, None, :]), 0.0, 1.0)

    # Local luminance for shadow recovery & micro-clarity
    luma_img = Image.fromarray(
        np.clip((0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]) * 255.0, 0, 255).astype(np.uint8),
        mode="L",
    )
    large_radius = max(12.0, min(img.size) * 0.035)
    med_radius = max(3.5, min(img.size) * 0.008)
    luma_large = np.asarray(luma_img.filter(ImageFilter.GaussianBlur(radius=large_radius)), dtype=np.float32) / 255.0
    luma_med = np.asarray(luma_img.filter(ImageFilter.GaussianBlur(radius=med_radius)), dtype=np.float32) / 255.0
    luma_cur = np.asarray(luma_img, dtype=np.float32) / 255.0

    # Shadow lift + soft highlight compression
    shadow_weight = np.clip(1.0 - luma_large * 1.45, 0.0, 1.0)
    highlight_weight = np.clip((luma_large - 0.68) / 0.32, 0.0, 1.0)
    tone_gain = 1.0 + shadow_lift * shadow_weight - (0.07 * s) * highlight_weight
    rgb = np.clip(rgb * tone_gain[:, :, None], 0.0, 1.0)

    # Local micro-clarity (midtone-weighted so blacks don't crush & highlights don't halo)
    midtone_mask = 4.0 * luma_cur * (1.0 - luma_cur)
    clarity_delta = (luma_cur - luma_med) * clarity_amt * midtone_mask
    rgb = np.clip(rgb + clarity_delta[:, :, None], 0.0, 1.0)

    # Smooth S-curve contrast around midtones
    if abs(contrast_boost - 1.0) > 0.005:
        rgb = np.clip((rgb - 0.5) * contrast_boost + 0.5, 0.0, 1.0)
        # Soft shoulder roll-off above 0.92
        hi = rgb > 0.92
        rgb[hi] = 0.92 + (rgb[hi] - 0.92) * 0.72

    # 4. Natural Perceptual Vibrance
    rgb = _apply_perceptual_vibrance(rgb, vibrance_amt)
    out_img = Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), mode="RGB")

    # 5. Halo-Free Dual-Radius Micro-Detail Sharpening
    if sharp_fine > 0:
        out_img = out_img.filter(ImageFilter.UnsharpMask(radius=1.0, percent=sharp_fine, threshold=3))
    if sharp_med > 0:
        out_img = out_img.filter(ImageFilter.UnsharpMask(radius=2.2, percent=sharp_med, threshold=5))

    buf = io.BytesIO()
    out_img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), orig_size, out_img.size


def _extract_outer_mask(
    template_img: Image.Image,
    canvas_w: int,
    canvas_h: int,
    invert_mask: bool = False,
    offset_y_pct: float = 0.0,
    feather_px: float = 0.0,
) -> Image.Image:
    """
    Build a crisp `L` mask (255 = Photo 1 outer/top+bottom region, 0 = Photo 2 center cutout)
    supporting BOTH transparent PNG templates (like the user's torn-paper template)
    AND solid black-and-white mask templates.
    """
    tpl = template_img.convert("RGBA")
    arr = np.asarray(tpl)
    alpha = arr[:, :, 3]
    has_transparency = int((alpha < 245).sum()) > 100 and int((alpha > 10).sum()) > 100

    if has_transparency:
        raw_mask = Image.fromarray(alpha, mode="L")
    else:
        raw_mask = tpl.convert("L")

    # Resize smoothly to exact target canvas size
    mask = raw_mask.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)

    # Apply vertical template offset if adjusted by user
    if abs(offset_y_pct) > 0.05:
        shift_px = int(round((offset_y_pct / 100.0) * canvas_h))
        shifted = Image.new("L", (canvas_w, canvas_h), 255)
        shifted.paste(mask, (0, shift_px))
        # Extend top/bottom edge cleanly instead of leaving black bars
        if shift_px > 0:
            top_row = mask.crop((0, 0, canvas_w, 1)).resize((canvas_w, shift_px))
            shifted.paste(top_row, (0, 0))
        elif shift_px < 0:
            bot_row = mask.crop((0, canvas_h - 1, canvas_w, canvas_h)).resize((canvas_w, -shift_px))
            shifted.paste(bot_row, (0, canvas_h + shift_px))
        mask = shifted

    if invert_mask:
        mask = ImageOps.invert(mask)

    if feather_px > 0.1:
        mask = mask.filter(ImageFilter.GaussianBlur(radius=float(feather_px)))

    return mask


def _apply_photo_adjustments(img: Image.Image, layer_cfg: Dict[str, Any]) -> Image.Image:
    """Apply per-photo brightness, contrast, saturation, warmth, and optional blur."""
    out = img.convert("RGB")

    brightness = float(layer_cfg.get("brightness", 1.0))
    contrast = float(layer_cfg.get("contrast", 1.0))
    saturation = float(layer_cfg.get("saturation", 1.0))
    warmth = float(layer_cfg.get("warmth", 0.0))
    blur = float(layer_cfg.get("blur", 0.0))

    if abs(brightness - 1.0) > 0.005:
        out = ImageEnhance.Brightness(out).enhance(max(0.2, min(2.0, brightness)))
    if abs(contrast - 1.0) > 0.005:
        out = ImageEnhance.Contrast(out).enhance(max(0.2, min(2.0, contrast)))
    if abs(saturation - 1.0) > 0.005:
        out = ImageEnhance.Color(out).enhance(max(0.0, min(2.5, saturation)))

    if abs(warmth) > 0.005:
        arr = np.asarray(out, dtype=np.float32)
        w_val = max(-0.5, min(0.5, warmth))
        arr[:, :, 0] = np.clip(arr[:, :, 0] * (1.0 + w_val * 0.28), 0, 255)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * (1.0 - w_val * 0.28), 0, 255)
        out = Image.fromarray(arr.astype(np.uint8), mode="RGB")

    if blur > 0.1:
        out = out.filter(ImageFilter.GaussianBlur(radius=min(25.0, blur)))

    return out


def _split_top_bottom_masks(
    outer_mask: Image.Image,
) -> Tuple[Image.Image, Image.Image, Tuple[int, int, int, int], Tuple[int, int, int, int]]:
    """
    Split the template mask (255 = photo regions, 0 = empty middle transparent window)
    into two exact non-overlapping masks:
    - `top_mask`: Top torn-paper section (Photo 1)
    - `bottom_mask`: Bottom torn-paper section (Photo 2)
    Also returns bounding boxes `(x0, y0, x1, y1)` of the top and bottom regions so each
    photo automatically fits cleanly inside its own section by default.
    """
    arr = np.asarray(outer_mask, dtype=np.uint8)
    h, w = arr.shape

    # Find the vertical midpoint of the empty center gap per column (fallback h // 2)
    split_y = np.full(w, h // 2, dtype=np.int32)
    empty = arr < 128
    for x in range(w):
        ys = np.where(empty[:, x])[0]
        if ys.size > 0:
            split_y[x] = int((ys[0] + ys[-1]) // 2)

    y_grid = np.arange(h, dtype=np.int32)[:, None]
    top_arr = np.where(y_grid < split_y[None, :], arr, 0).astype(np.uint8)
    bot_arr = np.where(y_grid >= split_y[None, :], arr, 0).astype(np.uint8)

    top_ys = np.where(top_arr.max(axis=1) > 10)[0]
    bot_ys = np.where(bot_arr.max(axis=1) > 10)[0]

    top_box = (0, int(top_ys[0]) if top_ys.size else 0, w, int(top_ys[-1] + 1) if top_ys.size else h // 3)
    bot_box = (0, int(bot_ys[0]) if bot_ys.size else (2 * h) // 3, w, int(bot_ys[-1] + 1) if bot_ys.size else h)

    return Image.fromarray(top_arr, mode="L"), Image.fromarray(bot_arr, mode="L"), top_box, bot_box


def _render_photo_layer(
    photo_bytes: Optional[bytes],
    canvas_w: int,
    canvas_h: int,
    layer_cfg: Dict[str, Any],
    fallback_rgb: Tuple[int, int, int],
    region_box: Optional[Tuple[int, int, int, int]] = None,
) -> Image.Image:
    """
    Render a transformed photo layer fitted cleanly to its target region box
    (Top section for Photo 1, Bottom section for Photo 2) + user scale, X/Y offset %,
    rotation, and horizontal flip — matching the frontend interactive canvas 1:1.
    """
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (*fallback_rgb, 255))
    if not photo_bytes:
        return canvas

    img = Image.open(io.BytesIO(photo_bytes))
    img = ImageOps.exif_transpose(img).convert("RGBA")
    img = _apply_photo_adjustments(img, layer_cfg).convert("RGBA")

    if bool(layer_cfg.get("flip_h", False)):
        img = ImageOps.mirror(img)

    rx0, ry0, rx1, ry1 = region_box if region_box else (0, 0, canvas_w, canvas_h)
    box_w = max(1, rx1 - rx0)
    box_h = max(1, ry1 - ry0)
    box_cx = (rx0 + rx1) / 2.0
    box_cy = (ry0 + ry1) / 2.0

    # Cover-fit the photo into its own Top or Bottom section so scale=1.0 frames it immediately
    iw, ih = img.size
    cover_scale = max(box_w / max(1, iw), box_h / max(1, ih))
    user_scale = max(0.25, min(4.0, float(layer_cfg.get("scale", 1.0))))
    final_scale = cover_scale * user_scale
    tw = max(2, int(round(iw * final_scale)))
    th = max(2, int(round(ih * final_scale)))
    resized = img.resize((tw, th), Image.Resampling.LANCZOS)

    rotation = float(layer_cfg.get("rotation", 0.0))
    if abs(rotation) > 0.05:
        # CSS rotate(+deg) is clockwise; Pillow rotate(+deg) is counter-clockwise
        resized = resized.rotate(-rotation, resample=Image.Resampling.BICUBIC, expand=True)

    # Offset in % of full canvas dimensions (0, 0 = centered in its Top/Bottom region)
    offset_x_px = int(round((float(layer_cfg.get("offset_x", 0.0)) / 100.0) * canvas_w))
    offset_y_px = int(round((float(layer_cfg.get("offset_y", 0.0)) / 100.0) * canvas_h))

    rw, rh = resized.size
    paste_x = int(round(box_cx - rw / 2.0)) + offset_x_px
    paste_y = int(round(box_cy - rh / 2.0)) + offset_y_px

    canvas.alpha_composite(resized, dest=(paste_x, paste_y))
    return canvas


def _resolve_logo_font(font_style: str, font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Locate crisp Windows/system/project fonts matching the selected logo typography style."""
    style_key = (font_style or "serif_italic").lower().strip()
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"

    candidates_map = {
        "serif_italic": ["georgiai.ttf", "timesi.ttf", "palai.ttf", "georgia.ttf"],
        "serif_bold": ["georgiab.ttf", "timesbd.ttf", "georgia.ttf"],
        "script": ["SCRIPTBL.TTF", "seguisbi.ttf", "georgiai.ttf", "calibrii.ttf"],
        "modern_bold": ["segoeuib.ttf", "arialbd.ttf", "calibrib.ttf"],
        "modern_light": ["segoeuil.ttf", "segoeui.ttf", "arial.ttf"],
        "mono": ["consolab.ttf", "consola.ttf", "courbd.ttf"],
    }
    candidates = candidates_map.get(style_key, candidates_map["serif_italic"])
    for fname in candidates:
        fp = win_fonts / fname
        if fp.exists():
            try:
                return ImageFont.truetype(str(fp), size=font_size)
            except Exception:
                continue

    # Fallback: check workspace fonts directory
    project_fonts = PHOTO_EDITOR_DIR.parent.parent / "fonts"
    if project_fonts.exists():
        for p in sorted(project_fonts.glob("*.ttf")):
            if p.name.startswith("."):
                continue
            try:
                return ImageFont.truetype(str(p), size=font_size)
            except Exception:
                continue

    return ImageFont.load_default()


def _hex_to_rgba(hex_color: str, alpha_01: float = 1.0) -> Tuple[int, int, int, int]:
    cleaned = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        cleaned = "FFFFFF"
    try:
        r = int(cleaned[0:2], 16)
        g = int(cleaned[2:4], 16)
        b = int(cleaned[4:6], 16)
    except ValueError:
        r, g, b = 255, 255, 255
    a = int(round(max(0.0, min(1.0, alpha_01)) * 255))
    return (r, g, b, a)


def _draw_crisp_heart(draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, fill: Tuple[int, int, int, int]) -> None:
    """Draw a smooth parametric heart polygon so `🖤` renders razor-sharp on any OS/font."""
    pts = []
    scale = size / 32.0
    for deg in range(0, 360, 4):
        t = math.radians(deg)
        x = 16.0 * (math.sin(t) ** 3)
        y = -(13.0 * math.cos(t) - 5.0 * math.cos(2 * t) - 2.0 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * scale, cy + y * scale))
    draw.polygon(pts, fill=fill)


def _composite_logo_layer(
    base_rgba: Image.Image,
    logo_cfg: Dict[str, Any],
    logo_image_bytes: Optional[bytes] = None,
) -> Image.Image:
    """Composite either a custom PNG logo image OR styled 'The_Black Hart 🖤' text watermark."""
    if not bool(logo_cfg.get("visible", True)):
        return base_rgba

    canvas_w, canvas_h = base_rgba.size
    scale_factor = canvas_w / 1080.0
    pos_x = max(0.0, min(100.0, float(logo_cfg.get("pos_x", 50.0)))) / 100.0
    pos_y = max(0.0, min(100.0, float(logo_cfg.get("pos_y", 93.0)))) / 100.0
    opacity = max(0.0, min(1.0, float(logo_cfg.get("opacity", 0.92))))
    rotation = float(logo_cfg.get("rotation", 0.0))

    if logo_image_bytes:
        logo_img = Image.open(io.BytesIO(logo_image_bytes))
        logo_img = ImageOps.exif_transpose(logo_img).convert("RGBA")
        target_w = max(24, int(round(float(logo_cfg.get("image_width_px", 260)) * scale_factor)))
        ratio = target_w / max(1, logo_img.size[0])
        target_h = max(12, int(round(logo_img.size[1] * ratio)))
        logo_img = logo_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        if opacity < 0.999:
            r, g, b, a = logo_img.split()
            a = a.point(lambda p: int(round(p * opacity)))
            logo_img = Image.merge("RGBA", (r, g, b, a))
        if abs(rotation) > 0.05:
            logo_img = logo_img.rotate(-rotation, resample=Image.Resampling.BICUBIC, expand=True)
        cx = int(round(pos_x * canvas_w))
        cy = int(round(pos_y * canvas_h))
        out = base_rgba.copy()
        out.alpha_composite(logo_img, dest=(cx - logo_img.size[0] // 2, cy - logo_img.size[1] // 2))
        return out

    raw_text = str(logo_cfg.get("text", "The_Black Hart 🖤")).strip()
    if not raw_text:
        return base_rgba

    has_heart = any(ch in raw_text for ch in ("🖤", "♥", "❤", "♡"))
    clean_text = (
        raw_text.replace("🖤", "")
        .replace("❤️", "")
        .replace("❤", "")
        .replace("♥", "")
        .replace("♡", "")
        .strip()
    )

    font_size = max(14, int(round(float(logo_cfg.get("font_size", 44)) * scale_factor)))
    font_style = str(logo_cfg.get("font_style", "serif_italic"))
    color_hex = str(logo_cfg.get("color", "#FFFFFF"))
    shadow_strength = max(0.0, min(1.0, float(logo_cfg.get("shadow", 0.75))))
    bg_pill = bool(logo_cfg.get("bg_pill", False))

    font = _resolve_logo_font(font_style, font_size)

    # Measure text + optional crisp vector heart
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bbox = probe.textbbox((0, 0), clean_text or " ", font=font)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])
    heart_size = int(round(font_size * 0.72)) if has_heart else 0
    heart_gap = int(round(font_size * 0.28)) if (has_heart and clean_text) else 0
    total_w = tw + heart_gap + heart_size
    pad = max(28, int(round(font_size * 0.85)))

    stamp_w = total_w + pad * 2
    stamp_h = max(th, heart_size) + pad * 2
    stamp = Image.new("RGBA", (stamp_w, stamp_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(stamp)

    if bg_pill:
        pill_pad_x = int(round(font_size * 0.55))
        pill_pad_y = int(round(font_size * 0.30))
        pill_box = [
            pad - pill_pad_x,
            pad - pill_pad_y,
            pad + total_w + pill_pad_x,
            pad + max(th, heart_size) + pill_pad_y,
        ]
        draw.rounded_rectangle(
            pill_box,
            radius=int(round(font_size * 0.65)),
            fill=(10, 10, 12, int(round(150 * opacity))),
            outline=(255, 255, 255, int(round(75 * opacity))),
            width=max(1, int(round(1.5 * scale_factor))),
        )

    text_x = pad - bbox[0]
    text_y = pad + (max(th, heart_size) - th) // 2 - bbox[1]
    heart_cx = pad + tw + heart_gap + heart_size * 0.5
    heart_cy = pad + max(th, heart_size) * 0.52

    # Soft feathered shadow layer
    if shadow_strength > 0.02:
        shadow_layer = Image.new("RGBA", (stamp_w, stamp_h), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow_layer)
        sh_off = max(2, int(round(3.0 * scale_factor)))
        sh_col = (0, 0, 0, int(round(225 * shadow_strength * opacity)))
        if clean_text:
            sdraw.text((text_x + sh_off, text_y + sh_off), clean_text, font=font, fill=sh_col)
        if has_heart:
            _draw_crisp_heart(sdraw, heart_cx + sh_off, heart_cy + sh_off, heart_size, sh_col)
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(2.5, 4.5 * scale_factor)))
        stamp = Image.alpha_composite(stamp, shadow_layer)
        draw = ImageDraw.Draw(stamp)

    fg_col = _hex_to_rgba(color_hex, opacity)
    if clean_text:
        draw.text((text_x, text_y), clean_text, font=font, fill=fg_col)
    if has_heart:
        # Render black heart with subtle white rim if dark, or matching color
        heart_fill = (18, 18, 22, int(round(255 * opacity))) if "🖤" in raw_text else fg_col
        if "🖤" in raw_text:
            _draw_crisp_heart(draw, heart_cx, heart_cy, heart_size * 1.12, (255, 255, 255, int(round(220 * opacity))))
        _draw_crisp_heart(draw, heart_cx, heart_cy, heart_size, heart_fill)

    if abs(rotation) > 0.05:
        stamp = stamp.rotate(-rotation, resample=Image.Resampling.BICUBIC, expand=True)

    cx = int(round(pos_x * canvas_w))
    cy = int(round(pos_y * canvas_h))
    out = base_rgba.copy()
    out.alpha_composite(stamp, dest=(cx - stamp.size[0] // 2, cy - stamp.size[1] // 2))
    return out


def compose_photo_collage(
    photo1_bytes: Optional[bytes],
    photo2_bytes: Optional[bytes],
    config: Dict[str, Any],
    custom_template_bytes: Optional[bytes] = None,
    logo_image_bytes: Optional[bytes] = None,
    template_id: Optional[str] = None,
) -> Tuple[bytes, str, Optional[Path]]:
    """
    Composite the 2 photos into the selected overlay template with optional torn-edge shadow,
    white paper fringe border, and 'The_Black Hart 🖤' logo layer at Full HD (1080×1920)
    or 4K UHD (2160×3840).
    """
    quality_mode = str(config.get("resolution", "hd")).lower().strip()
    if quality_mode == "4k":
        canvas_w, canvas_h = 2160, 3840
    else:
        canvas_w, canvas_h = 1080, 1920
    scale_factor = canvas_w / 1080.0

    # Load template (uploaded file > selected template_id from collection > default torn-paper)
    if custom_template_bytes:
        tpl_img = Image.open(io.BytesIO(custom_template_bytes))
        tpl_img = ImageOps.exif_transpose(tpl_img).convert("RGBA")
    else:
        resolved_tpl = resolve_template_path(template_id or "")
        if resolved_tpl and resolved_tpl.exists():
            tpl_img = Image.open(resolved_tpl).convert("RGBA")
        elif DEFAULT_TEMPLATE_PATH.exists():
            tpl_img = Image.open(DEFAULT_TEMPLATE_PATH).convert("RGBA")
        else:
            raise FileNotFoundError(f"Template not found (id={template_id})")

    tpl_cfg = config.get("template", {}) or {}
    invert_mask = bool(tpl_cfg.get("invert_mask", False))
    offset_y_pct = float(tpl_cfg.get("offset_y", 0.0))
    feather_px = float(tpl_cfg.get("edge_feather", 0.0)) * scale_factor
    edge_shadow = max(0.0, min(1.0, float(tpl_cfg.get("edge_shadow", 0.55))))
    edge_border_px = max(0.0, min(24.0, float(tpl_cfg.get("edge_border_px", 0.0)))) * scale_factor
    edge_border_color = str(tpl_cfg.get("edge_border_color", "#FFFFFF"))

    outer_mask = _extract_outer_mask(
        template_img=tpl_img,
        canvas_w=canvas_w,
        canvas_h=canvas_h,
        invert_mask=invert_mask,
        offset_y_pct=offset_y_pct,
        feather_px=feather_px,
    )
    top_mask, bottom_mask, top_box, bot_box = _split_top_bottom_masks(outer_mask)

    # Start with a 100% TRANSPARENT canvas so the middle torn-paper cutout stays empty
    # for overlaying directly on top of videos!
    composed = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

    # Realistic semi-transparent 3D drop shadow cast by the top & bottom torn edges onto the video underneath
    if edge_shadow > 0.02:
        blur_r = max(6.0, 14.0 * scale_factor)
        shadow_alpha = outer_mask.filter(ImageFilter.GaussianBlur(radius=blur_r))
        shadow_arr = (
            np.asarray(shadow_alpha, dtype=np.float32) * (edge_shadow * 0.85)
        ).clip(0, 255).astype(np.uint8)
        shadow_img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 255))
        shadow_img.putalpha(Image.fromarray(shadow_arr, mode="L"))
        composed = Image.alpha_composite(composed, shadow_img)

    # Optional white/tinted ripped-paper fringe along the top & bottom torn edges
    if edge_border_px >= 1.0:
        dilate_size = max(3, int(round(edge_border_px * 2)) | 1)
        expanded_mask = outer_mask.filter(ImageFilter.MaxFilter(size=min(31, dilate_size)))
        expanded_mask = expanded_mask.filter(
            ImageFilter.GaussianBlur(radius=max(0.8, 1.0 * scale_factor))
        )
        fringe_rgba = _hex_to_rgba(edge_border_color, 0.96)
        fringe_img = Image.new("RGBA", (canvas_w, canvas_h), (*fringe_rgba[:3], 255))
        fringe_img.putalpha(expanded_mask)
        composed = Image.alpha_composite(composed, fringe_img)

    # Render Photo 1 strictly inside the TOP torn-paper mask
    layer1_cfg = config.get("photo1", {}) or {}
    photo1_layer = _render_photo_layer(
        photo1_bytes, canvas_w, canvas_h, layer1_cfg, (28, 28, 34), region_box=top_box
    )
    photo1_layer.putalpha(top_mask)
    composed = Image.alpha_composite(composed, photo1_layer)

    # Render Photo 2 strictly inside the BOTTOM torn-paper mask
    layer2_cfg = config.get("photo2", {}) or {}
    photo2_layer = _render_photo_layer(
        photo2_bytes, canvas_w, canvas_h, layer2_cfg, (22, 22, 28), region_box=bot_box
    )
    photo2_layer.putalpha(bottom_mask)
    composed = Image.alpha_composite(composed, photo2_layer)

    # Composite "The_Black Hart 🖤" Logo / Watermark Layer on top
    logo_cfg = config.get("logo", {}) or {}
    composed = _composite_logo_layer(composed, logo_cfg, logo_image_bytes=logo_image_bytes)

    export_fmt = str(config.get("format", "png")).lower().strip()
    buf = io.BytesIO()
    if export_fmt in ("jpg", "jpeg"):
        # JPG does not support alpha transparency; composite over black
        flat = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 255))
        flat = Image.alpha_composite(flat, composed).convert("RGB")
        flat.save(buf, format="JPEG", quality=96, subsampling=0)
        ext = "jpg"
        media_type = "image/jpeg"
    else:
        # Preserve TRUE RGBA transparency in the middle cutout for video overlays!
        composed.save(buf, format="PNG", optimize=True)
        ext = "png"
        media_type = "image/png"

    raw_bytes = buf.getvalue()

    # Best-effort copy to Downloads/Titok video meker/photos/
    saved_path: Optional[Path] = None
    try:
        PHOTOS_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        saved_path = PHOTOS_EXPORT_DIR / f"The_Black_Hart_Photo_{ts}.{ext}"
        saved_path.write_bytes(raw_bytes)
    except Exception as exc:
        logger.warning("Could not save photo copy to Downloads folder: %s", exc)
        saved_path = None

    return raw_bytes, media_type, saved_path
