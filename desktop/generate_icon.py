"""Generate a crisp multi-resolution Windows .ico icon for TikTok Studio Pro."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT_ICO = Path(__file__).resolve().parent / "app.ico"
OUT_PNG = Path(__file__).resolve().parent / "app_icon_256.png"


def make_icon() -> None:
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark studio tile
    pad = 12
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=54,
        fill=(14, 15, 22, 255),
        outline=(56, 189, 248, 220),
        width=6,
    )

    # Subtle inner glow ring
    draw.rounded_rectangle(
        [pad + 10, pad + 10, size - pad - 10, size - pad - 10],
        radius=44,
        outline=(244, 63, 94, 140),
        width=3,
    )

    # Draw stylized "TK" emblem with cyan + rose chromatic offset + crisp white center
    font = None
    for cand in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\calibrib.ttf",
    ):
        if Path(cand).exists():
            font = ImageFont.truetype(cand, 118)
            break
    if font is None:
        font = ImageFont.load_default()

    text = "TK"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (size - tw) // 2 - bbox[0]
    ty = (size - th) // 2 - bbox[1] - 12

    # Cyan left offset, rose right offset, white core
    draw.text((tx - 5, ty - 2), text, font=font, fill=(34, 211, 238, 235))
    draw.text((tx + 5, ty + 2), text, font=font, fill=(244, 63, 94, 235))
    draw.text((tx, ty), text, font=font, fill=(255, 255, 255, 255))

    # Small amber "PRO" pill at bottom
    pill_w, pill_h = 96, 30
    px = (size - pill_w) // 2
    py = size - 62
    draw.rounded_rectangle([px, py, px + pill_w, py + pill_h], radius=14, fill=(245, 158, 11, 255))
    sub_font = None
    for cand in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
        if Path(cand).exists():
            sub_font = ImageFont.truetype(cand, 19)
            break
    if sub_font is None:
        sub_font = ImageFont.load_default()
    sb = draw.textbbox((0, 0), "STUDIO", font=sub_font)
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    draw.text(
        ((size - sw) // 2 - sb[0], py + (pill_h - sh) // 2 - sb[1] - 1),
        "STUDIO",
        font=sub_font,
        fill=(15, 15, 20, 255),
    )

    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT_PNG, format="PNG")
    img.save(
        OUT_ICO,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated {OUT_ICO} ({OUT_ICO.stat().st_size} bytes)")


if __name__ == "__main__":
    make_icon()
