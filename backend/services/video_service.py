import asyncio
import logging
import math
import os
import shutil
from pathlib import Path
from typing import Callable, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

from backend.config import FONTS_DIR
from backend.models import (
    ColorGradePreset,
    FrameLayout,
    LoopMode,
    LyricLine,
    VideoEditConfig,
    WordTiming,
    get_frame_layout_geometry,
)
from backend.services.hardware_service import get_video_encode_args, get_video_encoder_info
from backend.services.media_service import get_ffmpeg_binary, get_media_duration
from backend.services.subtitle_service import watermark_uses_bitmap_overlay

logger = logging.getLogger(__name__)

CANVAS_W = 1080
CANVAS_H = 1920

BT709_COLOR_FLAGS: List[str] = [
    "-colorspace",
    "bt709",
    "-color_primaries",
    "bt709",
    "-color_trc",
    "bt709",
    "-color_range",
    "tv",
]


async def _run_ffmpeg_video_encode(
    build_cmd: Callable[[List[str]], List[str]],
    quality: str = "intermediate",
    cwd: Optional[Path] = None,
) -> Tuple[int, bytes]:
    """
    Execute an FFmpeg video encoding command using auto-detected GPU acceleration
    (`h264_nvenc` / `h264_videotoolbox` / `h264_qsv` / `h264_amf`) when available,
    automatically falling back to CPU `libx264` if no GPU exists or if GPU encoding fails.
    """
    enc_info = get_video_encoder_info()
    use_gpu = enc_info["mode"] == "gpu"
    cmd = build_cmd(get_video_encode_args(quality=quality, force_cpu=not use_gpu))
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd.resolve()) if cwd else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0 and use_gpu:
        logger.warning(
            "GPU video encoder '%s' failed (rc=%s); retrying seamlessly on CPU (libx264): %s",
            enc_info["encoder"],
            proc.returncode,
            stderr.decode("utf-8", errors="replace")[-220:],
        )
        cpu_cmd = build_cmd(get_video_encode_args(quality=quality, force_cpu=True))
        proc = await asyncio.create_subprocess_exec(
            *cpu_cmd,
            cwd=str(cwd.resolve()) if cwd else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
    return int(proc.returncode or 0), stderr


def _build_css_vignette_layer(card_w: int, card_h: int) -> Image.Image:
    """
    Build an RGBA layer replicating Live Canvas CSS:
    `radial-gradient(circle, rgba(0,0,0,0) 48%, rgba(0,0,0,0.68) 100%)`
    using farthest-corner circle radius centered inside (card_w, card_h).
    """
    import numpy as np

    radius = 0.5 * math.sqrt(card_w * card_w + card_h * card_h)
    yy, xx = np.ogrid[0:card_h, 0:card_w]
    cx = (card_w - 1) / 2.0
    cy = (card_h - 1) / 2.0
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    norm = dist / max(radius, 1.0)
    alpha_f = np.clip((norm - 0.48) / 0.52, 0.0, 1.0) * 0.68 * 255.0
    alpha_u8 = np.rint(alpha_f).astype(np.uint8)

    rgba = np.zeros((card_h, card_w, 4), dtype=np.uint8)
    rgba[..., 3] = alpha_u8
    return Image.fromarray(rgba, mode="RGBA")


def create_rounded_card_mask_png(
    output_png_path: Path,
    frame_layout: FrameLayout = FrameLayout.ROUNDED_SQUARE_CARD,
    corner_radius: int = 48,
) -> Tuple[Path, int, int, int, int]:
    """
    Generate an anti-aliased 1080x1920 RGBA PNG overlay frame/mask for all supported
    Video Studio templates with transparent interior video cutout.

    Returns:
        Tuple[Path, card_w, card_h, pad_x, pad_y]
    """
    card_w, card_h, pad_x, pad_y = get_frame_layout_geometry(frame_layout, CANVAS_W, CANVAS_H)

    scale = 2
    hi_w, hi_h = CANVAS_W * scale, CANVAS_H * scale
    x0 = pad_x * scale
    y0 = pad_y * scale
    x1 = (pad_x + card_w) * scale
    y1 = (pad_y + card_h) * scale
    r = max(0, corner_radius) * scale

    if frame_layout == FrameLayout.POLAROID_CINEMA:
        mask_img = Image.new("RGBA", (hi_w, hi_h), (11, 11, 14, 255))
        # Subtle drop shadow under ivory Polaroid mat
        shadow_layer = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shadow_layer)
        shadow_draw.rounded_rectangle(
            [50 * scale, (370 + 14) * scale, 1030 * scale, (1550 + 14) * scale],
            radius=24 * scale,
            fill=(0, 0, 0, 175),
        )
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=18 * scale))
        mask_img = Image.alpha_composite(mask_img, shadow_layer)

        draw = ImageDraw.Draw(mask_img)
        # Ivory Polaroid paper mat
        draw.rounded_rectangle(
            [50 * scale, 370 * scale, 1030 * scale, 1550 * scale],
            radius=22 * scale,
            fill=(244, 241, 234, 255),
            outline=(214, 209, 198, 255),
            width=2 * scale,
        )
        # Inner bevel around photo aperture
        draw.rounded_rectangle(
            [x0 - 2 * scale, y0 - 2 * scale, x1 + 2 * scale, y1 + 2 * scale],
            radius=10 * scale,
            outline=(205, 199, 188, 255),
            width=3 * scale,
        )
        # Transparent video window cutout
        draw.rounded_rectangle([x0, y0, x1, y1], radius=8 * scale, fill=(0, 0, 0, 0))
    elif frame_layout == FrameLayout.NEON_GLOW_FRAME:
        mask_img = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 255))
        glow_layer = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        # Outer ambient cyan & rose dual neon halo
        gd.arc(
            [x0 - 4 * scale, y0 - 4 * scale, x0 + 2 * r, y0 + 2 * r],
            start=180,
            end=270,
            fill=(34, 211, 238, 235),
            width=12 * scale,
        )
        gd.line([(x0, y0 + r), (x0, (y0 + y1) // 2)], fill=(34, 211, 238, 235), width=12 * scale)
        gd.line([(x0 + r, y0), ((x0 + x1) // 2, y0)], fill=(34, 211, 238, 235), width=12 * scale)
        gd.rounded_rectangle(
            [x0 - 2 * scale, y0 - 2 * scale, x1 + 2 * scale, y1 + 2 * scale],
            radius=r,
            outline=(244, 63, 94, 210),
            width=10 * scale,
        )
        gd.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=r,
            outline=(34, 211, 238, 225),
            width=6 * scale,
        )
        outer_halo = glow_layer.filter(ImageFilter.GaussianBlur(radius=20 * scale))
        inner_halo = glow_layer.filter(ImageFilter.GaussianBlur(radius=6 * scale))
        mask_img = Image.alpha_composite(mask_img, outer_halo)
        mask_img = Image.alpha_composite(mask_img, inner_halo)

        draw = ImageDraw.Draw(mask_img)
        draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=r,
            outline=(165, 243, 252, 235),
            width=4 * scale,
        )
        # Keep video interior 100% transparent & crisp
        cut_pad = 3 * scale
        draw.rounded_rectangle(
            [x0 + cut_pad, y0 + cut_pad, x1 - cut_pad, y1 - cut_pad],
            radius=max(0, r - cut_pad),
            fill=(0, 0, 0, 0),
        )
    elif frame_layout == FrameLayout.CINEMA_WIDESCREEN:
        mask_img = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 255))
        draw = ImageDraw.Draw(mask_img)
        # Transparent edge-to-edge widescreen window
        draw.rectangle([0, y0, hi_w, y1], fill=(0, 0, 0, 0))
        # Crisp champagne-gold anamorphic hairline borders along top & bottom letterbox bars
        gold_rgba = (251, 191, 36, 175)
        draw.rectangle([0, max(0, y0 - 3 * scale), hi_w, y0], fill=gold_rgba)
        draw.rectangle([0, y1, hi_w, min(hi_h, y1 + 3 * scale)], fill=gold_rgba)
    else:
        mask_img = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 255))
        draw = ImageDraw.Draw(mask_img)
        draw.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=(0, 0, 0, 0))

    final_mask = mask_img.resize((CANVAS_W, CANVAS_H), resample=Image.Resampling.LANCZOS)
    final_mask.save(output_png_path, format="PNG")
    return output_png_path, card_w, card_h, pad_x, pad_y


def _parse_hex_rgb(
    hex_color: str, fallback: Tuple[int, int, int] = (248, 250, 252)
) -> Tuple[int, int, int]:
    """Parse a hex color into an RGB tuple, returning fallback on invalid input."""
    try:
        rgb = ImageColor.getrgb((hex_color or "").strip() or "#f8fafc")
        return int(rgb[0]), int(rgb[1]), int(rgb[2])
    except Exception:
        return fallback


def _load_dual_outer_mask(mask_id: str, width: int, height: int) -> Image.Image:
    """Load and resize a torn-paper / cutout template mask (255 = photo zone, 0 = video cutout)."""
    from backend.photo_editor.templates_store import DEFAULT_TEMPLATE_PATH, resolve_template_path

    tpl_path = resolve_template_path(mask_id) or DEFAULT_TEMPLATE_PATH
    if tpl_path and tpl_path.exists():
        raw = Image.open(tpl_path).convert("RGBA").resize(
            (width, height), resample=Image.Resampling.LANCZOS
        )
        alpha = raw.getchannel("A")
        extrema = alpha.getextrema()
        if extrema[0] < 245:
            return alpha
        return raw.convert("L")

    # Fallback horizontal letterbox bands (opaque top & bottom quarters, clear middle cutout)
    fallback = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(fallback)
    draw.rectangle([0, 0, width, height // 4], fill=255)
    draw.rectangle([0, (height * 3) // 4, width, height], fill=255)
    return fallback


def _split_top_bottom_masks(
    outer_mask: Image.Image,
) -> Tuple[
    Image.Image,
    Image.Image,
    Tuple[int, int, int, int],
    Tuple[int, int, int, int],
]:
    """Split an outer cutout mask per column at the transparent gap midpoint."""
    arr = np.array(outer_mask, dtype=np.uint8)
    h, w = arr.shape
    top_arr = np.zeros_like(arr)
    bot_arr = np.zeros_like(arr)

    for x in range(w):
        empty_ys = np.where(arr[:, x] < 128)[0]
        split_y = (int(empty_ys[0]) + int(empty_ys[-1])) // 2 if len(empty_ys) > 0 else h // 2
        top_arr[:split_y, x] = arr[:split_y, x]
        bot_arr[split_y:, x] = arr[split_y:, x]

    def _bbox(mask_arr: np.ndarray, default_box: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
        ys, xs = np.where(mask_arr > 8)
        if len(ys) == 0:
            return default_box
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        return x0, y0, max(1, x1 - x0), max(1, y1 - y0)

    top_box = _bbox(top_arr, (0, 0, w, h // 2))
    bot_box = _bbox(bot_arr, (0, h // 2, w, h - h // 2))
    return (
        Image.fromarray(top_arr, mode="L"),
        Image.fromarray(bot_arr, mode="L"),
        top_box,
        bot_box,
    )


def _css_contrast(rgb: np.ndarray, c: float) -> np.ndarray:
    return np.clip((rgb - 0.5) * c + 0.5, 0.0, 1.0)


def _css_brightness(rgb: np.ndarray, b: float) -> np.ndarray:
    return np.clip(rgb * b, 0.0, 1.0)


def _css_saturate(rgb: np.ndarray, s: float) -> np.ndarray:
    luma = (0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2])[:, :, None]
    return np.clip(luma + (rgb - luma) * s, 0.0, 1.0)


def _css_grayscale(rgb: np.ndarray, amount: float) -> np.ndarray:
    return _css_saturate(rgb, max(0.0, 1.0 - amount))


def _css_sepia(rgb: np.ndarray, amount: float) -> np.ndarray:
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    sep = np.stack(
        [
            0.393 * r + 0.769 * g + 0.189 * b,
            0.349 * r + 0.686 * g + 0.168 * b,
            0.272 * r + 0.534 * g + 0.131 * b,
        ],
        axis=-1,
    )
    a = max(0.0, min(1.0, amount))
    return np.clip(rgb * (1.0 - a) + sep * a, 0.0, 1.0)


def _apply_dual_photo_filter(
    photo_rgba: Image.Image,
    filter_preset: str = "original",
    brightness: float = 0.0,
) -> Image.Image:
    """Apply W3C-matched photo filter preset and darkness/brightness adjustment to photo RGB only."""
    preset = (filter_preset or "original").strip() or "original"
    b_delta = float(brightness)
    if preset == "original" and abs(b_delta) < 1e-4:
        return photo_rgba

    arr = np.asarray(photo_rgba.convert("RGBA"))
    rgb = arr[:, :, :3].astype(np.float32) / 255.0
    alpha = arr[:, :, 3]

    if preset == "moody_dark":
        rgb = _css_contrast(rgb, 1.18)
        rgb = _css_saturate(rgb, 0.78)
        rgb = _css_brightness(rgb, 0.88)
    elif preset == "warm_vintage":
        rgb = _css_sepia(rgb, 0.32)
        rgb = _css_contrast(rgb, 1.06)
        rgb = _css_saturate(rgb, 1.18)
    elif preset == "bw_noir":
        rgb = _css_grayscale(rgb, 1.0)
        rgb = _css_contrast(rgb, 1.22)
    elif preset == "dreamy_fade":
        rgb = _css_contrast(rgb, 0.92)
        rgb = _css_saturate(rgb, 1.15)
        rgb = _css_brightness(rgb, 1.06)
        rgb = _css_sepia(rgb, 0.10)

    b_mult = max(0.2, min(1.8, 1.0 + b_delta))
    if abs(b_mult - 1.0) > 1e-4:
        rgb = _css_brightness(rgb, b_mult)

    out_rgb = np.clip(np.rint(rgb * 255.0), 0, 255).astype(np.uint8)
    out_rgba = np.dstack([out_rgb, alpha])
    return Image.fromarray(out_rgba, mode="RGBA")


def _render_half_photo_layer(
    photo_path: Optional[Path],
    half_mask: Image.Image,
    box: Tuple[int, int, int, int],
    scale: float,
    offset_x: float,
    offset_y: float,
    canvas_w: int,
    canvas_h: int,
    fallback_rgb: Tuple[int, int, int],
    brightness: float = 0.0,
    filter_preset: str = "original",
) -> Image.Image:
    """Cover-fit an optional photo into its top or bottom mask region and apply its alpha mask."""
    layer = Image.new("RGBA", (canvas_w, canvas_h), (*fallback_rgb, 255))
    if photo_path is not None and photo_path.exists():
        box_x, box_y, box_w, box_h = box
        with Image.open(photo_path) as raw_img:
            photo = ImageOps.exif_transpose(raw_img).convert("RGBA")
        iw, ih = photo.size
        if iw > 0 and ih > 0:
            base_scale = max(box_w / float(iw), box_h / float(ih))
            final_scale = base_scale * max(0.2, min(4.0, float(scale)))
            new_w = max(1, int(round(iw * final_scale)))
            new_h = max(1, int(round(ih * final_scale)))
            resized = photo.resize((new_w, new_h), resample=Image.Resampling.LANCZOS)
            resized = _apply_dual_photo_filter(resized, filter_preset, brightness)
            cx = box_x + box_w / 2.0 + (float(offset_x) / 100.0) * canvas_w
            cy = box_y + box_h / 2.0 + (float(offset_y) / 100.0) * canvas_h
            paste_x = int(round(cx - new_w / 2.0))
            paste_y = int(round(cy - new_h / 2.0))
            layer.paste(resized, (paste_x, paste_y), resized)

    layer.putalpha(half_mask)
    return layer


def create_dual_photo_overlay_mask_png(
    output_png_path: Path,
    mask_id: str = "classic_torn_paper",
    top_photo_path: Optional[Path] = None,
    bottom_photo_path: Optional[Path] = None,
    top_scale: float = 1.0,
    top_offset_x: float = 0.0,
    top_offset_y: float = 0.0,
    bottom_scale: float = 1.0,
    bottom_offset_x: float = 0.0,
    bottom_offset_y: float = 0.0,
    edge_shadow: bool = True,
    edge_border_px: int = 0,
    edge_border_color: str = "#f8fafc",
    top_brightness: float = 0.0,
    bottom_brightness: float = 0.0,
    top_filter: str = "original",
    bottom_filter: str = "original",
) -> Tuple[Path, int, int, int, int]:
    """
    Build a full 1080x1920 RGBA overlay with Top & Bottom photos clipped to a torn-paper /
    cutout template and a 100% transparent center window for the video to play through.
    """
    output_png_path.parent.mkdir(parents=True, exist_ok=True)
    outer_mask = _load_dual_outer_mask(mask_id, CANVAS_W, CANVAS_H)
    top_mask, bot_mask, top_box, bot_box = _split_top_bottom_masks(outer_mask)

    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))

    if edge_shadow:
        blurred = outer_mask.filter(ImageFilter.GaussianBlur(radius=18))
        shadow_alpha = blurred.point(lambda a: int(a * 0.68))
        shifted_alpha = Image.new("L", (CANVAS_W, CANVAS_H), 0)
        shifted_alpha.paste(shadow_alpha, (0, 4))
        shadow_layer = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        shadow_layer.putalpha(shifted_alpha)
        canvas = Image.alpha_composite(canvas, shadow_layer)

    border_px = max(0, min(20, int(edge_border_px)))
    if border_px > 0:
        dilated = outer_mask.filter(ImageFilter.MaxFilter(size=border_px * 2 + 1))
        border_rgb = _parse_hex_rgb(edge_border_color)
        border_layer = Image.new("RGBA", (CANVAS_W, CANVAS_H), (*border_rgb, 255))
        border_layer.putalpha(dilated)
        canvas = Image.alpha_composite(canvas, border_layer)

    top_layer = _render_half_photo_layer(
        photo_path=top_photo_path,
        half_mask=top_mask,
        box=top_box,
        scale=top_scale,
        offset_x=top_offset_x,
        offset_y=top_offset_y,
        canvas_w=CANVAS_W,
        canvas_h=CANVAS_H,
        fallback_rgb=(20, 22, 30),
        brightness=top_brightness,
        filter_preset=top_filter,
    )
    bot_layer = _render_half_photo_layer(
        photo_path=bottom_photo_path,
        half_mask=bot_mask,
        box=bot_box,
        scale=bottom_scale,
        offset_x=bottom_offset_x,
        offset_y=bottom_offset_y,
        canvas_w=CANVAS_W,
        canvas_h=CANVAS_H,
        fallback_rgb=(16, 18, 25),
        brightness=bottom_brightness,
        filter_preset=bottom_filter,
    )

    canvas = Image.alpha_composite(canvas, top_layer)
    canvas = Image.alpha_composite(canvas, bot_layer)
    canvas.save(output_png_path, format="PNG")
    return output_png_path, CANVAS_W, CANVAS_H, 0, 0


def create_watermark_overlay_png(
    output_png_path: Path,
    watermark_text: str,
    frame_layout: FrameLayout,
    card_w: int,
    card_h: int,
    pad_x: int,
    pad_y: int,
    watermark_size: int = 15,
    watermark_pos_x_percent: int = 50,
    watermark_pos_y_percent: int = 98,
) -> Optional[Tuple[Path, int, int]]:
    """
    Render an RGBA PNG watermark at `(watermark_pos_x_percent, watermark_pos_y_percent)`
    inside the card when `watermark_text` contains emoji glyphs (e.g. `The_Black Hart 🖤`)
    that libass cannot shape cleanly.

    Returns `(png_path, overlay_x, overlay_y)` or `None` if plain ASS handles it.
    """
    clean_wm = (watermark_text or "").strip()
    if not clean_wm or not watermark_uses_bitmap_overlay(clean_wm):
        return None

    scale = 2
    wm_sz = max(8, min(48, int(watermark_size)))
    txt_size = wm_sz * scale
    emoji_size = wm_sz  # Scaled cleanly from Apple Color Emoji strike (20/32/48)

    win_fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"

    text_font = None
    for fpath in (
        "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "/System/Library/Fonts/Times.ttc",
        str(win_fonts_dir / "georgiai.ttf"),
        str(win_fonts_dir / "georgia.ttf"),
        str(win_fonts_dir / "timesi.ttf"),
        str(win_fonts_dir / "times.ttf"),
        str(win_fonts_dir / "arial.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
        str(FONTS_DIR / "AbhayaLibre-Regular.ttf"),
    ):
        if Path(fpath).is_file():
            try:
                text_font = ImageFont.truetype(fpath, txt_size)
                break
            except Exception:
                continue
    if text_font is None:
        text_font = ImageFont.load_default()

    emoji_font = None
    emoji_strike = emoji_size
    emoji_candidates = (
        (Path("/System/Library/Fonts/Apple Color Emoji.ttc"), (48, 32, 20)),
        (win_fonts_dir / "seguiemj.ttf", (48, 32, emoji_size * scale)),
        (Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"), (109, 48)),
    )
    for emoji_path, strike_sizes in emoji_candidates:
        if emoji_path.is_file():
            for cand_sz in strike_sizes:
                try:
                    emoji_font = ImageFont.truetype(str(emoji_path), max(12, int(cand_sz)))
                    emoji_strike = max(12, int(cand_sz))
                    break
                except Exception:
                    continue
        if emoji_font is not None:
            break

    def _safe_emoji_bbox(draw_obj: ImageDraw.ImageDraw, seg_text: str) -> Tuple[int, int, int, int]:
        try:
            return draw_obj.textbbox((0, 0), seg_text, font=emoji_font, embedded_color=True)
        except Exception:
            return draw_obj.textbbox((0, 0), seg_text, font=emoji_font)

    def _safe_emoji_draw(draw_obj: ImageDraw.ImageDraw, xy: Tuple[int, int], seg_text: str) -> None:
        try:
            draw_obj.text(xy, seg_text, font=emoji_font, embedded_color=True)
        except Exception:
            draw_obj.text(xy, seg_text, font=emoji_font, fill=(255, 255, 255, 215))

    # Split text into contiguous non-emoji vs emoji runs
    runs: List[Tuple[bool, str]] = []
    for ch in clean_wm:
        if ord(ch) in (0xFE0F, 0xFE0E, 0x200D):
            if runs and runs[-1][0]:
                runs[-1] = (True, runs[-1][1] + ch)
            continue
        is_emo = ord(ch) >= 0x2600
        if runs and runs[-1][0] == is_emo:
            runs[-1] = (is_emo, runs[-1][1] + ch)
        else:
            runs.append((is_emo, ch))

    tmp_img = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    tmp_draw = ImageDraw.Draw(tmp_img)

    target_emoji_hi = emoji_size * scale
    total_w_hi = 0
    max_h_hi = txt_size + 12
    run_metrics: List[Tuple[bool, str, int]] = []
    for is_emo, seg in runs:
        if is_emo and emoji_font is not None:
            bbox = _safe_emoji_bbox(tmp_draw, seg)
            seg_w = max(1, bbox[2] - bbox[0])
            seg_h = max(1, bbox[3] - bbox[1])
            drawn_w = int(round(seg_w * (target_emoji_hi / max(seg_h, emoji_strike))))
        else:
            bbox = tmp_draw.textbbox((0, 0), seg, font=text_font)
            drawn_w = max(1, int(round(bbox[2] - bbox[0])))
        run_metrics.append((is_emo, seg, drawn_w))
        total_w_hi += drawn_w

    pad_hi = 8
    wm_w_hi = total_w_hi + pad_hi * 2
    wm_h_hi = max_h_hi + pad_hi
    canvas_hi = Image.new("RGBA", (wm_w_hi, wm_h_hi), (0, 0, 0, 0))
    draw_hi = ImageDraw.Draw(canvas_hi)

    cur_x = pad_hi
    baseline_y = pad_hi // 2
    for is_emo, seg, drawn_w in run_metrics:
        if is_emo and emoji_font is not None:
            bbox = _safe_emoji_bbox(draw_hi, seg)
            bw = max(1, bbox[2] - bbox[0])
            bh = max(1, bbox[3] - bbox[1])
            emo_patch = Image.new("RGBA", (bw + 8, bh + 8), (0, 0, 0, 0))
            _safe_emoji_draw(ImageDraw.Draw(emo_patch), (4 - bbox[0], 4 - bbox[1]), seg)
            emo_scaled = emo_patch.resize(
                (drawn_w + 4, target_emoji_hi),
                resample=Image.Resampling.LANCZOS,
            )
            # Attenuate alpha slightly so emoji matches subtle watermark opacity
            r_c, g_c, b_c, a_c = emo_scaled.split()
            a_c = a_c.point(lambda p: int(p * 0.82))
            emo_scaled = Image.merge("RGBA", (r_c, g_c, b_c, a_c))
            emo_y = baseline_y + max(0, (txt_size - target_emoji_hi) // 2) + 2
            canvas_hi.alpha_composite(emo_scaled, (cur_x, emo_y))
        else:
            # Soft shadow + subtle white watermark text matching Georgia ASS watermark
            draw_hi.text((cur_x + 2, baseline_y + 2), seg, font=text_font, fill=(0, 0, 0, 145))
            draw_hi.text((cur_x, baseline_y), seg, font=text_font, fill=(255, 255, 255, 195))
        cur_x += drawn_w

    wm_w = max(2, wm_w_hi // scale)
    wm_h = max(2, wm_h_hi // scale)
    final_wm = canvas_hi.resize((wm_w, wm_h), resample=Image.Resampling.LANCZOS)
    final_wm.save(output_png_path, format="PNG")

    anchor_x = int(pad_x + (max(5, min(95, watermark_pos_x_percent)) / 100.0) * card_w)
    anchor_y = int(pad_y + (max(4, min(99, watermark_pos_y_percent)) / 100.0) * card_h)

    overlay_x = max(0, min(CANVAS_W - wm_w, anchor_x - wm_w // 2))
    overlay_y = max(0, min(CANVAS_H - wm_h, anchor_y - wm_h // 2))
    return output_png_path, overlay_x, overlay_y


def _get_color_grade_filter(edit_config: VideoEditConfig) -> str:
    """
    Replicate Live Canvas's CSS `filter` pipeline (`buildLiveCssFilter` in `page.tsx`)
    pixel-for-pixel in sRGB (`rgb24`) space:
      `contrast(c_eff) brightness(b_eff) saturate(s_eff) [sepia(t) | grayscale(1)]`
    (Vignette is composited inside `create_rounded_card_mask_png` using the exact CSS radial gradient.)
    """
    preset = edit_config.color_grade
    b_mult = max(0.0, 1.0 + edit_config.brightness)
    c_mult = max(0.0, edit_config.contrast)
    s_mult = max(0.0, edit_config.saturation)

    sepia_t = 0.0
    if preset == ColorGradePreset.GOLDEN_SUNSET:
        c_eff = 1.12 * c_mult
        b_eff = 0.98 * b_mult
        s_eff = 1.35 * s_mult
        sepia_t = 0.18
    elif preset == ColorGradePreset.MOODY_CINEMA:
        c_eff = 1.24 * c_mult
        b_eff = 0.94 * b_mult
        s_eff = 1.08 * s_mult
    elif preset == ColorGradePreset.DREAMY_PASTEL:
        c_eff = 0.95 * c_mult
        b_eff = 1.04 * b_mult
        s_eff = 1.15 * s_mult
    elif preset == ColorGradePreset.BLACK_AND_WHITE:
        c_eff = 1.15 * c_mult
        b_eff = b_mult
        s_eff = 0.0
    else:
        c_eff = c_mult
        b_eff = b_mult
        s_eff = s_mult

    filters: List[str] = []

    # 1. W3C CSS contrast(c_eff) -> brightness(b_eff) in sRGB [0..255]
    if abs(c_eff - 1.0) > 0.001 or abs(b_eff - 1.0) > 0.001:
        lut_expr = f"clip(clip((val-127.5)*{c_eff:.4f}+127.5,0,255)*{b_eff:.4f},0,255)"
        filters.append(f"lutrgb=r='{lut_expr}':g='{lut_expr}':b='{lut_expr}'")

    # 2. W3C CSS saturate(s_eff) (also handles grayscale(1) when s_eff == 0.0)
    if abs(s_eff - 1.0) > 0.001:
        lum_r, lum_g, lum_b = 0.2126, 0.7152, 0.0722
        filters.append(
            "colorchannelmixer="
            f"rr={lum_r + (1.0 - lum_r) * s_eff:.5f}:rg={lum_g - lum_g * s_eff:.5f}:rb={lum_b - lum_b * s_eff:.5f}:"
            f"gr={lum_r - lum_r * s_eff:.5f}:gg={lum_g + (1.0 - lum_g) * s_eff:.5f}:gb={lum_b - lum_b * s_eff:.5f}:"
            f"br={lum_r - lum_r * s_eff:.5f}:bg={lum_g - lum_g * s_eff:.5f}:bb={lum_b + (1.0 - lum_b) * s_eff:.5f}"
        )

    # 3. W3C CSS sepia(sepia_t) for Golden Sunset
    if sepia_t > 0.001:
        t = sepia_t
        filters.append(
            "colorchannelmixer="
            f"rr={1.0 - 0.607 * t:.5f}:rg={0.769 * t:.5f}:rb={0.189 * t:.5f}:"
            f"gr={0.349 * t:.5f}:gg={1.0 - 0.314 * t:.5f}:gb={0.168 * t:.5f}:"
            f"br={0.272 * t:.5f}:bg={0.534 * t:.5f}:bb={1.0 - 0.869 * t:.5f}"
        )

    return ",".join(filters) if filters else "null"


async def _build_smooth_looped_video_to_duration(
    base_visual: Path,
    visual_dur: float,
    target_duration: float,
    job_temp_dir: Path,
    loop_mode: LoopMode,
) -> Path:
    """
    When the provided video's duration (`visual_dur`) is shorter than the song's duration
    (`target_duration`), smoothly replay/loop the video to match `target_duration`:
      - For `CROSSFADE` or `NORMAL` (or long clips > 15s):
        Creates a seamless self-crossfading loop unit (`xfade=transition=fade`) where the
        tail of each replay dissolves smoothly into the head of the next replay with zero jump-cut!
      - For `PINGPONG` (on short clips <= 15s):
        Creates a forward + reverse boomerang unit and repeats it to cover `target_duration`.
    """
    ffmpeg_bin = get_ffmpeg_binary()

    # Option A: Ping-Pong Boomerang (Forward + Reverse) for short clips <= 15s
    if loop_mode == LoopMode.PINGPONG and visual_dur <= 15.0:
        boomerang_unit = job_temp_dir / "boomerang_unit.mp4"
        fc = (
            "[0:v]split=2[fwd][rev_in];"
            "[rev_in]reverse[rev];"
            "[fwd][rev]concat=n=2:v=1:a=0,fps=30,format=yuv420p[vout]"
        )
        boom_rc, stderr = await _run_ffmpeg_video_encode(
            lambda v_enc: [
                ffmpeg_bin,
                "-y",
                "-i",
                str(base_visual.resolve()),
                "-an",
                "-filter_complex",
                fc,
                "-map",
                "[vout]",
                *v_enc,
                *BT709_COLOR_FLAGS,
                "-loglevel",
                "error",
                str(boomerang_unit.resolve()),
            ],
            quality="intermediate",
        )
        if boom_rc == 0 and boomerang_unit.exists():
            unit_dur = await get_media_duration(boomerang_unit)
            repeats = max(2, int(math.ceil((target_duration + 1.0) / max(unit_dur, 0.5))))
            loop_list_txt = job_temp_dir / "boomerang_concat.txt"
            loop_list_txt.write_text(
                "\n".join([f"file '{boomerang_unit.name}'" for _ in range(repeats)]),
                encoding="utf-8",
            )
            full_looped = job_temp_dir / "full_looped_visual.mp4"
            c_proc = await asyncio.create_subprocess_exec(
                ffmpeg_bin,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(loop_list_txt.resolve()),
                "-c",
                "copy",
                "-loglevel",
                "error",
                str(full_looped.resolve()),
                cwd=str(job_temp_dir.resolve()),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await c_proc.communicate()
            if c_proc.returncode == 0 and full_looped.exists():
                return full_looped

    # Option B: Smooth Crossfade Replay (Default & Fallback)
    # Crossfade duration `d`: 0.65s for Crossfade mode, 0.40s for Normal smooth replay
    if visual_dur >= 2.0:
        fade_d = 0.40 if loop_mode == LoopMode.NORMAL else 0.65
        d = round(min(fade_d, visual_dur * 0.20), 2)
        offset = round(visual_dur - 2 * d, 2)

        if d >= 0.20 and offset > 0.20:
            head_intro = job_temp_dir / "loop_head_intro.mp4"
            seamless_unit = job_temp_dir / "loop_seamless_unit.mp4"

            # 1. Extract the very first `d` seconds so Play #1 starts at frame 0.00s
            head_rc, _ = await _run_ffmpeg_video_encode(
                lambda v_enc: [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(base_visual.resolve()),
                    "-an",
                    "-vf",
                    f"trim=start=0:end={d},setpts=PTS-STARTPTS,fps=30,format=yuv420p",
                    *v_enc,
                    *BT709_COLOR_FLAGS,
                    "-loglevel",
                    "error",
                    str(head_intro.resolve()),
                ],
                quality="intermediate",
            )

            # 2. Build `seamless_unit` = BODY (d..D) crossfaded at the end with HEAD (0..d)
            fc = (
                f"[0:v]split=2[v_body_in][v_head_in];"
                f"[v_body_in]trim=start={d}:end={visual_dur:.2f},setpts=PTS-STARTPTS[body];"
                f"[v_head_in]trim=start=0:end={d},setpts=PTS-STARTPTS[head];"
                f"[body][head]xfade=transition=fade:duration={d}:offset={offset},fps=30,format=yuv420p[vout]"
            )
            unit_rc, _ = await _run_ffmpeg_video_encode(
                lambda v_enc: [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(base_visual.resolve()),
                    "-an",
                    "-filter_complex",
                    fc,
                    "-map",
                    "[vout]",
                    *v_enc,
                    *BT709_COLOR_FLAGS,
                    "-loglevel",
                    "error",
                    str(seamless_unit.resolve()),
                ],
                quality="intermediate",
            )

            if head_rc == 0 and unit_rc == 0 and seamless_unit.exists():
                unit_dur = await get_media_duration(seamless_unit)
                repeats = max(2, int(math.ceil((target_duration + 1.5) / max(unit_dur, 0.5))))
                entries = [f"file '{head_intro.name}'"] + [
                    f"file '{seamless_unit.name}'" for _ in range(repeats)
                ]
                loop_list_txt = job_temp_dir / "smooth_loop_concat.txt"
                loop_list_txt.write_text("\n".join(entries), encoding="utf-8")

                full_looped = job_temp_dir / "full_looped_visual.mp4"
                c_proc = await asyncio.create_subprocess_exec(
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(loop_list_txt.resolve()),
                    "-c",
                    "copy",
                    "-loglevel",
                    "error",
                    str(full_looped.resolve()),
                    cwd=str(job_temp_dir.resolve()),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                await c_proc.communicate()
                if c_proc.returncode == 0 and full_looped.exists():
                    looped_dur = await get_media_duration(full_looped)
                    logger.info(
                        "Built smooth crossfade replay video: %.2fs -> %.2fs (song target=%.2fs)",
                        visual_dur,
                        looped_dur,
                        target_duration,
                    )
                    return full_looped

    return base_visual


async def _blend_multiple_clips_with_xfade(
    normalized_clips: List[Path],
    job_temp_dir: Path,
    loop_mode: LoopMode = LoopMode.CROSSFADE,
) -> Optional[Path]:
    """
    Smoothly blend 2+ normalized video clips (`Clip 1 -> Clip 2 -> Clip 3...`) using
    FFmpeg `xfade=transition=fade` so multi-clip mixes dissolve seamlessly instead of hard-cutting.
    """
    if len(normalized_clips) < 2 or len(normalized_clips) > 12:
        return None

    durations: List[float] = []
    for p in normalized_clips:
        d = await get_media_duration(p)
        if d < 1.1:
            return None
        durations.append(d)

    fade_base = 0.45 if loop_mode == LoopMode.NORMAL else 0.65
    fade_d = round(min(fade_base, min(durations) * 0.25), 2)
    if fade_d < 0.20:
        return None

    ffmpeg_bin = get_ffmpeg_binary()
    input_args: List[str] = []
    for p in normalized_clips:
        input_args.extend(["-i", str(p.resolve())])

    fc_parts: List[str] = []
    cum_dur = durations[0]
    prev_label = "0:v"
    for idx in range(1, len(normalized_clips)):
        offset = round(max(0.2, cum_dur - fade_d), 2)
        out_label = "vout" if idx == len(normalized_clips) - 1 else f"vx{idx}"
        suffix = ",fps=30,format=yuv420p" if idx == len(normalized_clips) - 1 else ""
        fc_parts.append(
            f"[{prev_label}][{idx}:v]xfade=transition=fade:duration={fade_d}:offset={offset}{suffix}[{out_label}]"
        )
        cum_dur = round(offset + durations[idx], 2)
        prev_label = out_label

    blended_path = job_temp_dir / "stitched_xfade_visuals.mp4"
    xfade_fc = ";".join(fc_parts)
    blend_rc, _ = await _run_ffmpeg_video_encode(
        lambda v_enc: [
            ffmpeg_bin,
            "-y",
            *input_args,
            "-an",
            "-filter_complex",
            xfade_fc,
            "-map",
            "[vout]",
            *v_enc,
            *BT709_COLOR_FLAGS,
            "-loglevel",
            "error",
            str(blended_path.resolve()),
        ],
        quality="intermediate",
    )
    if blend_rc == 0 and blended_path.exists():
        logger.info(
            "Blended %d visual clips with smooth %.2fs xfade transitions -> %.2fs",
            len(normalized_clips),
            fade_d,
            cum_dur,
        )
        return blended_path
    return None


def parse_kept_video_segments(
    edit_config: VideoEditConfig,
    source_duration: float,
) -> List[Tuple[float, float]]:
    """
    Parse kept video cut/trim segments from `edit_config.clip_segments_json`
    (or fallback to `clip_trim_start` / `clip_trim_end` when set).
    Returns sorted valid `(start, end)` pairs clamped to `[0, source_duration]`.
    """
    import json as _json

    parsed: List[Tuple[float, float]] = []
    if getattr(edit_config, "clip_segments_json", ""):
        try:
            raw_segs = _json.loads(edit_config.clip_segments_json)
            if isinstance(raw_segs, list):
                for item in raw_segs:
                    s_val = max(0.0, float(item.get("start", 0.0)))
                    e_val = min(source_duration, float(item.get("end", 0.0))) if source_duration > 0 else float(item.get("end", 0.0))
                    if e_val > s_val + 0.15:
                        parsed.append((round(s_val, 3), round(e_val, 3)))
        except Exception:
            parsed = []

    if not parsed and (edit_config.clip_trim_start > 0.01 or edit_config.clip_trim_end > 0.01):
        s_val = max(0.0, min(edit_config.clip_trim_start, max(0.0, source_duration - 0.25)))
        e_val = (
            min(source_duration, s_val + edit_config.clip_trim_end)
            if edit_config.clip_trim_end > 0.01
            else source_duration
        )
        if e_val > s_val + 0.15:
            parsed.append((round(s_val, 3), round(e_val, 3)))

    return parsed


async def slice_audio_by_segments(
    audio_path: Path,
    segments: List[Tuple[float, float]],
    output_path: Path,
    clip_speed: float = 1.0,
) -> Tuple[Path, float]:
    """
    Slice and concatenate an audio track to match the exact kept video cut segments
    so linked video+audio cuts stay 100% in sync (with no leftover full-song tail).
    """
    if not segments:
        dur = await get_media_duration(audio_path)
        return audio_path, dur

    speed = max(0.5, min(float(clip_speed or 1.0), 2.0))
    filter_parts: List[str] = []
    concat_inputs: List[str] = []

    for idx, (s_start, s_end) in enumerate(segments):
        label = f"a{idx}"
        chain = f"[0:a]atrim=start={s_start:.3f}:end={s_end:.3f},asetpts=PTS-STARTPTS"
        if abs(speed - 1.0) > 0.01:
            chain += f",atempo={speed:.4f}"
        chain += f"[{label}]"
        filter_parts.append(chain)
        concat_inputs.append(f"[{label}]")

    if len(segments) == 1:
        filter_complex = filter_parts[0]
        map_label = "[a0]"
    else:
        filter_parts.append(
            f"{''.join(concat_inputs)}concat=n={len(segments)}:v=0:a=1[aout]"
        )
        filter_complex = ";".join(filter_parts)
        map_label = "[aout]"

    cmd = [
        get_ffmpeg_binary(),
        "-y",
        "-i",
        str(audio_path.resolve()),
        "-filter_complex",
        filter_complex,
        "-map",
        map_label,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "44100",
        "-loglevel",
        "error",
        str(output_path.resolve()),
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(
            f"Failed to slice linked audio by video cuts: {stderr.decode('utf-8', errors='replace')}"
        )

    actual_dur = await get_media_duration(output_path)
    expected_dur = sum(max(0.0, (e - s) / speed) for s, e in segments)
    return output_path, round(actual_dur if actual_dur > 0.1 else expected_dur, 3)


def remap_lyrics_to_segments(
    lines: List[LyricLine],
    segments: List[Tuple[float, float]],
    clip_speed: float = 1.0,
    lyrics_offset_sec: float = 0.0,
) -> List[LyricLine]:
    """
    Non-destructively filter and remap source-timeline lyrics (and per-word karaoke timings)
    into the edited cut timeline defined by `segments`.
    """
    if not lines or not segments:
        return lines

    speed = max(0.5, min(float(clip_speed or 1.0), 2.0))
    remapped: List[LyricLine] = []

    out_offset = 0.0
    for seg_s, seg_e in segments:
        seg_out_dur = max(0.0, (seg_e - seg_s) / speed)
        for line in lines:
            disp_s = line.start + lyrics_offset_sec
            disp_e = line.end + lyrics_offset_sec
            ov_s = max(disp_s, seg_s)
            ov_e = min(disp_e, seg_e)
            if ov_e - ov_s < 0.15:
                continue

            new_s = round(max(0.0, out_offset + (ov_s - seg_s) / speed), 2)
            new_e = round(max(new_s + 0.15, out_offset + (ov_e - seg_s) / speed), 2)

            new_words: Optional[List[WordTiming]] = None
            if line.words:
                mapped_w: List[WordTiming] = []
                for w in line.words:
                    ws = disp_s + (w.start_ms / 1000.0)
                    we = disp_s + (w.end_ms / 1000.0)
                    w_ov_s = max(ws, ov_s)
                    w_ov_e = min(we, ov_e)
                    if w_ov_e <= w_ov_s + 0.01:
                        continue
                    rel_s_ms = max(0, int(round(((w_ov_s - ov_s) / speed) * 1000.0)))
                    rel_e_ms = max(rel_s_ms + 30, int(round(((w_ov_e - ov_s) / speed) * 1000.0)))
                    mapped_w.append(
                        WordTiming(word=w.word, start_ms=rel_s_ms, end_ms=rel_e_ms)
                    )
                if mapped_w:
                    new_words = mapped_w

            remapped.append(
                LyricLine(
                    start=new_s,
                    end=new_e,
                    text=line.text,
                    words=new_words,
                )
            )
        out_offset += seg_out_dur

    remapped.sort(key=lambda l: (l.start, l.end))
    return remapped


async def prepare_concatenated_visual_source(
    visual_clips: List[Path],
    job_temp_dir: Path,
    card_w: int,
    card_h: int,
    target_duration: float,
    edit_config: VideoEditConfig,
) -> Path:
    """
    Normalize one or multiple AI-generated animated video clips:
    - When multiple clips (2+) are provided, balances their per-clip duration so every clip
      appears on the song timeline, smoothly crossfade-blends (`xfade`) between each clip,
      and loops the blended mix to cover `target_duration`.
    - When a single clip (1) is provided, repeats/loops that single clip smoothly to match
      the song's `target_duration`.
    """
    normalized_clips: List[Path] = []
    pts_factor = round(1.0 / max(0.5, min(edit_config.clip_speed, 2.0)), 4)
    zoom = max(1.0, min(edit_config.video_zoom, 2.5))
    scaled_w = int(round(card_w * zoom))
    scaled_h = int(round(card_h * zoom))
    scaled_w += scaled_w % 2
    scaled_h += scaled_h % 2
    raw_px = getattr(edit_config, "video_pos_x_percent", 50.0)
    raw_py = getattr(edit_config, "video_pos_y_percent", 50.0)
    pos_x = max(0.0, min(100.0, 50.0 if raw_px is None else float(raw_px))) / 100.0
    pos_y = max(0.0, min(100.0, 50.0 if raw_py is None else float(raw_py))) / 100.0

    parsed_segments: List[Tuple[float, float]] = []
    if getattr(edit_config, "clip_segments_json", ""):
        import json as _json

        try:
            raw_segs = _json.loads(edit_config.clip_segments_json)
            if isinstance(raw_segs, list):
                for item in raw_segs:
                    s_val = float(item.get("start", 0.0))
                    e_val = float(item.get("end", 0.0))
                    if e_val > s_val + 0.15:
                        parsed_segments.append((max(0.0, s_val), e_val))
        except Exception:
            parsed_segments = []

    is_multi_clip = len(visual_clips) > 1
    auto_multi_clip_cap = (
        round(max(3.5, (target_duration / len(visual_clips)) + 0.65), 2)
        if is_multi_clip and edit_config.clip_trim_end <= 0
        else 0.0
    )

    for idx, clip_path in enumerate(visual_clips):
        clip_dur = await get_media_duration(clip_path)
        base_steps = [
            f"setpts={pts_factor}*PTS",
            (
                f"scale={scaled_w}:{scaled_h}:force_original_aspect_ratio=increase:"
                "flags=lanczos+accurate_rnd+full_chroma_int:"
                "in_color_matrix=auto:in_range=auto:out_color_matrix=bt709:out_range=tv"
            ),
            f"crop={card_w}:{card_h}:(iw-{card_w})*{pos_x:.4f}:(ih-{card_h})*{pos_y:.4f}",
        ]
        if edit_config.mirror_flip:
            base_steps.append("hflip")
        base_steps.extend(["fps=30", "format=yuv420p"])
        base_vf = ",".join(base_steps)

        if len(visual_clips) == 1 and idx == 0 and parsed_segments:
            slice_specs = []
            for seg_idx, (s_start, s_end) in enumerate(parsed_segments):
                safe_s = max(0.0, min(s_start, max(0.0, clip_dur - 0.25)))
                safe_e = min(clip_dur, s_end)
                if safe_e > safe_s + 0.15:
                    slice_specs.append((seg_idx, safe_s, round(safe_e - safe_s, 3)))
            if not slice_specs:
                slice_specs = [(0, 0.0, 0.0)]
        else:
            effective_trim_dur = (
                edit_config.clip_trim_end
                if edit_config.clip_trim_end > 0
                else auto_multi_clip_cap
            )
            safe_start = (
                max(0.0, min(edit_config.clip_trim_start, max(0.0, clip_dur - 1.2)))
                if clip_dur > 1.2
                else 0.0
            )
            slice_specs = [
                (0, safe_start, effective_trim_dur)
            ]

        for seg_idx, s_start, s_dur in slice_specs:
            norm_path = job_temp_dir / f"norm_clip_{idx:02d}_seg_{seg_idx:02d}.mp4"
            # Frame-accurate seek + exact source-time trim before speed scaling:
            # -ss before -i with re-encoding performs accurate seek in FFmpeg;
            # setpts=PTS-STARTPTS + trim=duration=... guarantees exact millisecond duration
            # regardless of container keyframe spacing or clip_speed != 1.0.
            input_seek_args: List[str] = []
            if s_start > 0.001:
                input_seek_args.extend(["-ss", f"{s_start:.3f}"])
            if s_dur > 0.0:
                # Read a tiny 0.5s buffer past s_dur so long source files don't demux to EOF,
                # while filter-level trim=duration=... enforces millisecond frame accuracy.
                input_seek_args.extend(["-t", f"{s_dur + 0.5:.3f}"])

            seg_vf_steps: List[str] = ["setpts=PTS-STARTPTS"]
            if s_dur > 0.0:
                seg_vf_steps.append(f"trim=duration={s_dur:.3f}")
                seg_vf_steps.append("setpts=PTS-STARTPTS")
            seg_vf_steps.append(base_vf)
            seg_vf = ",".join(seg_vf_steps)

            norm_rc, stderr = await _run_ffmpeg_video_encode(
                lambda v_enc: [
                    get_ffmpeg_binary(),
                    "-y",
                    *input_seek_args,
                    "-i",
                    str(clip_path.resolve()),
                    "-an",
                    "-vf",
                    seg_vf,
                    *v_enc,
                    *BT709_COLOR_FLAGS,
                    "-loglevel",
                    "error",
                    str(norm_path.resolve()),
                ],
                quality="intermediate",
            )
            if norm_rc != 0:
                raise RuntimeError(
                    f"Failed to normalize AI clip {clip_path.name}: {stderr.decode('utf-8', errors='replace')}"
                )
            normalized_clips.append(norm_path)

    if len(normalized_clips) == 1:
        base_visual = normalized_clips[0]
    else:
        # Only crossfade-blend when mixing multiple distinct uploaded clips.
        # When a single video is cut into multiple kept parts (deleted sections in between),
        # stitch with crisp frame-accurate hard cuts (concat) so no kept frames are eaten by xfade.
        xfade_blended = None
        if is_multi_clip:
            xfade_blended = await _blend_multiple_clips_with_xfade(
                normalized_clips=normalized_clips,
                job_temp_dir=job_temp_dir,
                loop_mode=edit_config.loop_mode,
            )
        if xfade_blended is not None:
            base_visual = xfade_blended
        else:
            concat_list_path = job_temp_dir / "concat_list.txt"
            concat_lines = [f"file '{p.name}'" for p in normalized_clips]
            concat_list_path.write_text("\n".join(concat_lines), encoding="utf-8")

            stitched_path = job_temp_dir / "stitched_visuals.mp4"
            concat_cmd = [
                get_ffmpeg_binary(),
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list_path.resolve()),
                "-c",
                "copy",
                "-loglevel",
                "error",
                str(stitched_path.resolve()),
            ]
            proc = await asyncio.create_subprocess_exec(
                *concat_cmd,
                cwd=str(job_temp_dir.resolve()),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0:
                raise RuntimeError(
                    f"Failed to stitch AI clips: {stderr.decode('utf-8', errors='replace')}"
                )
            base_visual = stitched_path

    # Check if the visual video is shorter than the song's target_duration
    visual_dur = await get_media_duration(base_visual)
    if visual_dur < target_duration - 0.15:
        logger.info(
            "Provided video duration (%.2fs) is shorter than song duration (%.2fs); "
            "smoothly replaying video to match song duration (mode=%s)...",
            visual_dur,
            target_duration,
            edit_config.loop_mode,
        )
        return await _build_smooth_looped_video_to_duration(
            base_visual=base_visual,
            visual_dur=visual_dur,
            target_duration=target_duration,
            job_temp_dir=job_temp_dir,
            loop_mode=edit_config.loop_mode,
        )

    return base_visual


async def render_aesthetic_lyrics_video(
    visual_clips: List[Path],
    song_audio_path: Path,
    ass_subtitle_path: Path,
    output_video_path: Path,
    job_temp_dir: Path,
    target_duration: float,
    edit_config: VideoEditConfig,
    dual_top_photo_path: Optional[Path] = None,
    dual_bottom_photo_path: Optional[Path] = None,
) -> Path:
    """
    Step D: Complete Aesthetic TikTok Video Editor & Renderer (with Smooth Video Replay to Song Duration).
    """
    mask_png_path = job_temp_dir / "rounded_mask.png"
    if edit_config.frame_layout == FrameLayout.DUAL_PHOTO_OVERLAY:
        _, card_w, card_h, pad_x, pad_y = await asyncio.to_thread(
            create_dual_photo_overlay_mask_png,
            output_png_path=mask_png_path,
            mask_id=edit_config.dual_overlay_mask_id,
            top_photo_path=dual_top_photo_path,
            bottom_photo_path=dual_bottom_photo_path,
            top_scale=edit_config.dual_top_scale,
            top_offset_x=edit_config.dual_top_offset_x,
            top_offset_y=edit_config.dual_top_offset_y,
            bottom_scale=edit_config.dual_bottom_scale,
            bottom_offset_x=edit_config.dual_bottom_offset_x,
            bottom_offset_y=edit_config.dual_bottom_offset_y,
            edge_shadow=edit_config.dual_edge_shadow,
            edge_border_px=edit_config.dual_edge_border_px,
            edge_border_color=edit_config.dual_edge_border_color,
            top_brightness=edit_config.dual_top_brightness,
            bottom_brightness=edit_config.dual_bottom_brightness,
            top_filter=edit_config.dual_top_filter,
            bottom_filter=edit_config.dual_bottom_filter,
        )
    else:
        _, card_w, card_h, pad_x, pad_y = await asyncio.to_thread(
            create_rounded_card_mask_png,
            output_png_path=mask_png_path,
            frame_layout=edit_config.frame_layout,
            corner_radius=edit_config.corner_radius,
        )

    wm_overlay_path = job_temp_dir / "watermark_overlay.png"
    wm_overlay_info = await asyncio.to_thread(
        create_watermark_overlay_png,
        output_png_path=wm_overlay_path,
        watermark_text=edit_config.watermark_text,
        frame_layout=edit_config.frame_layout,
        card_w=card_w,
        card_h=card_h,
        pad_x=pad_x,
        pad_y=pad_y,
        watermark_size=edit_config.watermark_size,
        watermark_pos_x_percent=edit_config.watermark_pos_x_percent,
        watermark_pos_y_percent=edit_config.watermark_pos_y_percent,
    )

    vignette_png_path: Optional[Path] = None
    if edit_config.vignette:
        vignette_png_path = job_temp_dir / "vignette_card.png"
        vignette_img = await asyncio.to_thread(_build_css_vignette_layer, card_w, card_h)
        await asyncio.to_thread(vignette_img.save, vignette_png_path, "PNG")

    stitched_visual = await prepare_concatenated_visual_source(
        visual_clips=visual_clips,
        job_temp_dir=job_temp_dir,
        card_w=card_w,
        card_h=card_h,
        target_duration=target_duration,
        edit_config=edit_config,
    )

    local_ass_name = "subtitles.ass"
    local_ass_path = job_temp_dir / local_ass_name
    if ass_subtitle_path.resolve() != local_ass_path.resolve():
        shutil.copyfile(ass_subtitle_path, local_ass_path)

    local_fonts_dir = job_temp_dir / "fonts"
    local_fonts_dir.mkdir(parents=True, exist_ok=True)
    if FONTS_DIR.exists():
        for fpath in FONTS_DIR.iterdir():
            if fpath.is_file() and fpath.suffix.lower() in (".ttf", ".otf"):
                shutil.copyfile(fpath, local_fonts_dir / fpath.name)

    # Guarantee continuous 30fps timestamps and convert cleanly into full-range sRGB (`rgb24`)
    # so all color grading, radial vignette, watermark & mask compositing match browser CSS 1:1.
    v_filters: List[str] = [
        "fps=30",
        "setpts=N/(30*TB)",
        (
            "scale=in_color_matrix=auto:in_range=auto:"
            "out_color_matrix=bt709:out_range=full:"
            "flags=accurate_rnd+full_chroma_int"
        ),
        "format=rgb24",
    ]

    # 1. CSS-Parity RGB Color Grade + Fine Adjustments (Brightness, Contrast, Saturation)
    color_filter = _get_color_grade_filter(edit_config)
    if color_filter != "null":
        v_filters.append(color_filter)

    # 2. Periodic Blur-Pulse Transition
    if edit_config.blur_transition_interval > 0:
        interval = round(edit_config.blur_transition_interval, 2)
        v_filters.append(
            f"boxblur=luma_radius=6:luma_power=1:enable='lt(mod(t,{interval}),0.42)*gt(t,1.0)'"
        )

    card_chain = ",".join(v_filters)

    # Video Fade-in from black at start and Fade-out to black at end (in RGB before BT.709 encode)
    fade_chain = "null"
    if edit_config.fade_in_out and target_duration > 2.5:
        fade_out_start = round(max(target_duration - 1.1, 1.0), 2)
        fade_chain = f"fade=t=in:st=0:d=0.6,fade=t=out:st={fade_out_start}:d=1.1"

    # Audio filter chain (optional smooth audio fade-in / fade-out)
    audio_filter_chain = "anull"
    if edit_config.audio_fade and target_duration > 2.5:
        afade_out_start = round(max(target_duration - 1.2, 1.0), 2)
        audio_filter_chain = f"afade=t=in:st=0:d=0.6,afade=t=out:st={afade_out_start}:d=1.2"

    extra_inputs: List[str] = []
    next_input_idx = 3
    vig_idx: Optional[int] = None
    wm_idx: Optional[int] = None

    if vignette_png_path is not None:
        extra_inputs.extend(["-i", str(vignette_png_path.resolve())])
        vig_idx = next_input_idx
        next_input_idx += 1

    if wm_overlay_info is not None:
        wm_png_resolved, wm_x, wm_y = wm_overlay_info
        extra_inputs.extend(["-i", str(wm_png_resolved.resolve())])
        wm_idx = next_input_idx
        next_input_idx += 1

    graph_parts: List[str] = [f"[0:v]{card_chain}[card_raw]"]
    current_card_label = "[card_raw]"

    if vig_idx is not None:
        graph_parts.append(f"{current_card_label}[{vig_idx}:v]overlay=0:0:format=rgb[card_vig]")
        current_card_label = "[card_vig]"

    graph_parts.append(
        f"{current_card_label}pad={CANVAS_W}:{CANVAS_H}:{pad_x}:{pad_y}:black[padded_raw]"
    )
    current_canvas_label = "[padded_raw]"

    fade_prefix = f"{fade_chain}," if fade_chain != "null" else ""
    if edit_config.frame_layout == FrameLayout.DUAL_PHOTO_OVERLAY:
        # Overlay torn-paper dual-photo frame BEFORE watermark so watermark & ASS stay visible on top
        graph_parts.append(
            f"{current_canvas_label}[1:v]overlay=0:0:format=rgb[canvas_masked]"
        )
        current_canvas_label = "[canvas_masked]"
        if wm_idx is not None and wm_overlay_info is not None:
            _, wm_x, wm_y = wm_overlay_info
            graph_parts.append(
                f"{current_canvas_label}[{wm_idx}:v]overlay={wm_x}:{wm_y}:format=rgb[canvas_wm]"
            )
            current_canvas_label = "[canvas_wm]"
        graph_parts.append(
            f"{current_canvas_label}{fade_prefix}"
            f"format=rgb24,ass={local_ass_name}:fontsdir=fonts,"
            "scale=in_color_matrix=bt709:in_range=full:out_color_matrix=bt709:out_range=tv:"
            "flags=accurate_rnd+full_chroma_int+lanczos,format=yuv420p[vout]"
        )
    else:
        if wm_idx is not None and wm_overlay_info is not None:
            _, wm_x, wm_y = wm_overlay_info
            graph_parts.append(
                f"{current_canvas_label}[{wm_idx}:v]overlay={wm_x}:{wm_y}:format=rgb[canvas_wm]"
            )
            current_canvas_label = "[canvas_wm]"

        graph_parts.append(
            f"{current_canvas_label}[1:v]overlay=0:0:format=rgb,{fade_prefix}"
            f"format=rgb24,ass={local_ass_name}:fontsdir=fonts,"
            "scale=in_color_matrix=bt709:in_range=full:out_color_matrix=bt709:out_range=tv:"
            "flags=accurate_rnd+full_chroma_int+lanczos,format=yuv420p[vout]"
        )
    graph_parts.append(f"[2:a]{audio_filter_chain}[aout]")
    filter_complex = ";".join(graph_parts)

    enc_info = get_video_encoder_info()
    logger.info(
        "Running FFmpeg aesthetic editor pipeline via %s (%s)...",
        enc_info["encoder"],
        enc_info["label"],
    )
    render_rc, stderr = await _run_ffmpeg_video_encode(
        lambda v_enc: [
            get_ffmpeg_binary(),
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(stitched_visual.resolve()),
            "-i",
            str(mask_png_path.resolve()),
            "-i",
            str(song_audio_path.resolve()),
            *extra_inputs,
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-t",
            f"{target_duration:.2f}",
            *v_enc,
            *BT709_COLOR_FLAGS,
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-shortest",
            "-loglevel",
            "error",
            str(output_video_path.resolve()),
        ],
        quality="final",
        cwd=job_temp_dir,
    )

    if render_rc != 0:
        err_msg = stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"FFmpeg video editor rendering failed: {err_msg}")

    logger.info("Successfully rendered aesthetic TikTok lyrics video to %s", output_video_path)
    return output_video_path


def cleanup_temp_directory(job_temp_dir: Path) -> None:
    """Safely remove all temporary files (.wav, raw video, .ass, .srt, masks) for a finished job."""
    try:
        if job_temp_dir.exists() and job_temp_dir.is_dir():
            shutil.rmtree(job_temp_dir, ignore_errors=True)
            logger.info("Cleaned up temporary job folder: %s", job_temp_dir)
    except Exception as exc:
        logger.warning("Failed to clean up temp folder %s: %s", job_temp_dir, exc)
