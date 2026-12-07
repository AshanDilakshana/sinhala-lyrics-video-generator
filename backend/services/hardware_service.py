import logging
import os
import shutil
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional

from backend.services.media_service import get_ffmpeg_binary

logger = logging.getLogger(__name__)

_HW_LOCK = threading.Lock()
_HW_CACHE: Dict[str, Any] = {}


def _is_gpu_disabled_by_env() -> bool:
    val = os.getenv("USE_GPU", "auto").strip().lower()
    return val in ("0", "false", "no", "off", "cpu")


def detect_gpu_name() -> Optional[str]:
    """Return a human-readable GPU name if an NVIDIA / Apple / hardware GPU is present."""
    if _is_gpu_disabled_by_env():
        return None
    if "gpu_name" in _HW_CACHE:
        return _HW_CACHE["gpu_name"]

    name: Optional[str] = None
    try:
        import torch

        if torch.cuda.is_available():
            name = str(torch.cuda.get_device_name(0)).strip() or "NVIDIA CUDA GPU"
    except Exception:
        pass

    if not name and shutil.which("nvidia-smi"):
        try:
            proc = subprocess.run(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                name = proc.stdout.strip().splitlines()[0].strip()
        except Exception:
            pass

    if not name and sys.platform == "darwin":
        try:
            import torch

            mps = getattr(torch.backends, "mps", None)
            if mps is not None and mps.is_available():
                name = "Apple Silicon GPU"
        except Exception:
            pass

    _HW_CACHE["gpu_name"] = name
    return name


def get_torch_device() -> str:
    """
    Auto-detect the best PyTorch compute device (`cuda`, `mps`, or `cpu`).
    Validates GPU allocation with a tiny tensor so broken drivers cleanly fall back to `cpu`.
    """
    if _is_gpu_disabled_by_env():
        return "cpu"
    if "torch_device" in _HW_CACHE:
        return str(_HW_CACHE["torch_device"])

    with _HW_LOCK:
        if "torch_device" in _HW_CACHE:
            return str(_HW_CACHE["torch_device"])

        device = "cpu"
        try:
            import torch

            if torch.cuda.is_available():
                try:
                    _probe = torch.zeros(1, device="cuda")
                    del _probe
                    device = "cuda"
                    gpu_label = torch.cuda.get_device_name(0)
                    vram_mb = int(
                        torch.cuda.get_device_properties(0).total_memory / (1024 * 1024)
                    )
                    _HW_CACHE["gpu_name"] = gpu_label
                    _HW_CACHE["vram_mb"] = vram_mb
                    logger.info(
                        "PyTorch GPU acceleration enabled: CUDA (%s, %d MB VRAM)",
                        gpu_label,
                        vram_mb,
                    )
                except Exception as exc:
                    logger.warning(
                        "CUDA reported available but probe failed (%s); falling back to CPU.",
                        exc,
                    )
            else:
                mps = getattr(torch.backends, "mps", None)
                if mps is not None and mps.is_available():
                    try:
                        _probe = torch.zeros(1, device="mps")
                        del _probe
                        device = "mps"
                        logger.info("PyTorch GPU acceleration enabled: Apple MPS")
                    except Exception as exc:
                        logger.warning("Apple MPS probe failed (%s); falling back to CPU.", exc)
        except Exception:
            device = "cpu"

        if device == "cpu":
            logger.info("PyTorch compute device: CPU (no supported CUDA/MPS GPU runtime detected)")

        _HW_CACHE["torch_device"] = device
        return device


def _probe_ffmpeg_encoder(ffmpeg_bin: str, encoder_args: List[str]) -> bool:
    """Verify an FFmpeg hardware encoder actually initializes on this machine's GPU/driver."""
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=256x256:d=0.1",
        *encoder_args,
        "-f",
        "null",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        return proc.returncode == 0
    except Exception:
        return False


def get_video_encoder_info() -> Dict[str, Any]:
    """
    Auto-detect a working GPU H.264 hardware encoder (NVENC -> VideoToolbox -> QSV -> AMF)
    and fall back cleanly to CPU `libx264` when no compatible GPU is available.
    """
    if _is_gpu_disabled_by_env():
        return {"encoder": "libx264", "mode": "cpu", "label": "CPU (libx264)"}
    if "video_encoder" in _HW_CACHE:
        return dict(_HW_CACHE["video_encoder"])

    with _HW_LOCK:
        if "video_encoder" in _HW_CACHE:
            return dict(_HW_CACHE["video_encoder"])

        ffmpeg_bin = get_ffmpeg_binary()
        available_encoders = ""
        try:
            enc_proc = subprocess.run(
                [ffmpeg_bin, "-hide_banner", "-encoders"],
                capture_output=True,
                text=True,
                timeout=6,
            )
            available_encoders = enc_proc.stdout or ""
        except Exception:
            available_encoders = ""

        candidates = [
            (
                "h264_nvenc",
                "NVIDIA NVENC GPU",
                ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-pix_fmt", "yuv420p"],
            ),
            (
                "h264_videotoolbox",
                "Apple VideoToolbox GPU",
                ["-c:v", "h264_videotoolbox", "-q:v", "75", "-pix_fmt", "yuv420p"],
            ),
            (
                "h264_qsv",
                "Intel Quick Sync GPU",
                ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "18", "-pix_fmt", "yuv420p"],
            ),
            (
                "h264_amf",
                "AMD AMF GPU",
                ["-c:v", "h264_amf", "-quality", "speed", "-rc", "cqp", "-qp_i", "18", "-qp_p", "18", "-pix_fmt", "yuv420p"],
            ),
        ]

        detected: Dict[str, Any] = {
            "encoder": "libx264",
            "mode": "cpu",
            "label": "CPU (libx264)",
        }

        for enc_name, enc_label, probe_args in candidates:
            if enc_name not in available_encoders:
                continue
            if _probe_ffmpeg_encoder(ffmpeg_bin, probe_args):
                detected = {
                    "encoder": enc_name,
                    "mode": "gpu",
                    "label": enc_label,
                }
                logger.info("FFmpeg hardware video encoding enabled: %s (%s)", enc_name, enc_label)
                break

        if detected["mode"] == "cpu":
            logger.info("FFmpeg video encoding: CPU (libx264 fallback)")

        _HW_CACHE["video_encoder"] = detected
        return dict(detected)


def get_video_encode_args(quality: str = "final", force_cpu: bool = False) -> List[str]:
    """
    Return FFmpeg H.264 encoder flags for either:
      - `quality="intermediate"` (fast clip trim/stitch/loop passes)
      - `quality="final"` (high-fidelity 1080x1920 final render)
    Uses auto-detected GPU encoder when available, or CPU `libx264` when `force_cpu=True` or no GPU.
    """
    enc = "libx264" if force_cpu else get_video_encoder_info()["encoder"]
    is_final = quality == "final"

    if enc == "h264_nvenc":
        if is_final:
            return [
                "-c:v",
                "h264_nvenc",
                "-preset",
                "p5",
                "-tune",
                "hq",
                "-rc",
                "vbr",
                "-cq",
                "16",
                "-b:v",
                "0",
                "-spatial-aq",
                "1",
                "-temporal-aq",
                "1",
                "-profile:v",
                "high",
            ]
        return [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p2",
            "-rc",
            "vbr",
            "-cq",
            "18",
            "-b:v",
            "0",
        ]

    if enc == "h264_videotoolbox":
        return [
            "-c:v",
            "h264_videotoolbox",
            "-q:v",
            "82" if is_final else "74",
            "-profile:v",
            "high",
        ]

    if enc == "h264_qsv":
        return [
            "-c:v",
            "h264_qsv",
            "-preset",
            "medium" if is_final else "veryfast",
            "-global_quality",
            "16" if is_final else "18",
        ]

    if enc == "h264_amf":
        qp = "16" if is_final else "18"
        return [
            "-c:v",
            "h264_amf",
            "-quality",
            "quality" if is_final else "speed",
            "-rc",
            "cqp",
            "-qp_i",
            qp,
            "-qp_p",
            qp,
        ]

    # Universal CPU fallback (`libx264`)
    if is_final:
        return ["-c:v", "libx264", "-preset", "fast", "-crf", "16"]
    return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "18"]


def get_hardware_summary() -> Dict[str, Any]:
    """Return full GPU/CPU acceleration telemetry for `/api/health` and UI status badge."""
    enc_info = get_video_encoder_info()
    ai_device = get_torch_device()
    gpu_name = detect_gpu_name()
    gpu_active = enc_info["mode"] == "gpu" or ai_device in ("cuda", "mps")
    return {
        "gpu_active": gpu_active,
        "gpu_name": gpu_name,
        "vram_mb": _HW_CACHE.get("vram_mb"),
        "video_encoder": enc_info["encoder"],
        "video_encoder_mode": enc_info["mode"],
        "video_encoder_label": enc_info["label"],
        "ai_device": ai_device,
    }
