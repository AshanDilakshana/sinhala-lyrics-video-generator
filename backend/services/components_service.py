"""
Permission-First Optional AI Components & Models Manager.

Design principles:
- NEVER auto-download large AI runtimes or neural models in the background.
- Every optional component reports its exact local installation status and download size.
- Downloads ONLY start after the user explicitly confirms permission (`confirmed=True`).
- Supports live progress tracking (percent, MB downloaded/total, speed) and immediate cancel.
- Keeps RTX/NVIDIA GPU auto-detection intact while also offering a Data-Saver CPU option.
"""

from __future__ import annotations

import hashlib
import importlib.util
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Official model checkpoint URLs (same URLs used by demucs.pretrained & torchaudio.pipelines.MMS_FA)
DEMUCS_HTDEMUCS_FILENAME = "955717e8-8726e21a.th"
DEMUCS_HTDEMUCS_URL = (
    "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/955717e8-8726e21a.th"
)
DEMUCS_HTDEMUCS_MIN_BYTES = 50_000_000  # ~84 MB
DEMUCS_HTDEMUCS_SIZE_MB = 84

MMS_FA_FILENAME = "model.pt"
MMS_FA_ALT_FILENAME = "mms_fa_model.pt"
MMS_FA_URL = (
    "https://dl.fbaipublicfiles.com/mms/torchaudio/ctc_alignment_hierarchy/model.pt"
)
MMS_FA_MIN_BYTES = 500_000_000  # ~1.26 GB
MMS_FA_SIZE_MB = 1262

PYTORCH_CUDA_SIZE_MB = 2400
PYTORCH_CPU_SIZE_MB = 250

_DOWNLOAD_LOCK = threading.Lock()
_CANCEL_EVENT = threading.Event()
_ACTIVE_PROC: Optional[subprocess.Popen] = None
_DOWNLOAD_STATE: Dict[str, Any] = {
    "active": False,
    "component_id": None,
    "variant": None,
    "status": "idle",  # idle | downloading | installing | completed | cancelled | error
    "progress": 0,
    "downloaded_mb": 0.0,
    "total_mb": 0.0,
    "speed_mbps": 0.0,
    "step": "",
    "message": "",
    "error": None,
}


def get_torch_checkpoints_dir() -> Path:
    """Resolve PyTorch hub checkpoints cache dir without importing torch (fast & safe)."""
    torch_home = os.environ.get("TORCH_HOME")
    if torch_home:
        base = Path(torch_home)
    else:
        xdg_cache = os.environ.get("XDG_CACHE_HOME")
        if xdg_cache:
            base = Path(xdg_cache) / "torch"
        else:
            base = Path.home() / ".cache" / "torch"
    return base / "hub" / "checkpoints"


def is_nvidia_gpu_present() -> Dict[str, Any]:
    """Quickly detect NVIDIA GPU via nvidia-smi (does not require PyTorch to be installed)."""
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return {"present": False, "name": None, "vram_mb": 0}
    try:
        proc = subprocess.run(
            [
                nvidia_smi,
                "--query-gpu=name,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            first = proc.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in first.split(",")]
            name = parts[0] if parts else "NVIDIA GPU"
            vram = int(float(parts[1])) if len(parts) > 1 and parts[1].isdigit() else 0
            return {"present": True, "name": name, "vram_mb": vram}
    except Exception:
        pass
    return {"present": False, "name": None, "vram_mb": 0}


def is_ai_runtime_installed() -> Dict[str, Any]:
    """
    Check if torch, torchaudio, and demucs are installed without importing torch C-extensions
    on FastAPI worker threads (thread-safe on Windows Python 3.15 + CUDA and returns in <5ms).
    """
    import importlib.metadata

    has_torch = importlib.util.find_spec("torch") is not None
    has_torchaudio = importlib.util.find_spec("torchaudio") is not None
    has_demucs = importlib.util.find_spec("demucs") is not None
    installed = has_torch and has_torchaudio and has_demucs

    cuda_enabled = False
    torch_version = None
    if installed:
        try:
            torch_version = importlib.metadata.version("torch")
            if "+cu" in torch_version.lower() and is_nvidia_gpu_present()["present"]:
                cuda_enabled = True
        except Exception:
            pass

    return {
        "installed": installed,
        "has_torch": has_torch,
        "has_torchaudio": has_torchaudio,
        "has_demucs": has_demucs,
        "torch_version": torch_version,
        "cuda_enabled": cuda_enabled,
    }


def is_demucs_model_installed() -> Dict[str, Any]:
    ckpt = get_torch_checkpoints_dir() / DEMUCS_HTDEMUCS_FILENAME
    if ckpt.is_file():
        size = ckpt.stat().st_size
        if size >= DEMUCS_HTDEMUCS_MIN_BYTES:
            return {
                "installed": True,
                "path": str(ckpt),
                "size_mb": round(size / (1024 * 1024), 1),
            }
    return {"installed": False, "path": str(ckpt), "size_mb": 0.0}


def is_mms_fa_model_installed() -> Dict[str, Any]:
    ckpt_dir = get_torch_checkpoints_dir()
    for name in (MMS_FA_FILENAME, MMS_FA_ALT_FILENAME):
        ckpt = ckpt_dir / name
        if ckpt.is_file():
            size = ckpt.stat().st_size
            if size >= MMS_FA_MIN_BYTES:
                return {
                    "installed": True,
                    "path": str(ckpt),
                    "size_mb": round(size / (1024 * 1024), 1),
                }
    return {
        "installed": False,
        "path": str(ckpt_dir / MMS_FA_FILENAME),
        "size_mb": 0.0,
    }


def get_components_catalog() -> Dict[str, Any]:
    """Return full status of all optional downloadable AI components (no network calls)."""
    gpu = is_nvidia_gpu_present()
    runtime = is_ai_runtime_installed()
    demucs = is_demucs_model_installed()
    mms = is_mms_fa_model_installed()

    recommended_variant = "cuda" if gpu["present"] else "cpu"
    runtime_size_mb = PYTORCH_CUDA_SIZE_MB if gpu["present"] else PYTORCH_CPU_SIZE_MB

    components: List[Dict[str, Any]] = [
        {
            "id": "ai_runtime",
            "name": "AI Compute Engine (PyTorch + Demucs)",
            "short_name": "AI Engine",
            "category": "runtime",
            "description": (
                "Required runtime to run local neural vocal isolation and Sinhala phoneme forced alignment. "
                "Video editing, rendering, manual lyrics, and Photo Editor work without this."
            ),
            "installed": runtime["installed"],
            "installed_detail": (
                f"PyTorch {runtime['torch_version']} ({'NVIDIA CUDA GPU' if runtime['cuda_enabled'] else 'CPU'})"
                if runtime["installed"]
                else None
            ),
            "size_mb": runtime_size_mb,
            "size_label": f"~{runtime_size_mb / 1000:.1f} GB" if runtime_size_mb >= 1000 else f"~{runtime_size_mb} MB",
            "requires": [],
            "variants": [
                {
                    "id": "cuda",
                    "label": f"NVIDIA GPU (CUDA) — Fastest",
                    "size_mb": PYTORCH_CUDA_SIZE_MB,
                    "size_label": "~2.4 GB",
                    "recommended": gpu["present"],
                    "available": gpu["present"],
                    "note": (
                        f"Detected: {gpu['name']} ({gpu['vram_mb']} MB VRAM)"
                        if gpu["present"]
                        else "No NVIDIA GPU detected on this PC"
                    ),
                },
                {
                    "id": "cpu",
                    "label": "Standard CPU — Data Saver",
                    "size_mb": PYTORCH_CPU_SIZE_MB,
                    "size_label": "~250 MB",
                    "recommended": not gpu["present"],
                    "available": True,
                    "note": "Smaller download (saves ~2.1 GB data); works on any Windows PC",
                },
            ],
            "recommended_variant": recommended_variant,
        },
        {
            "id": "demucs_model",
            "name": "Neural Vocal Isolation Model (Demucs htdemucs)",
            "short_name": "Vocal Isolation",
            "category": "model",
            "description": (
                "Separates clean singing vocals from background music before syncing lyrics, "
                "dramatically improving Sinhala lyric timing accuracy."
            ),
            "installed": demucs["installed"],
            "installed_detail": f"Cached locally ({demucs['size_mb']} MB)" if demucs["installed"] else None,
            "size_mb": DEMUCS_HTDEMUCS_SIZE_MB,
            "size_label": f"{DEMUCS_HTDEMUCS_SIZE_MB} MB",
            "requires": ["ai_runtime"],
            "variants": [],
            "recommended_variant": None,
        },
        {
            "id": "mms_fa_model",
            "name": "Sinhala Phoneme Forced Alignment Model (Meta MMS)",
            "short_name": "Lyrics Aligner",
            "category": "model",
            "description": (
                "Word-level acoustic alignment model for ultra-accurate karaoke and Sinhala lyric sync. "
                "Downloaded once and works 100% offline afterward."
            ),
            "installed": mms["installed"],
            "installed_detail": f"Cached locally ({mms['size_mb']} MB)" if mms["installed"] else None,
            "size_mb": MMS_FA_SIZE_MB,
            "size_label": "1.26 GB",
            "requires": ["ai_runtime"],
            "variants": [],
            "recommended_variant": None,
        },
    ]

    installed_count = sum(1 for c in components if c["installed"])
    missing_count = len(components) - installed_count

    with _DOWNLOAD_LOCK:
        download_snapshot = dict(_DOWNLOAD_STATE)

    return {
        "components": components,
        "installed_count": installed_count,
        "total_count": len(components),
        "missing_count": missing_count,
        "all_installed": missing_count == 0,
        "gpu": gpu,
        "download": download_snapshot,
    }


def get_download_status() -> Dict[str, Any]:
    with _DOWNLOAD_LOCK:
        return dict(_DOWNLOAD_STATE)


def _set_download_state(**kwargs: Any) -> None:
    with _DOWNLOAD_LOCK:
        _DOWNLOAD_STATE.update(kwargs)


def cancel_active_download() -> Dict[str, Any]:
    """Cancel any currently running component download immediately."""
    global _ACTIVE_PROC
    _CANCEL_EVENT.set()
    proc = _ACTIVE_PROC
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    _set_download_state(
        status="cancelled",
        active=False,
        step="Cancelled",
        message="Download cancelled by user.",
        error=None,
    )
    return get_download_status()


def _download_file_with_progress(
    url: str,
    dest_path: Path,
    expected_mb: float,
    component_label: str,
) -> None:
    """Download a single checkpoint file atomically (.part -> final) with live progress & cancel."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "TikTokStudioPro-Downloader/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            total_bytes = int(resp.headers.get("Content-Length") or 0)
            total_mb = round(total_bytes / (1024 * 1024), 1) if total_bytes > 0 else float(expected_mb)
            downloaded = 0
            start_t = time.monotonic()
            last_ui_t = 0.0

            _set_download_state(
                status="downloading",
                progress=1,
                downloaded_mb=0.0,
                total_mb=total_mb,
                speed_mbps=0.0,
                step=f"Downloading {component_label}...",
                message=f"Downloading {component_label} (0.0 / {total_mb:.1f} MB)...",
            )

            with open(tmp_path, "wb") as out_f:
                while True:
                    if _CANCEL_EVENT.is_set():
                        raise InterruptedError("Download cancelled by user.")
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out_f.write(chunk)
                    downloaded += len(chunk)

                    now = time.monotonic()
                    if now - last_ui_t >= 0.25:
                        last_ui_t = now
                        elapsed = max(0.05, now - start_t)
                        dl_mb = downloaded / (1024 * 1024)
                        speed = dl_mb / elapsed
                        pct = (
                            min(99, int(round((downloaded / total_bytes) * 100)))
                            if total_bytes > 0
                            else min(95, int(round((dl_mb / max(1.0, expected_mb)) * 100)))
                        )
                        _set_download_state(
                            progress=pct,
                            downloaded_mb=round(dl_mb, 1),
                            total_mb=total_mb,
                            speed_mbps=round(speed, 2),
                            message=f"{dl_mb:.1f} / {total_mb:.1f} MB ({speed:.1f} MB/s)",
                        )

        if _CANCEL_EVENT.is_set():
            raise InterruptedError("Download cancelled by user.")

        # Atomic move into PyTorch hub checkpoints directory
        os.replace(str(tmp_path), str(dest_path))
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        raise


def _install_ai_runtime(variant: str) -> None:
    """Install PyTorch + TorchAudio + Demucs using pip inside the active Python venv."""
    global _ACTIVE_PROC
    use_cuda = variant == "cuda"
    expected_mb = PYTORCH_CUDA_SIZE_MB if use_cuda else PYTORCH_CPU_SIZE_MB
    label = "PyTorch CUDA GPU Engine" if use_cuda else "PyTorch CPU Engine"

    _set_download_state(
        status="downloading",
        progress=5,
        downloaded_mb=0.0,
        total_mb=float(expected_mb),
        speed_mbps=0.0,
        step=f"Installing {label}...",
        message=f"Downloading and installing {label}. This may take a few minutes depending on your connection.",
    )

    # Step 1: torch + torchaudio
    if use_cuda:
        torch_cmd = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--upgrade",
            "torch",
            "torchaudio",
            "--index-url",
            "https://download.pytorch.org/whl/cu126",
        ]
    else:
        torch_cmd = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--upgrade",
            "torch",
            "torchaudio",
            "--index-url",
            "https://download.pytorch.org/whl/cpu",
        ]

    steps = [
        (torch_cmd, 10, 75, f"Downloading {label}..."),
        (
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--no-deps",
                "demucs==4.0.1",
            ],
            78,
            88,
            "Installing Demucs vocal separator...",
        ),
        (
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "dora-search",
                "einops",
                "julius>=0.2.3",
                "lameenc>=1.2",
                "openunmix",
                "pyyaml",
                "tqdm",
                "huggingface-hub>=0.25.0",
            ],
            90,
            98,
            "Installing AI helper packages...",
        ),
    ]

    for cmd, start_pct, end_pct, step_msg in steps:
        if _CANCEL_EVENT.is_set():
            raise InterruptedError("Download cancelled by user.")
        _set_download_state(progress=start_pct, step=step_msg, message=step_msg)
        creationflags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
        proc = subprocess.Popen(
            cmd,
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        _ACTIVE_PROC = proc
        last_line = ""
        cur_pct = start_pct
        assert proc.stdout is not None
        for line in proc.stdout:
            if _CANCEL_EVENT.is_set():
                proc.terminate()
                raise InterruptedError("Download cancelled by user.")
            stripped = line.strip()
            if stripped:
                last_line = stripped[:160]
                if "Downloading" in stripped or "Installing" in stripped or "Collecting" in stripped:
                    cur_pct = min(end_pct, cur_pct + 2)
                    _set_download_state(progress=cur_pct, message=last_line)
        rc = proc.wait()
        _ACTIVE_PROC = None
        if rc != 0:
            raise RuntimeError(f"Package installation failed (code {rc}): {last_line}")


def start_component_download(
    component_id: str,
    confirmed: bool,
    variant: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Start downloading an optional AI component in a background thread.
    Strictly requires `confirmed=True` so no background download ever occurs without user permission.
    """
    if not confirmed:
        raise ValueError("Explicit user permission (confirmed=true) is required before downloading.")

    valid_ids = {"ai_runtime", "demucs_model", "mms_fa_model"}
    if component_id not in valid_ids:
        raise ValueError(f"Unknown component_id: {component_id}")

    with _DOWNLOAD_LOCK:
        if _DOWNLOAD_STATE["active"]:
            raise RuntimeError(
                f"Another download ({_DOWNLOAD_STATE['component_id']}) is already in progress."
            )
        _CANCEL_EVENT.clear()
        _DOWNLOAD_STATE.update(
            {
                "active": True,
                "component_id": component_id,
                "variant": variant,
                "status": "downloading",
                "progress": 0,
                "downloaded_mb": 0.0,
                "total_mb": 0.0,
                "speed_mbps": 0.0,
                "step": "Preparing download...",
                "message": "Connecting...",
                "error": None,
            }
        )

    def _worker() -> None:
        try:
            if component_id == "ai_runtime":
                gpu = is_nvidia_gpu_present()
                chosen = variant if variant in ("cuda", "cpu") else ("cuda" if gpu["present"] else "cpu")
                if chosen == "cuda" and not gpu["present"]:
                    chosen = "cpu"
                _install_ai_runtime(chosen)
            elif component_id == "demucs_model":
                dest = get_torch_checkpoints_dir() / DEMUCS_HTDEMUCS_FILENAME
                _download_file_with_progress(
                    DEMUCS_HTDEMUCS_URL,
                    dest,
                    DEMUCS_HTDEMUCS_SIZE_MB,
                    "Demucs Vocal Isolation Model",
                )
            elif component_id == "mms_fa_model":
                dest = get_torch_checkpoints_dir() / MMS_FA_FILENAME
                _download_file_with_progress(
                    MMS_FA_URL,
                    dest,
                    MMS_FA_SIZE_MB,
                    "Meta MMS Forced Alignment Model",
                )

            # Reset persistent AI worker so it immediately sees the newly downloaded runtime/model
            try:
                from backend.services.ai_gpu_worker import reset_ai_worker

                reset_ai_worker()
            except Exception:
                pass

            _set_download_state(
                active=False,
                status="completed",
                progress=100,
                step="Installed",
                message="Component downloaded and ready to use!",
                error=None,
            )
        except InterruptedError:
            _set_download_state(
                active=False,
                status="cancelled",
                step="Cancelled",
                message="Download cancelled by user.",
                error=None,
            )
        except Exception as exc:
            logger.exception("Component download '%s' failed", component_id)
            _set_download_state(
                active=False,
                status="error",
                step="Download Failed",
                message="Could not complete download. Please check your internet connection/data and try again.",
                error=str(exc)[:240],
            )

    threading.Thread(target=_worker, daemon=True, name=f"component-dl-{component_id}").start()
    return get_download_status()
