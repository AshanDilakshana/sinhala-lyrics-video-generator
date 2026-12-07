"""
Isolated Single-Photo + Sinhala Typography Compositor for Photo Editor Studio.
Uses:
- FFmpeg `libass` (HarfBuzz) + exact `FONTS_DIR` and Wijesekara/FM conversion for 100% accurate
  Sinhala pili (ස්පිලි) and 3-layer studio calligraphy glow/shadow.
- Smart punctuation/ellipsis (`...`, `…`, digits, Latin) font fallback (`Georgia` / `Segoe UI`)
  so FM-Wijesekara fonts never turn `...` into `ගගග` and missing-glyph fonts never show boxes.
- Native Windows 11 Fluent full-color emoji rendering (`seguiemj.ttf` with `embedded_color=True`)
  composited cleanly inline on the exact baseline alongside HarfBuzz-shaped Sinhala text!
"""

from __future__ import annotations

import io
import logging
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from backend.config import FONTS_DIR, TEMP_DIR
from backend.photo_editor.service import (
    PHOTOS_EXPORT_DIR,
    _apply_photo_adjustments,
    _composite_logo_layer,
)
from backend.services.font_service import (
    get_ass_font_size_multiplier,
    get_font_conversion_context,
    get_ttf_codepoints,
    resolve_ass_font_spec,
    unicode_to_wijesekara_fm,
)
from backend.services.media_service import get_ffmpeg_binary

logger = logging.getLogger("backend.photo_editor.sinhala_text")

# Matches extended Unicode emoji clusters (including ZWJ sequences, variation selectors, skin tones, flags, hearts, sparkles)
_EMOJI_CLUSTER_RE = re.compile(
    r"(?:"
    r"[\U0001F1E6-\U0001F1FF]{2}"  # Regional flags
    r"|(?:[#*0-9]\uFE0F?\u20E3)"  # Keycap emojis
    r"|(?:[\U0001F300-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF]"
    r"[\uFE0F\u200D\U0001F3FB-\U0001F3FF\U0001F300-\U0001FAFF\u2600-\u27BF]*)"
    r")"
)

_SINHALA_RUN_RE = re.compile(r"([\u0D80-\u0DFF\u200C\u200D]+(?:\s+[\u0D80-\u0DFF\u200C\u200D]+)*)")


def _get_windows_emoji_font_path() -> Optional[Path]:
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in ("seguiemj.ttf", "NotoColorEmoji.ttf"):
        p = win_fonts / name
        if p.exists():
            return p
    return None


def _hex_to_ass_bgr(hex_color: str, alpha_hex: str = "00") -> str:
    cleaned = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        cleaned = "FFFFFF"
    try:
        r = cleaned[0:2].upper()
        g = cleaned[2:4].upper()
        b = cleaned[4:6].upper()
    except Exception:
        r, g, b = "FF", "FF", "FF"
    return f"&H{alpha_hex.upper()}{b}{g}{r}"


def _apply_font_brightness_hex(hex_color: str, brightness: float) -> str:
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
        return "#FFFFFF"
    fb = max(0.4, min(2.0, float(brightness)))
    if fb < 1.0:
        r = int(round(max(0, min(255, r * fb))))
        g = int(round(max(0, min(255, g * fb))))
        b = int(round(max(0, min(255, b * fb))))
    elif fb > 1.0:
        lift = min(1.0, (fb - 1.0) * 0.65)
        r = int(round(max(0, min(255, r + (255 - r) * lift))))
        g = int(round(max(0, min(255, g + (255 - g) * lift))))
        b = int(round(max(0, min(255, b + (255 - b) * lift))))
    return f"#{r:02X}{g:02X}{b:02X}"


def _escape_ass_literal(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _font_has_codepoint(font_family: str, cp: int) -> bool:
    """Check if custom TTF file for `font_family` supports Unicode codepoint `cp`."""
    req = (font_family or "").strip().lower()
    if not FONTS_DIR.exists():
        return True
    for p in FONTS_DIR.iterdir():
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in (".ttf", ".otf"):
            if req in p.stem.lower() or p.stem.lower() in req:
                return cp in get_ttf_codepoints(p)
    return True


def _format_non_emoji_segment_for_ass(
    raw_seg: str,
    font_family: str,
    ass_font_name: str,
    font_encoding: str,
    supported_cps: Optional[Set[int]],
    punct_font_size: Optional[int] = None,
    main_font_size: Optional[int] = None,
) -> str:
    """
    Format a non-emoji text segment for ASS:
    - For FM Wijesekara / ISI fonts: convert ONLY Sinhala Unicode runs via `unicode_to_wijesekara_fm`,
      and wrap dots (`...`), ellipsis (`…`), punctuation, numbers, and English in `{\\fnGeorgia}`
      (at exact proportional `punct_font_size`) so `.` NEVER renders as `ග` and dots match stroke weight!
    - For Unicode Sinhala fonts: normalize `…` -> `...` if font lacks U+2026, and switch to
      `{\\fnGeorgia}` for any punctuation missing from the custom TTF.
    """
    if not raw_seg:
        return ""

    seg = raw_seg
    if "\u2026" in seg and (font_encoding in ("wijesekara_fm", "isi") or not _font_has_codepoint(font_family, 0x2026)):
        seg = seg.replace("\u2026", "...")

    fs_punct_tag = f"\\fs{punct_font_size}" if punct_font_size else ""
    fs_main_tag = f"\\fs{main_font_size}" if main_font_size else ""

    if font_encoding in ("wijesekara_fm", "isi"):
        parts: List[str] = []
        last = 0
        for m in _SINHALA_RUN_RE.finditer(seg):
            if m.start() > last:
                non_si = seg[last : m.start()]
                if non_si.strip():
                    parts.append(
                        f"{{\\fnGeorgia{fs_punct_tag}}}{_escape_ass_literal(non_si)}{{\\fn{ass_font_name}{fs_main_tag}}}"
                    )
                else:
                    parts.append(_escape_ass_literal(non_si))
            si_run = m.group(0)
            converted = (
                unicode_to_wijesekara_fm(si_run, supported_cps)
                if font_encoding == "wijesekara_fm"
                else si_run
            )
            parts.append(_escape_ass_literal(converted))
            last = m.end()
        if last < len(seg):
            tail = seg[last:]
            if tail.strip():
                parts.append(
                    f"{{\\fnGeorgia{fs_punct_tag}}}{_escape_ass_literal(tail)}{{\\fn{ass_font_name}{fs_main_tag}}}"
                )
            else:
                parts.append(_escape_ass_literal(tail))
        return "".join(parts)

    if "." in seg and not _font_has_codepoint(font_family, 0x2E):
        escaped = _escape_ass_literal(seg)
        return re.sub(
            r"(\.+)",
            rf"{{\\fnGeorgia{fs_punct_tag}}}\1{{\\fn{ass_font_name}{fs_main_tag}}}",
            escaped,
        )

    return _escape_ass_literal(seg)


def _split_line_by_emoji(line: str) -> List[Tuple[str, str]]:
    """Split a single line into ordered `(kind, text)` runs where `kind` is `'text'` or `'emoji'`."""
    runs: List[Tuple[str, str]] = []
    last = 0
    for m in _EMOJI_CLUSTER_RE.finditer(line):
        if m.start() > last:
            runs.append(("text", line[last : m.start()]))
        runs.append(("emoji", m.group(0)))
        last = m.end()
    if last < len(line):
        runs.append(("text", line[last:]))
    return runs


def _has_any_emoji(text: str) -> bool:
    return bool(_EMOJI_CLUSTER_RE.search(text or ""))


def _compute_canvas_dimensions(
    img_size: Tuple[int, int],
    aspect_ratio: str,
    resolution: str,
) -> Tuple[int, int]:
    is_4k = (resolution or "hd").lower().strip() == "4k"
    ratio_key = (aspect_ratio or "original").lower().strip()

    if ratio_key == "9:16":
        return (2160, 3840) if is_4k else (1080, 1920)
    if ratio_key == "4:5":
        return (2160, 2700) if is_4k else (1080, 1350)
    if ratio_key == "1:1":
        return (2160, 2160) if is_4k else (1080, 1080)

    iw, ih = max(1, img_size[0]), max(1, img_size[1])
    target_short = 2160 if is_4k else 1080
    scale = target_short / min(iw, ih)
    max_long = 3840 if is_4k else 2160
    if max(iw, ih) * scale > max_long:
        scale = max_long / max(iw, ih)
    w = max(320, int(round(iw * scale)))
    h = max(320, int(round(ih * scale)))
    w += w % 2
    h += h % 2
    return (w, h)


def _build_ass_style_and_dialogues_for_text(
    style_name: str,
    ass_text: str,
    layer: Dict[str, Any],
    scale_factor: float,
    pos_x: float,
    pos_y: float,
    an_code: int,
    include_rotation: bool = True,
) -> Tuple[str, List[str]]:
    font_family = str(layer.get("font_family", "Abhaya Libre Bold"))
    bold = bool(layer.get("bold", True))
    italic = bool(layer.get("italic", False))
    ass_font_name, effective_bold = resolve_ass_font_spec(font_family, bold)
    ass_size_mult = get_ass_font_size_multiplier(font_family)

    font_size_1080 = max(16.0, min(160.0, float(layer.get("font_size", 52))))
    scaled_font_size = max(14, int(round(font_size_1080 * ass_size_mult * scale_factor)))
    color_hex = str(layer.get("color", "#FFFFFF"))
    font_brightness = max(0.4, min(2.0, float(layer.get("font_brightness", 1.0))))
    effective_color_hex = _apply_font_brightness_hex(color_hex, font_brightness)

    opacity = max(0.05, min(1.0, float(layer.get("opacity", 1.0))))
    fg_alpha_hex = f"{int(round((1.0 - opacity) * 255)):02X}"

    thickness = max(0.0, min(4.0, float(layer.get("font_thickness", 0.0))))
    outline_width = max(0.0, min(10.0, float(layer.get("outline_width", 1.2))))
    shadow_depth = max(0.0, min(10.0, float(layer.get("shadow_depth", 2.8))))
    rotation = float(layer.get("rotation", 0.0)) if include_rotation else 0.0

    primary_ass = _hex_to_ass_bgr(effective_color_hex, fg_alpha_hex)
    is_hard_outline = outline_width > 2.2
    if thickness > 0.05 and not is_hard_outline:
        outline_ass = primary_ass
        eff_border = round(thickness * 1.15 * scale_factor, 2)
    else:
        outline_ass = _hex_to_ass_bgr("#000000", "28" if is_hard_outline else "65")
        eff_border = round(outline_width * scale_factor, 2) if is_hard_outline else 0.0

    style_line = (
        f"Style: {style_name},{ass_font_name},{scaled_font_size},"
        f"{primary_ass},{primary_ass},{outline_ass},&H00000000,"
        f"{-1 if effective_bold else 0},{-1 if italic else 0},0,0,"
        f"100,100,0,0,1,{eff_border},0,{an_code},0,0,0,1"
    )

    rot_tag = f"\\frz{-rotation:.2f}" if abs(rotation) > 0.05 else ""
    pos_tag = f"\\an{an_code}\\pos({pos_x:.1f},{pos_y:.1f}){rot_tag}"
    events: List[str] = []

    # Layer 0: Soft feathered studio ambient shadow
    if shadow_depth > 0.15:
        sh_blur = round((3.2 + shadow_depth * 2.1) * scale_factor, 2)
        sh_bord = round((1.2 + shadow_depth * 0.45) * scale_factor, 2)
        sh_off_y = round(shadow_depth * 1.15 * scale_factor, 1)
        sh_alpha_int = min(245, int(round(255 - (170 * opacity * min(1.0, 0.45 + shadow_depth * 0.12)))))
        sh_tags = (
            f"{{\\an{an_code}\\pos({pos_x:.1f},{pos_y + sh_off_y:.1f}){rot_tag}"
            f"\\1c&H000000&\\3c&H000000&\\1a&H{sh_alpha_int:02X}&\\3a&H{sh_alpha_int:02X}&"
            f"\\bord{sh_bord}\\shad0\\blur{sh_blur}}}"
        )
        events.append(f"Dialogue: 0,0:00:00.00,0:00:05.00,{style_name},,0,0,0,,{sh_tags}{ass_text}")

    # Layer 1: Luminous studio glow when font_brightness > 1.02
    glow_boost = max(0.0, min(1.0, font_brightness - 1.0))
    if glow_boost > 0.03:
        gl_blur = round((5.0 + glow_boost * 9.0) * scale_factor, 2)
        gl_bord = round((1.5 + glow_boost * 2.5) * scale_factor, 2)
        gl_alpha_int = min(245, int(round(255 - (135 * glow_boost * opacity))))
        gl_col = _hex_to_ass_bgr(effective_color_hex, "00")[4:]
        gl_tags = (
            f"{{{pos_tag}\\1c&H{gl_col}&\\3c&H{gl_col}&"
            f"\\1a&H{gl_alpha_int:02X}&\\3a&H{gl_alpha_int:02X}&\\bord{gl_bord}\\shad0\\blur{gl_blur}}}"
        )
        events.append(f"Dialogue: 1,0:00:00.00,0:00:05.00,{style_name},,0,0,0,,{gl_tags}{ass_text}")

    # Layer 2: Razor-sharp foreground
    fg_blur = round(0.35 * scale_factor, 2)
    fg_tags = f"{{{pos_tag}\\shad0\\blur{fg_blur}}}"
    events.append(f"Dialogue: 2,0:00:00.00,0:00:05.00,{style_name},,0,0,0,,{fg_tags}{ass_text}")

    return style_line, events


def _render_ass_run_to_exact_rgba(
    raw_seg: str,
    layer: Dict[str, Any],
    canvas_w: int,
    scale_factor: float,
    tmp_dir: Path,
    run_id: str,
) -> Tuple[Image.Image, int]:
    """
    Render a single HarfBuzz-shaped Sinhala text run to a mathematically EXACT RGBA image
    using the 2-background (black + white) difference matte in ONE fast FFmpeg pass!
    Returns `(rgba_strip, ink_width_px)` preserving vertical center baseline.
    """
    font_family = str(layer.get("font_family", "Abhaya Libre Bold"))
    bold = bool(layer.get("bold", True))
    ass_font_name, _ = resolve_ass_font_spec(font_family, bold)
    font_encoding, supported_cps = get_font_conversion_context(font_family)

    font_size_1080 = max(16.0, min(160.0, float(layer.get("font_size", 52))))
    px_size = max(14, int(round(font_size_1080 * scale_factor)))

    # Keep leading/trailing space width accurately!
    lead_spaces = len(raw_seg) - len(raw_seg.lstrip(" "))
    trail_spaces = len(raw_seg) - len(raw_seg.rstrip(" "))
    space_px = max(6, int(round(px_size * 0.28)))
    core_seg = raw_seg.strip(" ")

    strip_h = max(64, int(round(px_size * 3.0)))
    strip_h += strip_h % 2

    if not core_seg:
        w = max(4, (lead_spaces + trail_spaces) * space_px)
        return Image.new("RGBA", (w, strip_h), (0, 0, 0, 0)), w

    ass_size_mult = get_ass_font_size_multiplier(font_family)
    scaled_main_fs = max(14, int(round(font_size_1080 * ass_size_mult * scale_factor)))
    punct_fs = max(14, int(round(font_size_1080 * scale_factor)))

    ass_text = _format_non_emoji_segment_for_ass(
        core_seg,
        font_family,
        ass_font_name,
        font_encoding,
        supported_cps,
        punct_font_size=punct_fs,
        main_font_size=scaled_main_fs,
    )

    strip_w = max(canvas_w, int(round(len(core_seg) * px_size * 1.45)) + 200)
    strip_w = min(strip_w, 4096)
    strip_w += strip_w % 2
    pad_l = max(48, int(round(px_size * 0.9)))

    style_line, events = _build_ass_style_and_dialogues_for_text(
        style_name="RunS",
        ass_text=ass_text,
        layer=layer,
        scale_factor=scale_factor,
        pos_x=float(pad_l),
        pos_y=float(strip_h) / 2.0,
        an_code=4,  # left-middle anchored for exact width measurement
        include_rotation=False,
    )

    ass_path = tmp_dir / f"run_{run_id}.ass"
    ass_path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                f"PlayResX: {strip_w}",
                f"PlayResY: {strip_h}",
                "ScaledBorderAndShadow: yes",
                "WrapStyle: 2",
                "",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                style_line,
                "",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                *events,
                "",
            ]
        ),
        encoding="utf-8-sig",
    )

    try:
        fonts_dir_arg = os.path.relpath(FONTS_DIR.resolve(), tmp_dir.resolve()).replace("\\", "/")
    except ValueError:
        fonts_dir_arg = str(FONTS_DIR.resolve()).replace("\\", "/").replace(":", r"\:")
    safe_fonts_dir_arg = fonts_dir_arg.replace("'", r"'\''")

    dual_png = tmp_dir / f"dual_{run_id}.png"
    fc = (
        f"[0:v]format=rgb24,ass={ass_path.name}:fontsdir='{safe_fonts_dir_arg}'[blk];"
        f"[1:v]format=rgb24,ass={ass_path.name}:fontsdir='{safe_fonts_dir_arg}'[wht];"
        f"[blk][wht]vstack=inputs=2[out]"
    )
    cmd = [
        get_ffmpeg_binary(),
        "-y",
        "-f", "lavfi", "-i", f"color=c=0x000000:s={strip_w}x{strip_h}:d=1",
        "-f", "lavfi", "-i", f"color=c=0xFFFFFF:s={strip_w}x{strip_h}:d=1",
        "-filter_complex", fc,
        "-map", "[out]",
        "-frames:v", "1",
        dual_png.name,
    ]
    res = subprocess.run(cmd, cwd=str(tmp_dir.resolve()), capture_output=True)
    if res.returncode != 0 or not dual_png.exists():
        raise RuntimeError(f"FFmpeg RGBA text run failed: {res.stderr.decode(errors='ignore')[-280:]}")

    dual = np.asarray(Image.open(dual_png).convert("RGB"), dtype=np.float32)
    blk = dual[:strip_h, :, :]
    wht = dual[strip_h:, :, :]

    # Exact difference matte: alpha = 1 - mean(wht - blk) / 255
    alpha = np.clip(1.0 - np.mean(wht - blk, axis=2) / 255.0, 0.0, 1.0)
    fg = np.where(alpha[:, :, None] > 1e-4, np.clip(blk / np.maximum(alpha[:, :, None], 1e-4), 0.0, 255.0), 0.0)
    rgba = np.dstack([fg, alpha * 255.0]).astype(np.uint8)
    full_img = Image.fromarray(rgba, mode="RGBA")

    # Find horizontal ink bounds (ignore faint shadow halo far outside glyphs for tight spacing)
    core_cols = np.where(alpha.max(axis=0) > 0.14)[0]
    any_cols = np.where(alpha.max(axis=0) > 0.01)[0]
    if core_cols.size == 0 and any_cols.size == 0:
        return Image.new("RGBA", (max(4, space_px), strip_h), (0, 0, 0, 0)), max(4, space_px)

    ink_l = int(core_cols[0]) if core_cols.size else int(any_cols[0])
    ink_r = int(core_cols[-1]) + 1 if core_cols.size else int(any_cols[-1]) + 1
    halo_pad = max(12, int(round(px_size * 0.25)))
    crop_l = max(0, ink_l - halo_pad)
    crop_r = min(strip_w, ink_r + halo_pad)
    cropped = full_img.crop((crop_l, 0, crop_r, strip_h))

    # Add explicit leading/trailing space padding
    extra_l = lead_spaces * space_px
    extra_r = trail_spaces * space_px
    if extra_l > 0 or extra_r > 0:
        padded = Image.new("RGBA", (cropped.size[0] + extra_l + extra_r, strip_h), (0, 0, 0, 0))
        padded.alpha_composite(cropped, dest=(extra_l, 0))
        cropped = padded

    advance_w = (ink_r - ink_l) + extra_l + extra_r
    return cropped, max(4, advance_w)


def _render_full_color_emoji_rgba(
    emoji_str: str,
    layer: Dict[str, Any],
    scale_factor: float,
    strip_h: int,
) -> Tuple[Image.Image, int]:
    """Render a full-color Windows 11 Fluent emoji cluster (`seguiemj.ttf` embedded_color=True) with matching shadow."""
    font_size_1080 = max(16.0, min(160.0, float(layer.get("font_size", 52))))
    emj_px = max(16, int(round(font_size_1080 * 0.92 * scale_factor)))
    opacity = max(0.05, min(1.0, float(layer.get("opacity", 1.0))))
    shadow_depth = max(0.0, min(10.0, float(layer.get("shadow_depth", 2.8))))

    emj_path = _get_windows_emoji_font_path()
    if not emj_path:
        return Image.new("RGBA", (emj_px, strip_h), (0, 0, 0, 0)), emj_px

    try:
        font = ImageFont.truetype(str(emj_path), size=emj_px)
    except Exception:
        return Image.new("RGBA", (emj_px, strip_h), (0, 0, 0, 0)), emj_px

    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bbox = probe.textbbox((0, 0), emoji_str, font=font, embedded_color=True)
    ew = max(emj_px // 2, bbox[2] - bbox[0])
    eh = max(emj_px // 2, bbox[3] - bbox[1])
    pad = max(14, int(round(emj_px * 0.35)))

    w = ew + pad * 2
    h = max(strip_h, eh + pad * 2)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    dx = pad - bbox[0]
    dy = (h - eh) // 2 - bbox[1]
    draw.text((dx, dy), emoji_str, font=font, embedded_color=True)

    if opacity < 0.999:
        r, g, b, a = canvas.split()
        a = a.point(lambda p: int(round(p * opacity)))
        canvas = Image.merge("RGBA", (r, g, b, a))

    # Add soft matching drop shadow underneath the color emoji
    if shadow_depth > 0.15:
        alpha_ch = canvas.split()[3]
        sh_blur = max(2.0, (2.4 + shadow_depth * 1.4) * scale_factor)
        sh_off_y = max(1, int(round(shadow_depth * 1.1 * scale_factor)))
        sh_alpha = alpha_ch.filter(ImageFilter.GaussianBlur(radius=sh_blur))
        sh_alpha = sh_alpha.point(lambda p: int(round(p * 0.65)))
        sh_layer = Image.new("RGBA", (w, h), (0, 0, 0, 255))
        sh_layer.putalpha(sh_alpha)
        combined = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        combined.alpha_composite(sh_layer, dest=(0, sh_off_y))
        combined.alpha_composite(canvas, dest=(0, 0))
        canvas = combined

    # Center-crop vertically to match `strip_h`
    if h > strip_h:
        top = (h - strip_h) // 2
        canvas = canvas.crop((0, top, w, top + strip_h))

    return canvas, max(emj_px // 2, ew + max(4, int(round(emj_px * 0.08))))


def _composite_emoji_text_layer_rgba(
    base: Image.Image,
    layer: Dict[str, Any],
    canvas_w: int,
    canvas_h: int,
    scale_factor: float,
    tmp_dir: Path,
    layer_idx: int,
) -> Image.Image:
    """
    Render a multi-line Sinhala + Full-Color Emoji layer by compositing HarfBuzz text runs
    and full-color Windows 11 Fluent emoji runs inline on the exact shared baseline.
    """
    raw_text = str(layer.get("text", "")).strip()
    if not raw_text:
        return base

    lines = [ln for ln in raw_text.splitlines()]
    font_size_1080 = max(16.0, min(160.0, float(layer.get("font_size", 52))))
    px_size = max(14, int(round(font_size_1080 * scale_factor)))
    line_step = max(22, int(round(px_size * 1.38)))
    strip_h = max(64, int(round(px_size * 3.0)))
    strip_h += strip_h % 2

    rendered_lines: List[Tuple[Image.Image, int]] = []
    max_line_w = 1

    for li, line_str in enumerate(lines):
        runs = _split_line_by_emoji(line_str)
        pieces: List[Tuple[Image.Image, int, int]] = []  # (img, advance_w, halo_l_offset)
        total_adv = 0
        for ri, (kind, seg_text) in enumerate(runs):
            if kind == "emoji":
                img_piece, adv_w = _render_full_color_emoji_rgba(seg_text, layer, scale_factor, strip_h)
                halo_l = max(0, (img_piece.size[0] - adv_w) // 2)
            else:
                img_piece, adv_w = _render_ass_run_to_exact_rgba(
                    seg_text, layer, canvas_w, scale_factor, tmp_dir, f"l{layer_idx}_{li}_{ri}"
                )
                halo_l = max(0, (img_piece.size[0] - adv_w) // 2)
            pieces.append((img_piece, adv_w, halo_l))
            total_adv += adv_w

        pad_x = max(48, int(round(px_size * 0.8)))
        line_canvas = Image.new("RGBA", (max(4, total_adv + pad_x * 2), strip_h), (0, 0, 0, 0))
        cursor_x = pad_x
        for img_piece, adv_w, halo_l in pieces:
            dest_x = cursor_x - halo_l
            dest_y = (strip_h - img_piece.size[1]) // 2
            line_canvas.alpha_composite(img_piece, dest=(dest_x, dest_y))
            cursor_x += adv_w

        rendered_lines.append((line_canvas, total_adv))
        if total_adv > max_line_w:
            max_line_w = total_adv

    if not rendered_lines:
        return base

    pad_x = max(48, int(round(px_size * 0.8)))
    block_w = max_line_w + pad_x * 2
    block_h = strip_h + max(0, len(rendered_lines) - 1) * line_step
    block = Image.new("RGBA", (block_w, block_h), (0, 0, 0, 0))

    align = str(layer.get("align", "center")).lower().strip()
    for li, (l_img, l_adv) in enumerate(rendered_lines):
        if align == "left":
            ox = 0
        elif align == "right":
            ox = max_line_w - l_adv
        else:
            ox = (max_line_w - l_adv) // 2
        block.alpha_composite(l_img, dest=(ox, li * line_step))

    rotation = float(layer.get("rotation", 0.0))
    if abs(rotation) > 0.05:
        block = block.rotate(-rotation, resample=Image.Resampling.BICUBIC, expand=True)

    pos_x = max(0.0, min(100.0, float(layer.get("pos_x", 50.0)))) / 100.0 * canvas_w
    pos_y = max(0.0, min(100.0, float(layer.get("pos_y", 50.0)))) / 100.0 * canvas_h

    if align == "left":
        paste_x = int(round(pos_x - pad_x))
    elif align == "right":
        paste_x = int(round(pos_x - (block.size[0] - pad_x)))
    else:
        paste_x = int(round(pos_x - block.size[0] / 2.0))
    paste_y = int(round(pos_y - block.size[1] / 2.0))

    out = base.copy()
    out.alpha_composite(block, dest=(paste_x, paste_y))
    return out


def _build_multi_layer_sinhala_ass(
    text_layers: List[Dict[str, Any]],
    canvas_w: int,
    canvas_h: int,
    ass_path: Path,
) -> bool:
    """
    Generate an ASS file for all non-emoji Sinhala text layers (fast single-pass HarfBuzz burn
    with smart FM-font punctuation/ellipsis fallback so `...` never becomes `ගගග`).
    """
    scale_factor = canvas_w / 1080.0
    styles_lines: List[str] = []
    event_lines: List[str] = []

    for idx, layer in enumerate(text_layers):
        if not bool(layer.get("visible", True)):
            continue
        raw_text = str(layer.get("text", "")).strip()
        if not raw_text:
            continue

        font_family = str(layer.get("font_family", "Abhaya Libre Bold"))
        bold = bool(layer.get("bold", True))
        ass_font_name, _ = resolve_ass_font_spec(font_family, bold)
        font_encoding, supported_cps = get_font_conversion_context(font_family)
        ass_size_mult = get_ass_font_size_multiplier(font_family)
        font_size_1080 = max(16.0, min(160.0, float(layer.get("font_size", 52))))
        scaled_main_fs = max(14, int(round(font_size_1080 * ass_size_mult * scale_factor)))
        punct_fs = max(14, int(round(font_size_1080 * scale_factor)))

        formatted_lines = [
            _format_non_emoji_segment_for_ass(
                ln.strip(),
                font_family,
                ass_font_name,
                font_encoding,
                supported_cps,
                punct_font_size=punct_fs,
                main_font_size=scaled_main_fs,
            )
            for ln in raw_text.splitlines()
        ]
        ass_text = "\\N".join(formatted_lines)

        pos_x = max(0.0, min(100.0, float(layer.get("pos_x", 50.0)))) / 100.0 * canvas_w
        pos_y = max(0.0, min(100.0, float(layer.get("pos_y", 50.0)))) / 100.0 * canvas_h
        align_str = str(layer.get("align", "center")).lower().strip()
        an_code = 4 if align_str == "left" else (6 if align_str == "right" else 5)

        style_line, events = _build_ass_style_and_dialogues_for_text(
            style_name=f"TextLayer{idx}",
            ass_text=ass_text,
            layer=layer,
            scale_factor=scale_factor,
            pos_x=pos_x,
            pos_y=pos_y,
            an_code=an_code,
            include_rotation=True,
        )
        styles_lines.append(style_line)
        event_lines.extend(events)

    if not event_lines:
        return False

    ass_content = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {canvas_w}",
            f"PlayResY: {canvas_h}",
            "ScaledBorderAndShadow: yes",
            "WrapStyle: 2",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            *styles_lines,
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            *event_lines,
            "",
        ]
    )
    ass_path.write_text(ass_content, encoding="utf-8-sig")
    return True


def compose_single_photo_with_sinhala_text(
    photo_bytes: bytes,
    config: Dict[str, Any],
    logo_image_bytes: Optional[bytes] = None,
) -> Tuple[bytes, str, Optional[Path]]:
    """
    Render a single uploaded photo with transforms, color adjustments, optional dark mood tint
    & vignette, HarfBuzz-shaped Sinhala calligraphy text layers (with crisp `...` dots &
    inline full-color Windows 11 emojis), and optional 'The_Black Hart 🖤' logo at Full HD or 4K.
    """
    src = Image.open(io.BytesIO(photo_bytes))
    src = ImageOps.exif_transpose(src).convert("RGBA")

    resolution = str(config.get("resolution", "hd"))
    aspect_ratio = str(config.get("aspect_ratio", "original"))
    canvas_w, canvas_h = _compute_canvas_dimensions(src.size, aspect_ratio, resolution)
    scale_factor = canvas_w / 1080.0

    photo_cfg = config.get("photo", {}) or {}
    adjusted = _apply_photo_adjustments(src, photo_cfg).convert("RGBA")
    if bool(photo_cfg.get("flip_h", False)):
        adjusted = ImageOps.mirror(adjusted)

    iw, ih = adjusted.size
    cover_scale = max(canvas_w / max(1, iw), canvas_h / max(1, ih))
    user_scale = max(0.25, min(4.0, float(photo_cfg.get("scale", 1.0))))
    tw = max(2, int(round(iw * cover_scale * user_scale)))
    th = max(2, int(round(ih * cover_scale * user_scale)))
    resized = adjusted.resize((tw, th), Image.Resampling.LANCZOS)

    rotation = float(photo_cfg.get("rotation", 0.0))
    if abs(rotation) > 0.05:
        resized = resized.rotate(-rotation, resample=Image.Resampling.BICUBIC, expand=True)

    offset_x_px = int(round((float(photo_cfg.get("offset_x", 0.0)) / 100.0) * canvas_w))
    offset_y_px = int(round((float(photo_cfg.get("offset_y", 0.0)) / 100.0) * canvas_h))

    base = Image.new("RGBA", (canvas_w, canvas_h), (12, 12, 16, 255))
    paste_x = (canvas_w - resized.size[0]) // 2 + offset_x_px
    paste_y = (canvas_h - resized.size[1]) // 2 + offset_y_px
    base.alpha_composite(resized, dest=(paste_x, paste_y))

    # Optional dark mood tint overlay
    dark_overlay = max(0.0, min(0.8, float(photo_cfg.get("dark_overlay", 0.0))))
    if dark_overlay > 0.01:
        tint = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, int(round(dark_overlay * 255))))
        base = Image.alpha_composite(base, tint)

    # Optional cinematic dark vignette
    if bool(photo_cfg.get("vignette", False)):
        yy, xx = np.ogrid[:canvas_h, :canvas_w]
        nx = (xx - canvas_w / 2.0) / (canvas_w / 2.0)
        ny = (yy - canvas_h / 2.0) / (canvas_h / 2.0)
        dist = np.sqrt(nx * nx + ny * ny)
        vig_alpha = np.clip((dist - 0.55) / 0.85, 0.0, 1.0) ** 1.6 * 175.0
        vig_img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 255))
        vig_img.putalpha(Image.fromarray(vig_alpha.astype(np.uint8), mode="L"))
        base = Image.alpha_composite(base, vig_img)

    # Composite "The_Black Hart 🖤" Logo Layer
    logo_cfg = config.get("logo", {}) or {}
    base = _composite_logo_layer(base, logo_cfg, logo_image_bytes=logo_image_bytes)

    # Split text layers into fast plain-ASS layers vs inline full-color emoji layers
    text_layers = config.get("text_layers", []) or []
    plain_layers = [l for l in text_layers if bool(l.get("visible", True)) and str(l.get("text", "")).strip() and not _has_any_emoji(str(l.get("text", "")))]
    emoji_layers = [l for l in text_layers if bool(l.get("visible", True)) and str(l.get("text", "")).strip() and _has_any_emoji(str(l.get("text", "")))]

    tmp_dir = TEMP_DIR / f"pe_sinhala_txt_{uuid.uuid4().hex[:8]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        # 1. Fast single-pass FFmpeg libass burn for all plain (non-emoji) layers
        if plain_layers:
            ass_path = tmp_dir / "layers.ass"
            has_text = _build_multi_layer_sinhala_ass(plain_layers, canvas_w, canvas_h, ass_path)
            if has_text:
                base_png = tmp_dir / "base.png"
                out_png = tmp_dir / "rendered.png"
                base.convert("RGB").save(base_png, format="PNG")
                try:
                    fonts_dir_arg = os.path.relpath(FONTS_DIR.resolve(), tmp_dir.resolve()).replace("\\", "/")
                except ValueError:
                    fonts_dir_arg = str(FONTS_DIR.resolve()).replace("\\", "/").replace(":", r"\:")
                safe_fonts_dir_arg = fonts_dir_arg.replace("'", r"'\''")
                cmd = [
                    get_ffmpeg_binary(),
                    "-y",
                    "-i", base_png.name,
                    "-vf", f"format=rgb24,ass={ass_path.name}:fontsdir='{safe_fonts_dir_arg}'",
                    "-frames:v", "1",
                    out_png.name,
                ]
                res = subprocess.run(cmd, cwd=str(tmp_dir.resolve()), capture_output=True)
                if res.returncode != 0 or not out_png.exists():
                    raise RuntimeError(
                        f"FFmpeg Sinhala text render failed: {res.stderr.decode(errors='ignore')[-350:]}"
                    )
                base = Image.open(out_png).convert("RGBA")

        # 2. Inline HarfBuzz + Full-Color Windows 11 Emoji composite for layers containing emojis
        for e_idx, e_layer in enumerate(emoji_layers):
            base = _composite_emoji_text_layer_rgba(
                base, e_layer, canvas_w, canvas_h, scale_factor, tmp_dir, e_idx
            )

        final_img = base.convert("RGB")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    export_fmt = str(config.get("format", "png")).lower().strip()
    buf = io.BytesIO()
    if export_fmt in ("jpg", "jpeg"):
        final_img.save(buf, format="JPEG", quality=96, subsampling=0)
        ext = "jpg"
        media_type = "image/jpeg"
    else:
        final_img.save(buf, format="PNG", optimize=True)
        ext = "png"
        media_type = "image/png"

    raw_bytes = buf.getvalue()

    saved_path: Optional[Path] = None
    try:
        PHOTOS_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        saved_path = PHOTOS_EXPORT_DIR / f"The_Black_Hart_SinhalaText_{ts}.{ext}"
        saved_path.write_bytes(raw_bytes)
    except Exception as exc:
        logger.warning("Could not save photo copy to Downloads folder: %s", exc)
        saved_path = None

    return raw_bytes, media_type, saved_path
