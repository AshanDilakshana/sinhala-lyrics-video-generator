"""
Built-in & Custom Template Collection Manager for the isolated Photo Editor.
Generates crisp 1080x1920 RGBA transparent-center overlay templates (Top Photo 1 +
Empty Transparent Video Cutout + Bottom Photo 2) and manages user-uploaded custom templates.
"""

from __future__ import annotations

import io
import json
import math
import re
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

PHOTO_EDITOR_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PHOTO_EDITOR_DIR / "templates"
BUILTIN_DIR = TEMPLATES_DIR / "builtin"
CUSTOM_DIR = TEMPLATES_DIR / "custom"
CUSTOM_META_FILE = CUSTOM_DIR / "manifest.json"
DEFAULT_TEMPLATE_PATH = TEMPLATES_DIR / "torn_paper_template.png"

TPL_W = 1080
TPL_H = 1920


def _make_torn_curve(
    w: int,
    base_y_left: float,
    base_y_right: float,
    amp: float,
    seed: int,
    jaggedness: float = 1.0,
) -> np.ndarray:
    """Generate a natural organic torn-paper horizontal edge curve across `w` pixels."""
    rng = np.random.default_rng(seed)
    xs = np.linspace(0.0, 1.0, w)
    line = base_y_left + (base_y_right - base_y_left) * xs

    # Multi-octave smooth organic paper waves + crisp fibrous tear ridges
    curve = line.copy()
    for freq, weight in [(1.5, 0.55), (3.2, 0.30), (7.5, 0.16), (16.0, 0.08), (34.0, 0.04 * jaggedness)]:
        phase = float(rng.uniform(0, 2 * math.pi))
        curve += np.sin(xs * freq * 2 * math.pi + phase) * (amp * weight)

    # Fine paper fiber roughness smoothed slightly so it's organic, not noisy
    noise = rng.normal(0.0, amp * 0.09 * jaggedness, size=w)
    kernel = np.array([0.1, 0.2, 0.4, 0.2, 0.1])
    for _ in range(2):
        noise = np.convolve(noise, kernel, mode="same")
    return curve + noise


def _build_two_curve_mask(top_y: np.ndarray, bot_y: np.ndarray, feather: float = 0.8) -> Image.Image:
    """Create a 1080x1920 RGBA mask: white opaque above `top_y` & below `bot_y`, transparent between."""
    y_grid = np.arange(TPL_H, dtype=np.float32)[:, None]
    alpha = np.where((y_grid <= top_y[None, :]) | (y_grid >= bot_y[None, :]), 255, 0).astype(np.uint8)
    mask_l = Image.fromarray(alpha, mode="L")
    if feather > 0.1:
        mask_l = mask_l.filter(ImageFilter.GaussianBlur(radius=feather))
    out = Image.new("RGBA", (TPL_W, TPL_H), (255, 255, 255, 255))
    out.putalpha(mask_l)
    return out


def _generate_builtin_templates() -> None:
    """Generate high-res built-in transparent overlay templates once into `templates/builtin/`."""
    BUILTIN_DIR.mkdir(parents=True, exist_ok=True)
    CUSTOM_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Dramatic Diagonal Torn Wave
    p = BUILTIN_DIR / "dramatic_torn_wave.png"
    if not p.exists():
        top_c = _make_torn_curve(TPL_W, 520, 310, amp=68, seed=101, jaggedness=1.35)
        bot_c = _make_torn_curve(TPL_W, 1590, 1370, amp=68, seed=202, jaggedness=1.35)
        _build_two_curve_mask(top_c, bot_c, feather=0.9).save(p, format="PNG")

    # 2. Wide Center Torn Rip (More space for main video)
    p = BUILTIN_DIR / "wide_video_rip.png"
    if not p.exists():
        top_c = _make_torn_curve(TPL_W, 330, 360, amp=42, seed=303, jaggedness=1.2)
        bot_c = _make_torn_curve(TPL_W, 1590, 1550, amp=42, seed=404, jaggedness=1.2)
        _build_two_curve_mask(top_c, bot_c, feather=0.8).save(p, format="PNG")

    # 3. Soft Painterly Brush Torn
    p = BUILTIN_DIR / "brush_fade_torn.png"
    if not p.exists():
        top_c = _make_torn_curve(TPL_W, 430, 470, amp=55, seed=505, jaggedness=0.65)
        bot_c = _make_torn_curve(TPL_W, 1490, 1450, amp=55, seed=606, jaggedness=0.65)
        _build_two_curve_mask(top_c, bot_c, feather=6.0).save(p, format="PNG")

    # 4. Cinematic Straight Split (Clean Horizontal Bars)
    p = BUILTIN_DIR / "cinematic_straight.png"
    if not p.exists():
        top_c = np.full(TPL_W, 440.0, dtype=np.float32)
        bot_c = np.full(TPL_W, 1480.0, dtype=np.float32)
        _build_two_curve_mask(top_c, bot_c, feather=0.0).save(p, format="PNG")

    # 5. Diagonal Slash Split (Modern Dynamic Angle)
    p = BUILTIN_DIR / "diagonal_slash.png"
    if not p.exists():
        xs = np.linspace(0.0, 1.0, TPL_W, dtype=np.float32)
        top_c = 540.0 - 210.0 * xs
        bot_c = 1590.0 - 210.0 * xs
        _build_two_curve_mask(top_c, bot_c, feather=0.6).save(p, format="PNG")

    # 6. Rounded Aesthetic Video Window (Framed Card Cutout)
    p = BUILTIN_DIR / "rounded_video_card.png"
    if not p.exists():
        mask_l = Image.new("L", (TPL_W, TPL_H), 255)
        draw = ImageDraw.Draw(mask_l)
        draw.rounded_rectangle([68, 410, TPL_W - 68, 1510], radius=64, fill=0)
        out = Image.new("RGBA", (TPL_W, TPL_H), (255, 255, 255, 255))
        out.putalpha(mask_l)
        out.save(p, format="PNG")

    # 7. Aesthetic Arch Cutout Window
    p = BUILTIN_DIR / "arch_video_window.png"
    if not p.exists():
        mask_l = Image.new("L", (TPL_W, TPL_H), 255)
        draw = ImageDraw.Draw(mask_l)
        left, right = 88, TPL_W - 88
        arch_top, arch_bot = 380, 1530
        arch_diam = right - left
        # Upper arch semicircle + lower rounded body
        draw.ellipse([left, arch_top, right, arch_top + arch_diam], fill=0)
        draw.rounded_rectangle([left, arch_top + arch_diam // 2, right, arch_bot], radius=48, fill=0)
        out = Image.new("RGBA", (TPL_W, TPL_H), (255, 255, 255, 255))
        out.putalpha(mask_l)
        out.save(p, format="PNG")

    # 8. Retro 35mm Filmstrip Frame
    p = BUILTIN_DIR / "cinema_filmstrip.png"
    if not p.exists():
        mask_l = Image.new("L", (TPL_W, TPL_H), 255)
        draw = ImageDraw.Draw(mask_l)
        # Main transparent center video frame
        draw.rounded_rectangle([54, 435, TPL_W - 54, 1485], radius=24, fill=0)
        # Film sprocket cutout accents along top & bottom edges of the video frame
        for sx in range(84, TPL_W - 100, 112):
            draw.rounded_rectangle([sx, 386, sx + 56, 416], radius=8, fill=0)
            draw.rounded_rectangle([sx, 1504, sx + 56, 1534], radius=8, fill=0)
        out = Image.new("RGBA", (TPL_W, TPL_H), (255, 255, 255, 255))
        out.putalpha(mask_l)
        out.save(p, format="PNG")


BUILTIN_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "classic_torn_paper",
        "name": "Classic Torn Paper",
        "category": "Torn Paper",
        "description": "Original organic torn-paper top & bottom overlay",
        "path": DEFAULT_TEMPLATE_PATH,
    },
    {
        "id": "dramatic_torn_wave",
        "name": "Dramatic Diagonal Rip",
        "category": "Torn Paper",
        "description": "Deep angled jagged paper tear across both edges",
        "path": BUILTIN_DIR / "dramatic_torn_wave.png",
    },
    {
        "id": "wide_video_rip",
        "name": "Wide Video Window Rip",
        "category": "Torn Paper",
        "description": "Extra-tall center video opening with slim torn borders",
        "path": BUILTIN_DIR / "wide_video_rip.png",
    },
    {
        "id": "brush_fade_torn",
        "name": "Soft Brush Fade",
        "category": "Torn Paper",
        "description": "Smooth feathered painterly transition into video",
        "path": BUILTIN_DIR / "brush_fade_torn.png",
    },
    {
        "id": "cinematic_straight",
        "name": "Cinematic Split",
        "category": "Geometric",
        "description": "Clean straight horizontal top & bottom photo panels",
        "path": BUILTIN_DIR / "cinematic_straight.png",
    },
    {
        "id": "diagonal_slash",
        "name": "Diagonal Slash",
        "category": "Geometric",
        "description": "Dynamic angled diagonal top & bottom cut",
        "path": BUILTIN_DIR / "diagonal_slash.png",
    },
    {
        "id": "rounded_video_card",
        "name": "Rounded Card Window",
        "category": "Frames",
        "description": "Modern rounded-corner transparent center video card",
        "path": BUILTIN_DIR / "rounded_video_card.png",
    },
    {
        "id": "arch_video_window",
        "name": "Aesthetic Arch Frame",
        "category": "Frames",
        "description": "Curved arch transparent cutout for aesthetic edits",
        "path": BUILTIN_DIR / "arch_video_window.png",
    },
    {
        "id": "cinema_filmstrip",
        "name": "35mm Filmstrip Frame",
        "category": "Frames",
        "description": "Retro cinema sprocket frame with transparent video window",
        "path": BUILTIN_DIR / "cinema_filmstrip.png",
    },
]


def _load_custom_manifest() -> List[Dict[str, Any]]:
    if not CUSTOM_META_FILE.exists():
        return []
    try:
        data = json.loads(CUSTOM_META_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if (CUSTOM_DIR / item.get("filename", "")).exists()]
    except Exception:
        pass
    return []


def _save_custom_manifest(items: List[Dict[str, Any]]) -> None:
    CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
    CUSTOM_META_FILE.write_text(json.dumps(items, indent=2), encoding="utf-8")


def list_all_templates() -> List[Dict[str, Any]]:
    """Return all built-in + user-saved custom templates with preview URLs."""
    _generate_builtin_templates()
    result: List[Dict[str, Any]] = []

    for item in BUILTIN_CATALOG:
        if item["path"].exists():
            result.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "category": item["category"],
                    "description": item["description"],
                    "is_custom": False,
                    "preview_url": f"/api/photo-editor/templates/{item['id']}",
                }
            )

    for c_item in _load_custom_manifest():
        result.append(
            {
                "id": c_item["id"],
                "name": c_item["name"],
                "category": "My Custom",
                "description": c_item.get("description", "Custom uploaded overlay template"),
                "is_custom": True,
                "preview_url": f"/api/photo-editor/templates/{c_item['id']}",
            }
        )

    return result


def resolve_template_path(template_id: str) -> Optional[Path]:
    """Resolve a template ID (built-in or custom) to its PNG file path on disk."""
    _generate_builtin_templates()
    clean_id = (template_id or "").strip()
    if not clean_id:
        return DEFAULT_TEMPLATE_PATH if DEFAULT_TEMPLATE_PATH.exists() else None

    for item in BUILTIN_CATALOG:
        if item["id"] == clean_id and item["path"].exists():
            return item["path"]

    for c_item in _load_custom_manifest():
        if c_item["id"] == clean_id:
            p = CUSTOM_DIR / c_item["filename"]
            if p.exists():
                return p
    return None


def save_custom_template(image_bytes: bytes, name: str) -> Dict[str, Any]:
    """Validate and save a user-uploaded custom template PNG permanently into the collection."""
    CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert("RGBA")

    tid = f"custom_{uuid.uuid4().hex[:8]}"
    safe_name = re.sub(r"\s+", " ", (name or "").strip())[:42] or f"Custom Template {int(time.time()) % 1000}"
    filename = f"{tid}.png"
    dest = CUSTOM_DIR / filename
    img.save(dest, format="PNG", optimize=True)

    manifest = _load_custom_manifest()
    entry = {
        "id": tid,
        "name": safe_name,
        "filename": filename,
        "description": f"Custom overlay ({img.size[0]}×{img.size[1]})",
        "created_at": int(time.time()),
    }
    manifest.insert(0, entry)
    _save_custom_manifest(manifest)

    return {
        "id": tid,
        "name": safe_name,
        "category": "My Custom",
        "description": entry["description"],
        "is_custom": True,
        "preview_url": f"/api/photo-editor/templates/{tid}",
    }


def delete_custom_template(template_id: str) -> bool:
    """Delete a user-uploaded custom template from the collection (built-ins cannot be deleted)."""
    manifest = _load_custom_manifest()
    kept = []
    removed_file: Optional[Path] = None
    for item in manifest:
        if item["id"] == template_id:
            removed_file = CUSTOM_DIR / item["filename"]
        else:
            kept.append(item)

    if removed_file is None:
        return False
    removed_file.unlink(missing_ok=True)
    _save_custom_manifest(kept)
    return True
