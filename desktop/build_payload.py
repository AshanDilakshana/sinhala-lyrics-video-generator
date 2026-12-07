"""Pack clean production app files into dist/payload.zip for embedding in the Setup .exe."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
OUT_ZIP = DIST / "payload.zip"

INCLUDE_TOP_FILES = [
    "TikTokStudioPro.exe",
    "VERSION",
    "requirements-core.txt",
    "requirements.txt",
    "README.md",
    "WINDOWS_SETUP.md",
]

INCLUDE_DIRS = [
    ("backend", {"__pycache__", ".pytest_cache"}),
    ("fonts", set()),
    ("frontend/out", set()),
]

EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".tsbuildinfo"}


def should_skip(path: Path, excluded_dirs: set[str]) -> bool:
    name = path.name
    if name.startswith("._") or name == ".DS_Store" or name == "Thumbs.db":
        return True
    if any(part in excluded_dirs for part in path.parts):
        return True
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return True
    return False


def build_payload() -> None:
    DIST.mkdir(parents=True, exist_ok=True)
    if not (ROOT / "frontend" / "out" / "index.html").exists():
        raise FileNotFoundError("frontend/out/index.html missing! Run production frontend build first.")
    if not (ROOT / "TikTokStudioPro.exe").exists():
        raise FileNotFoundError("TikTokStudioPro.exe missing! Compile launcher first.")

    count = 0
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for fname in INCLUDE_TOP_FILES:
            fpath = ROOT / fname
            if fpath.is_file():
                zf.write(fpath, arcname=fname)
                count += 1

        # Include custom app icon
        ico = ROOT / "desktop" / "app.ico"
        if ico.is_file():
            zf.write(ico, arcname="desktop/app.ico")
            count += 1

        for rel_dir, excl_dirs in INCLUDE_DIRS:
            base = ROOT / rel_dir
            if not base.is_dir():
                continue
            for p in sorted(base.rglob("*")):
                if p.is_dir():
                    continue
                if should_skip(p, excl_dirs):
                    continue
                rel_arc = p.relative_to(ROOT).as_posix()
                zf.write(p, arcname=rel_arc)
                count += 1

    size_mb = OUT_ZIP.stat().st_size / (1024 * 1024)
    print(f"Packed {count} files into {OUT_ZIP} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    build_payload()
