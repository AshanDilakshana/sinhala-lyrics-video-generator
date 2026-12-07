import logging
import re
from pathlib import Path
from typing import Callable, List, Optional

from backend.models import FrameLayout, LyricLine, LyricTransition, StylePreset, VideoEditConfig
from backend.services.font_service import (
    get_ass_font_size_multiplier,
    get_font_conversion_context,
    resolve_ass_font_spec,
    unicode_to_wijesekara_fm,
)

logger = logging.getLogger(__name__)


def _format_ass_timestamp(seconds: float) -> str:
    """
    Format float seconds into Advanced SubStation Alpha (ASS) timestamp `H:MM:SS.cc`
    (where `cc` is centiseconds, 00-99).
    """
    seconds = max(0.0, seconds)
    total_cs = int(round(seconds * 100))
    hours = total_cs // 360000
    rem = total_cs % 360000
    minutes = rem // 6000
    rem = rem % 6000
    secs = rem // 100
    cs = rem % 100
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    """Escape characters that have special meaning in ASS dialogue lines."""
    # Note: In libass, literal backslash is preserved except before \n, \N, \h;
    # doubling `\\` renders two visible glyphs (e.g. double ඳු in FM fonts).
    escaped = text.replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")
    return escaped


def _apply_font_brightness_hex(hex_str: str, font_brightness: float = 1.0) -> str:
    """Scale or brighten an `#RRGGBB` color string according to `font_brightness`."""
    cleaned = (hex_str or "#FFFFFF").strip().lstrip("#")
    if len(cleaned) != 6:
        cleaned = "FFFFFF"
    try:
        r = int(cleaned[0:2], 16)
        g = int(cleaned[2:4], 16)
        b = int(cleaned[4:6], 16)
    except ValueError:
        r, g, b = 255, 255, 255

    fb = max(0.4, min(2.0, float(font_brightness or 1.0)))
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


def _hex_to_ass_color(hex_str: str, alpha_hex: str = "00") -> str:
    """Convert standard HTML `#RRGGBB` hex string into ASS `&HAABBGGRR` format."""
    cleaned = hex_str.strip().lstrip("#")
    if len(cleaned) != 6:
        return f"&H{alpha_hex}FFFFFF"
    rr = cleaned[0:2].upper()
    gg = cleaned[2:4].upper()
    bb = cleaned[4:6].upper()
    return f"&H{alpha_hex}{bb}{gg}{rr}"


def watermark_uses_bitmap_overlay(text: str) -> bool:
    """Return True when watermark text contains emoji glyphs libass cannot shape cleanly."""
    return any(ord(ch) >= 0x2600 for ch in (text or ""))


def _build_progressive_word_fade_line(
    line: LyricLine,
    pos_tag: str = "",
    text_transform: Optional[Callable[[str], str]] = None,
    target_alpha_hex: str = "00",
    speed: float = 1.0,
) -> str:
    """
    Replicates the The_Black Hart word-by-word progressive opacity reveal:
    Uses per-word acoustic syllable onset timings (`line.words`) when available,
    so each Sinhala word fades in at the exact millisecond the singer articulates it!
    """
    spd = max(0.4, min(float(speed), 2.5))
    duration_ms = max(int(round((line.end - line.start) * 1000)), 400)
    fade_out_ms = max(40, min(int(round(240 / spd)), duration_ms // 4))
    transform = text_transform or (lambda s: s)
    alpha_tag = f"&H{target_alpha_hex}&"

    # Use acoustic word-level onset timings if computed by the vocal aligner
    if line.words and len(line.words) > 1:
        parts: List[str] = []
        max_reveal_end = max(140, duration_ms - fade_out_ms)
        for idx, wt in enumerate(line.words):
            safe_word = _escape_ass_text(transform(wt.word))
            raw_word_dur = max(wt.end_ms - wt.start_ms, 100)
            scaled_word_dur = max(45, int(round(raw_word_dur / spd)))
            t_start = max(0, min(wt.start_ms, max(0, max_reveal_end - 80)))
            t_end = max(t_start + 45, min(t_start + scaled_word_dur, max_reveal_end))
            if idx == 0:
                parts.append(
                    rf"{{{pos_tag}\fad(0,{fade_out_ms})\alpha&HFF&\t({t_start},{t_end},\alpha{alpha_tag})}}{safe_word}"
                )
            else:
                parts.append(
                    rf"{{\alpha&HFF&\t({t_start},{t_end},\alpha{alpha_tag})}}{safe_word}"
                )
        return " ".join(parts)

    words = [w for w in line.text.strip().split(" ") if w]
    if len(words) <= 1:
        safe = _escape_ass_text(transform(line.text.strip()))
        single_fade_in = max(40, int(round(180 / spd)))
        return rf"{{{pos_tag}\fad({single_fade_in},{fade_out_ms})}}{safe}"

    reveal_span_ms = min(
        max(300, duration_ms - fade_out_ms),
        max(int((duration_ms * 0.68) / spd), len(words) * max(70, int(round(150 / spd)))),
    )
    step_ms = max(40, reveal_span_ms // len(words))
    word_fade_dur = max(50, min(int(round(220 / spd)), step_ms + int(round(110 / spd))))

    parts = []
    for idx, word in enumerate(words):
        safe_word = _escape_ass_text(transform(word))
        t_start = idx * step_ms
        t_end = min(t_start + word_fade_dur, duration_ms - fade_out_ms)
        if idx == 0:
            parts.append(
                rf"{{{pos_tag}\fad(0,{fade_out_ms})\alpha&HFF&\t(0,{t_end},\alpha{alpha_tag})}}{safe_word}"
            )
        else:
            parts.append(
                rf"{{\alpha&HFF&\t({t_start},{t_end},\alpha{alpha_tag})}}{safe_word}"
            )

    return " ".join(parts)


def _build_karaoke_highlight_line(
    line: LyricLine,
    pos_tag: str = "",
    text_transform: Optional[Callable[[str], str]] = None,
    target_alpha_hex: str = "00",
    dim_alpha_hex: str = "96",
    speed: float = 1.0,
) -> str:
    """
    Karaoke highlight display: the full line stays softly visible while each word
    illuminates to full brightness at the exact moment it is sung.
    """
    spd = max(0.4, min(float(speed), 2.5))
    duration_ms = max(int(round((line.end - line.start) * 1000)), 400)
    fade_in_ms = max(40, min(int(round(160 / spd)), duration_ms // 5))
    fade_out_ms = max(40, min(int(round(220 / spd)), duration_ms // 4))
    transform = text_transform or (lambda s: s)
    alpha_tag = f"&H{target_alpha_hex}&"
    dim_tag = f"&H{dim_alpha_hex}&"

    if line.words and len(line.words) > 1:
        parts: List[str] = []
        max_reveal_end = max(140, duration_ms - fade_out_ms)
        for idx, wt in enumerate(line.words):
            safe_word = _escape_ass_text(transform(wt.word))
            raw_word_dur = max(wt.end_ms - wt.start_ms, 90)
            scaled_word_dur = max(40, int(round(raw_word_dur / spd)))
            t_start = max(0, min(wt.start_ms, max(0, max_reveal_end - 80)))
            t_end = max(t_start + 40, min(t_start + scaled_word_dur, max_reveal_end))
            if idx == 0:
                parts.append(
                    rf"{{{pos_tag}\fad({fade_in_ms},{fade_out_ms})\alpha{dim_tag}\t({t_start},{t_end},\alpha{alpha_tag})}}{safe_word}"
                )
            else:
                parts.append(
                    rf"{{\alpha{dim_tag}\t({t_start},{t_end},\alpha{alpha_tag})}}{safe_word}"
                )
        return " ".join(parts)

    words = [w for w in line.text.strip().split(" ") if w]
    if len(words) <= 1:
        safe = _escape_ass_text(transform(line.text.strip()))
        return rf"{{{pos_tag}\fad({fade_in_ms},{fade_out_ms})}}{safe}"

    reveal_span_ms = min(
        max(300, duration_ms - fade_out_ms),
        max(int((duration_ms * 0.72) / spd), len(words) * max(70, int(round(145 / spd)))),
    )
    step_ms = max(40, reveal_span_ms // len(words))
    word_dur = max(45, min(int(round(190 / spd)), step_ms + int(round(90 / spd))))

    parts = []
    for idx, word in enumerate(words):
        safe_word = _escape_ass_text(transform(word))
        t_start = idx * step_ms
        t_end = min(t_start + word_dur, duration_ms - fade_out_ms)
        if idx == 0:
            parts.append(
                rf"{{{pos_tag}\fad({fade_in_ms},{fade_out_ms})\alpha{dim_tag}\t({t_start},{t_end},\alpha{alpha_tag})}}{safe_word}"
            )
        else:
            parts.append(
                rf"{{\alpha{dim_tag}\t({t_start},{t_end},\alpha{alpha_tag})}}{safe_word}"
            )
    return " ".join(parts)


def _compute_single_word_pop_slices(
    line: LyricLine,
    shifted_start: float,
    shifted_end: float,
) -> List[tuple]:
    """
    Split a LyricLine into sequential `(word_text, start_sec, end_sec)` slices so
    each sung word pops individually in sync with the vocals.
    """
    total_dur = max(0.3, shifted_end - shifted_start)
    if line.words and len(line.words) > 1:
        slices: List[tuple] = []
        n = len(line.words)
        for idx, wt in enumerate(line.words):
            w_start = shifted_start + max(0.0, wt.start_ms / 1000.0)
            if idx < n - 1:
                next_start = shifted_start + max(0.0, line.words[idx + 1].start_ms / 1000.0)
                w_end = max(w_start + 0.08, min(next_start, shifted_end))
            else:
                w_end = max(w_start + 0.12, shifted_end)
            if w_start < shifted_end:
                slices.append((wt.word, min(w_start, shifted_end - 0.06), min(w_end, shifted_end)))
        if slices:
            return slices

    words = [w for w in line.text.strip().split(" ") if w]
    if not words:
        return [(line.text.strip(), shifted_start, shifted_end)]
    step = total_dur / len(words)
    return [
        (word, shifted_start + idx * step, shifted_start + (idx + 1) * step)
        for idx, word in enumerate(words)
    ]


def generate_ass_subtitles(
    lines: List[LyricLine],
    output_ass_path: Path,
    preset: StylePreset = StylePreset.RW_AESTHETIC_SINHALA,
    frame_layout: FrameLayout = FrameLayout.ROUNDED_SQUARE_CARD,
    watermark_text: str = "The_Black Hart 🖤",
    total_duration: float = 30.0,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    edit_config: Optional[VideoEditConfig] = None,
) -> Path:
    """
    Step C: Convert time-synced LyricLine data into a styled .ass subtitle file.
    Respects custom Sinhala font family, font size, hex color, shadow/outline,
    vertical Y position, and global `lyrics_offset_sec` from `edit_config`.
    """
    cfg = edit_config or VideoEditConfig(
        style_preset=preset,
        frame_layout=frame_layout,
        watermark_text=watermark_text,
    )

    raw_font_name = (cfg.font_family or "Sinhala Sangam MN").strip()
    font_name, effective_bold = resolve_ass_font_spec(raw_font_name, cfg.bold_text)
    font_size = max(12, int(round(cfg.font_size * get_ass_font_size_multiplier(raw_font_name))))
    font_encoding, font_cps = get_font_conversion_context(raw_font_name)

    def _transform_lyric_text(raw: str) -> str:
        if font_encoding == "wijesekara_fm":
            converted = unicode_to_wijesekara_fm(raw, font_cps)
            # Prevent `\n`, `\N`, `\h` ASS escape collisions when ඳු (`\`) precedes බ/භ/ය
            return re.sub(r"\\(?=[nNh])", "|q", converted)
        return raw
    font_brightness = round(max(0.4, min(2.0, float(getattr(cfg, "font_brightness", 1.0) or 1.0))), 2)
    base_hex = cfg.primary_color_hex
    if preset == StylePreset.TIKTOK_YELLOW and cfg.primary_color_hex.upper() == "#FFFFFF":
        base_hex = "#FFFF00"
    elif preset == StylePreset.NEON_CYAN and cfg.primary_color_hex.upper() == "#FFFFFF":
        base_hex = "#00FFFF"

    bright_primary_hex = _apply_font_brightness_hex(base_hex, font_brightness)
    bright_secondary_hex = _apply_font_brightness_hex("#FFFFFF", font_brightness)
    primary_color = _hex_to_ass_color(bright_primary_hex, "00")
    secondary_color = _hex_to_ass_color(bright_secondary_hex, "00")

    is_soft_aesthetic = preset in (StylePreset.RW_AESTHETIC_SINHALA, StylePreset.SOFT_LINE_FADE)
    extra_thick = round(max(0.0, min(4.0, float(getattr(cfg, "font_thickness", 0.0) or 0.0))), 2)
    outline_color = "&H66000000" if is_soft_aesthetic else "&H00000000"
    back_color = "&HA8000000" if is_soft_aesthetic else "&H80000000"
    bold_flag = -1 if effective_bold else 0
    italic_flag = -1 if cfg.italic_text else 0
    if is_soft_aesthetic:
        outline_width = round(max(0.0, (cfg.outline_width - 2.2) * 0.8), 2)
        if extra_thick > 0:
            outline_color = primary_color
            outline_width = extra_thick
    else:
        outline_width = round(cfg.outline_width, 2)
    shadow_depth = round(cfg.shadow_depth, 2)
    offset_sec = cfg.lyrics_offset_sec

    if frame_layout == FrameLayout.ROUNDED_SQUARE_CARD:
        card_w, card_h = 920, 920
    elif frame_layout == FrameLayout.ROUNDED_PORTRAIT_CARD:
        card_w, card_h = 920, 1150
    else:
        card_w, card_h = play_res_x, play_res_y

    card_left = (play_res_x - card_w) // 2
    card_top = (play_res_y - card_h) // 2

    if frame_layout == FrameLayout.FULLSCREEN_VERTICAL:
        lyric_area_top, lyric_area_h = 160, 1600
    else:
        lyric_area_top, lyric_area_h = card_top, card_h

    wm_size = max(8, min(48, int(cfg.watermark_size)))
    wm_x = int(card_left + (cfg.watermark_pos_x_percent / 100.0) * card_w)
    wm_y = int(card_top + (cfg.watermark_pos_y_percent / 100.0) * card_h)

    pos_x = play_res_x // 2
    pos_y = int(lyric_area_top + (cfg.text_pos_y_percent / 100.0) * lyric_area_h)
    pos_tag = rf"\pos({pos_x},{pos_y})"

    use_soft_shadow_layer = is_soft_aesthetic and shadow_depth > 0.1
    soft_shadow_blur = 0.0
    soft_shadow_alpha_hex = "78"
    soft_shadow_offset_y = 0
    soft_shadow_style_line = ""
    if use_soft_shadow_layer:
        soft_shadow_blur = round(min(7.5, max(3.5, 2.5 + shadow_depth * 1.4)), 1)
        soft_shadow_offset_y = max(1, min(4, int(round(shadow_depth * 0.9))))
        soft_shadow_outline_w = round(extra_thick + min(2.4, 0.8 + shadow_depth * 0.45), 2)
        soft_shadow_alpha_int = int(round(max(88, min(148, 140 - shadow_depth * 14))))
        soft_shadow_alpha_hex = f"{soft_shadow_alpha_int:02X}"
        soft_shadow_col = f"&H{soft_shadow_alpha_hex}000000"
        soft_shadow_style_line = (
            f"Style: TikTokShadow,{font_name},{font_size},{soft_shadow_col},{soft_shadow_col},{soft_shadow_col},&HFF000000,{bold_flag},{italic_flag},0,0,100,100,0,0,1,{soft_shadow_outline_w},0.0,5,110,110,0,1\n"
        )

    use_pop_thicken_layer = (not is_soft_aesthetic) and extra_thick > 0
    if use_pop_thicken_layer:
        center_outline_col = primary_color
        alt_outline_col = secondary_color
        center_outline_w = extra_thick
        center_shadow = 0.0
        pop_back_styles = (
            f"Style: TikTokCenterBack,{font_name},{font_size},{primary_color},{secondary_color},&H00000000,{back_color},{bold_flag},{italic_flag},0,0,100,100,0,0,1,{round(outline_width + extra_thick, 2)},{shadow_depth},5,110,110,0,1\n"
            f"Style: TikTokAltBack,{font_name},{font_size},{secondary_color},{primary_color},&H00000000,{back_color},{bold_flag},{italic_flag},0,0,100,100,0,0,1,{round(outline_width + extra_thick, 2)},{shadow_depth},5,110,110,0,1\n"
        )
    else:
        center_outline_col = outline_color
        alt_outline_col = outline_color
        center_outline_w = outline_width
        center_shadow = 0.0 if use_soft_shadow_layer else shadow_depth
        pop_back_styles = ""

    use_glow_layer = font_brightness > 1.02
    glow_blur = 0.0
    glow_alpha_hex = "C8"
    if use_glow_layer:
        boost = min(1.0, font_brightness - 1.0)
        glow_outline_w = round(0.7 + boost * 1.4 + extra_thick * 0.45, 2)
        glow_blur = round(3.8 + boost * 4.5, 1)
        glow_alpha_int = int(round(max(162, 226 - boost * 62)))
        glow_alpha_hex = f"{glow_alpha_int:02X}"
        glow_color = _hex_to_ass_color(bright_primary_hex, glow_alpha_hex)
        glow_style_line = (
            f"Style: TikTokGlow,{font_name},{font_size},{glow_color},{glow_color},{glow_color},&HFF000000,{bold_flag},{italic_flag},0,0,100,100,0,0,1,{glow_outline_w},0.0,5,110,110,0,1\n"
        )
    else:
        glow_style_line = ""

    ass_header = f"""[Script Info]
; Generated by TikTok Aesthetic Lyrics Video Editor
Title: Aesthetic TikTok Synced Lyrics
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: {play_res_x}
PlayResY: {play_res_y}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{soft_shadow_style_line}{glow_style_line}{pop_back_styles}Style: TikTokCenter,{font_name},{font_size},{primary_color},{secondary_color},{center_outline_col},{back_color},{bold_flag},{italic_flag},0,0,100,100,0,0,1,{center_outline_w},{center_shadow},5,110,110,0,1
Style: TikTokAlt,{font_name},{font_size},{secondary_color},{primary_color},{alt_outline_col},{back_color},{bold_flag},{italic_flag},0,0,100,100,0,0,1,{center_outline_w},{center_shadow},5,110,110,0,1
Style: Watermark,Georgia,{wm_size},&H45FFFFFF,&H45FFFFFF,&H90000000,&H90000000,0,-1,0,0,100,100,0.8,0,1,1.0,1.2,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    dialogue_events: List[str] = []

    effective_wm = (cfg.watermark_text if edit_config is not None else watermark_text).strip()
    if effective_wm and not watermark_uses_bitmap_overlay(effective_wm):
        safe_wm = _escape_ass_text(effective_wm)
        end_wm = _format_ass_timestamp(max(total_duration, 5.0))
        dialogue_events.append(
            f"Dialogue: 0,0:00:00.00,{end_wm},Watermark,,0,0,0,,{{\\an5\\pos({wm_x},{wm_y})\\fad(400,600)}}{safe_wm}"
        )

    anim_speed = max(0.4, min(float(getattr(cfg, "lyric_animation_speed", 1.0)), 2.5))
    req_transition = getattr(cfg, "lyric_transition", LyricTransition.AUTO)
    if req_transition == LyricTransition.AUTO:
        if preset == StylePreset.RW_AESTHETIC_SINHALA:
            effective_transition = LyricTransition.WORD_FADE
        elif preset == StylePreset.SOFT_LINE_FADE:
            effective_transition = LyricTransition.SOFT_FADE
        else:
            effective_transition = LyricTransition.POP_SCALE
    else:
        effective_transition = req_transition

    pop_fade_ms = max(35, int(round(90 / anim_speed)))
    pop_t1 = max(40, int(round(110 / anim_speed)))
    pop_t2 = max(pop_t1 + 40, int(round(220 / anim_speed)))
    soft_fade_in_ms = max(45, int(round(220 / anim_speed)))
    soft_fade_out_ms = max(45, int(round(240 / anim_speed)))
    slide_ms = max(60, int(round(260 / anim_speed)))
    slide_fade_in_ms = max(45, int(round(190 / anim_speed)))
    slide_fade_out_ms = max(45, int(round(210 / anim_speed)))
    move_tag = rf"\move({pos_x},{pos_y + 28},{pos_x},{pos_y},0,{slide_ms})"
    shadow_pos_tag = rf"\pos({pos_x},{pos_y + soft_shadow_offset_y})"
    shadow_move_tag = rf"\move({pos_x},{pos_y + 28 + soft_shadow_offset_y},{pos_x},{pos_y + soft_shadow_offset_y},0,{slide_ms})"

    pop_animation = rf"{{{pos_tag}\fad({pop_fade_ms},{pop_fade_ms})\t(0,{pop_t1},\fscx108\fscy108)\t({pop_t1},{pop_t2},\fscx100\fscy100)}}"
    soft_fade_animation = rf"{{{pos_tag}\fad({soft_fade_in_ms},{soft_fade_out_ms})}}"
    slide_up_animation = rf"{{{move_tag}\fad({slide_fade_in_ms},{slide_fade_out_ms})}}"
    instant_animation = rf"{{{pos_tag}\fad(25,25)}}"

    for idx, line in enumerate(lines):
        shifted_start = max(0.0, line.start + offset_sec)
        shifted_end = max(shifted_start + 0.4, line.end + offset_sec)
        start_ass = _format_ass_timestamp(shifted_start)
        end_ass = _format_ass_timestamp(shifted_end)

        if effective_transition == LyricTransition.WORD_POP:
            style_name = "TikTokCenter" if preset in (StylePreset.RW_AESTHETIC_SINHALA, StylePreset.SOFT_LINE_FADE) or idx % 2 == 0 else "TikTokAlt"
            word_slices = _compute_single_word_pop_slices(line, shifted_start, shifted_end)
            w_fade = max(20, int(round(45 / anim_speed)))
            w_t1 = max(25, int(round(75 / anim_speed)))
            w_t2 = max(w_t1 + 25, int(round(150 / anim_speed)))
            for w_text, w_start, w_end in word_slices:
                w_start_ass = _format_ass_timestamp(w_start)
                w_end_ass = _format_ass_timestamp(max(w_start + 0.08, w_end))
                safe_w = _escape_ass_text(_transform_lyric_text(w_text))
                w_styled = rf"{{{pos_tag}\fad({w_fade},{w_fade})\t(0,{w_t1},\fscx110\fscy110)\t({w_t1},{w_t2},\fscx100\fscy100)}}{safe_w}"
                if use_soft_shadow_layer:
                    w_shadow = rf"{{{shadow_pos_tag}\blur{soft_shadow_blur}\fad({w_fade},{w_fade})\t(0,{w_t1},\fscx110\fscy110)\t({w_t1},{w_t2},\fscx100\fscy100)}}{safe_w}"
                    dialogue_events.append(
                        f"Dialogue: 0,{w_start_ass},{w_end_ass},TikTokShadow,,0,0,0,,{w_shadow}"
                    )
                if use_glow_layer:
                    w_glow = rf"{{{pos_tag}\blur{glow_blur}\fad({w_fade},{w_fade})\t(0,{w_t1},\fscx110\fscy110)\t({w_t1},{w_t2},\fscx100\fscy100)}}{safe_w}"
                    dialogue_events.append(
                        f"Dialogue: 1,{w_start_ass},{w_end_ass},TikTokGlow,,0,0,0,,{w_glow}"
                    )
                if use_pop_thicken_layer:
                    dialogue_events.append(
                        f"Dialogue: 2,{w_start_ass},{w_end_ass},{style_name}Back,,0,0,0,,{w_styled}"
                    )
                dialogue_events.append(
                    f"Dialogue: 3,{w_start_ass},{w_end_ass},{style_name},,0,0,0,,{w_styled}"
                )
            continue

        shadow_text = ""
        if effective_transition == LyricTransition.WORD_FADE:
            styled_text = _build_progressive_word_fade_line(
                line, pos_tag=pos_tag, text_transform=_transform_lyric_text, speed=anim_speed
            )
            shadow_text = (
                _build_progressive_word_fade_line(
                    line,
                    pos_tag=rf"{shadow_pos_tag}\blur{soft_shadow_blur}",
                    text_transform=_transform_lyric_text,
                    target_alpha_hex=soft_shadow_alpha_hex,
                    speed=anim_speed,
                )
                if use_soft_shadow_layer
                else ""
            )
            glow_text = (
                _build_progressive_word_fade_line(
                    line,
                    pos_tag=rf"{pos_tag}\blur{glow_blur}",
                    text_transform=_transform_lyric_text,
                    target_alpha_hex=glow_alpha_hex,
                    speed=anim_speed,
                )
                if use_glow_layer
                else ""
            )
            style_name = "TikTokCenter" if preset in (StylePreset.RW_AESTHETIC_SINHALA, StylePreset.SOFT_LINE_FADE) or idx % 2 == 0 else "TikTokAlt"
        elif effective_transition == LyricTransition.WORD_HIGHLIGHT:
            styled_text = _build_karaoke_highlight_line(
                line,
                pos_tag=pos_tag,
                text_transform=_transform_lyric_text,
                target_alpha_hex="00",
                dim_alpha_hex="96",
                speed=anim_speed,
            )
            shadow_text = (
                _build_karaoke_highlight_line(
                    line,
                    pos_tag=rf"{shadow_pos_tag}\blur{soft_shadow_blur}",
                    text_transform=_transform_lyric_text,
                    target_alpha_hex=soft_shadow_alpha_hex,
                    dim_alpha_hex="C4",
                    speed=anim_speed,
                )
                if use_soft_shadow_layer
                else ""
            )
            glow_text = (
                _build_karaoke_highlight_line(
                    line,
                    pos_tag=rf"{pos_tag}\blur{glow_blur}",
                    text_transform=_transform_lyric_text,
                    target_alpha_hex=glow_alpha_hex,
                    dim_alpha_hex="FF",
                    speed=anim_speed,
                )
                if use_glow_layer
                else ""
            )
            style_name = "TikTokCenter" if preset in (StylePreset.RW_AESTHETIC_SINHALA, StylePreset.SOFT_LINE_FADE) or idx % 2 == 0 else "TikTokAlt"
        elif effective_transition == LyricTransition.SOFT_FADE:
            escaped_line = _escape_ass_text(_transform_lyric_text(line.text))
            styled_text = f"{soft_fade_animation}{escaped_line}"
            shadow_text = rf"{{{shadow_pos_tag}\blur{soft_shadow_blur}\fad({soft_fade_in_ms},{soft_fade_out_ms})}}{escaped_line}" if use_soft_shadow_layer else ""
            glow_text = rf"{{{pos_tag}\blur{glow_blur}\fad({soft_fade_in_ms},{soft_fade_out_ms})}}{escaped_line}" if use_glow_layer else ""
            style_name = "TikTokCenter" if preset in (StylePreset.RW_AESTHETIC_SINHALA, StylePreset.SOFT_LINE_FADE) or idx % 2 == 0 else "TikTokAlt"
        elif effective_transition == LyricTransition.SLIDE_UP:
            escaped_line = _escape_ass_text(_transform_lyric_text(line.text))
            styled_text = f"{slide_up_animation}{escaped_line}"
            shadow_text = rf"{{{shadow_move_tag}\blur{soft_shadow_blur}\fad({slide_fade_in_ms},{slide_fade_out_ms})}}{escaped_line}" if use_soft_shadow_layer else ""
            glow_text = rf"{{{move_tag}\blur{glow_blur}\fad({slide_fade_in_ms},{slide_fade_out_ms})}}{escaped_line}" if use_glow_layer else ""
            style_name = "TikTokCenter" if preset in (StylePreset.RW_AESTHETIC_SINHALA, StylePreset.SOFT_LINE_FADE) or idx % 2 == 0 else "TikTokAlt"
        elif effective_transition == LyricTransition.INSTANT:
            escaped_line = _escape_ass_text(_transform_lyric_text(line.text))
            styled_text = f"{instant_animation}{escaped_line}"
            shadow_text = rf"{{{shadow_pos_tag}\blur{soft_shadow_blur}\fad(25,25)}}{escaped_line}" if use_soft_shadow_layer else ""
            glow_text = rf"{{{pos_tag}\blur{glow_blur}\fad(25,25)}}{escaped_line}" if use_glow_layer else ""
            style_name = "TikTokCenter" if preset in (StylePreset.RW_AESTHETIC_SINHALA, StylePreset.SOFT_LINE_FADE) or idx % 2 == 0 else "TikTokAlt"
        else:
            escaped_line = _escape_ass_text(_transform_lyric_text(line.text))
            styled_text = f"{pop_animation}{escaped_line}"
            shadow_text = (
                rf"{{{shadow_pos_tag}\blur{soft_shadow_blur}\fad({pop_fade_ms},{pop_fade_ms})\t(0,{pop_t1},\fscx108\fscy108)\t({pop_t1},{pop_t2},\fscx100\fscy100)}}{escaped_line}"
                if use_soft_shadow_layer
                else ""
            )
            glow_text = (
                rf"{{{pos_tag}\blur{glow_blur}\fad({pop_fade_ms},{pop_fade_ms})\t(0,{pop_t1},\fscx108\fscy108)\t({pop_t1},{pop_t2},\fscx100\fscy100)}}{escaped_line}"
                if use_glow_layer
                else ""
            )
            style_name = "TikTokCenter" if idx % 2 == 0 else "TikTokAlt"

        if use_soft_shadow_layer and shadow_text:
            dialogue_events.append(
                f"Dialogue: 0,{start_ass},{end_ass},TikTokShadow,,0,0,0,,{shadow_text}"
            )
        if use_glow_layer and glow_text:
            dialogue_events.append(
                f"Dialogue: 1,{start_ass},{end_ass},TikTokGlow,,0,0,0,,{glow_text}"
            )
        if use_pop_thicken_layer:
            dialogue_events.append(
                f"Dialogue: 2,{start_ass},{end_ass},{style_name}Back,,0,0,0,,{styled_text}"
            )
        dialogue_events.append(
            f"Dialogue: 3,{start_ass},{end_ass},{style_name},,0,0,0,,{styled_text}"
        )

    full_ass_content = ass_header + "\n".join(dialogue_events) + "\n"
    output_ass_path.write_text(full_ass_content, encoding="utf-8-sig")
    logger.info(
        "Generated .ass subtitle file at %s (%d lines, font='%s', size=%d, offset=%.2fs)",
        output_ass_path,
        len(lines),
        font_name,
        font_size,
        offset_sec,
    )
    return output_ass_path
