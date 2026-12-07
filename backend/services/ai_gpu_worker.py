"""
Dedicated main-thread GPU AI worker process for Demucs (`htdemucs`) vocal separation
and Meta `torchaudio.pipelines.MMS_FA` forced alignment.

Why a dedicated process?
- On Windows + Python 3.15 + PyTorch CUDA (`2.14.1+cu126`), running PyTorch ops from
  non-main worker threads (`asyncio.to_thread` / `ThreadPoolExecutor`) triggers a
  CPython 3.15 C-API access violation (`0xc0000005` in `python315.dll`).
- Running all PyTorch / CUDA inference strictly on the MAIN THREAD of a persistent
  subprocess eliminates thread-safety crashes completely, keeps models warm on the
  RTX 3050 (or auto-falls back to CPU when no GPU is present), and guarantees that
  any GPU/OOM hiccup can never bring down the FastAPI server.
"""

import atexit
import json
import logging
import math
import os
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

_RESP_PREFIX = "__AI_GPU_RESP__:"
_CLIENT_LOCK = threading.Lock()
_WORKER_PROC: Optional[subprocess.Popen] = None


def _terminate_worker_unlocked() -> None:
    global _WORKER_PROC
    proc = _WORKER_PROC
    _WORKER_PROC = None
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except Exception:
                proc.kill()
    except Exception:
        pass


atexit.register(_terminate_worker_unlocked)


def reset_ai_worker() -> None:
    """Terminate the persistent AI worker so newly downloaded models/runtimes are picked up."""
    with _CLIENT_LOCK:
        _terminate_worker_unlocked()


def _ensure_worker_unlocked() -> subprocess.Popen:
    global _WORKER_PROC
    if _WORKER_PROC is not None and _WORKER_PROC.poll() is None:
        return _WORKER_PROC

    _terminate_worker_unlocked()
    project_root = str(Path(__file__).resolve().parent.parent.parent)
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{project_root}{os.pathsep}{existing_pp}" if existing_pp else project_root
    )
    env["PYTHONUNBUFFERED"] = "1"

    _WORKER_PROC = subprocess.Popen(
        [sys.executable, "-u", "-m", "backend.services.ai_gpu_worker"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        cwd=project_root,
        env=env,
    )
    return _WORKER_PROC


def _call_worker(payload: Dict[str, Any], timeout_sec: float = 180.0) -> Dict[str, Any]:
    """Send a JSON command to the persistent main-thread AI worker and read its JSON response."""
    with _CLIENT_LOCK:
        for attempt in range(2):
            proc = _ensure_worker_unlocked()
            assert proc.stdin is not None and proc.stdout is not None
            try:
                proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                proc.stdin.flush()
            except Exception as write_exc:
                logger.warning("AI GPU worker write failed (%s); restarting worker.", write_exc)
                _terminate_worker_unlocked()
                if attempt == 0:
                    continue
                return {"ok": False, "error": f"Worker write failed: {write_exc}"}

            deadline = time.monotonic() + timeout_sec
            while True:
                if time.monotonic() > deadline:
                    logger.warning("AI GPU worker timed out after %.0fs; restarting.", timeout_sec)
                    _terminate_worker_unlocked()
                    return {"ok": False, "error": "AI worker timed out"}
                line = proc.stdout.readline()
                if not line:
                    err_tail = ""
                    try:
                        if proc.stderr is not None:
                            err_tail = (proc.stderr.read() or "")[-300:]
                    except Exception:
                        pass
                    logger.warning(
                        "AI GPU worker exited unexpectedly (rc=%s): %s",
                        proc.poll(),
                        err_tail,
                    )
                    _terminate_worker_unlocked()
                    if attempt == 0:
                        break
                    return {"ok": False, "error": f"AI worker exited: {err_tail}"}
                if line.startswith(_RESP_PREFIX):
                    try:
                        return json.loads(line[len(_RESP_PREFIX) :])
                    except Exception as parse_exc:
                        return {"ok": False, "error": f"Bad worker response: {parse_exc}"}
        return {"ok": False, "error": "AI worker unavailable"}


def run_demucs_in_worker(src_path: Path, out_wav_path: Path) -> Tuple[bool, str, float, str]:
    """
    Run Demucs (`htdemucs`) neural vocal isolation on the worker's main thread (GPU if available,
    auto-fallback to CPU). Returns `(ok, device_used, elapsed_sec, error_msg)`.
    NEVER silently downloads models without user permission.
    """
    try:
        from backend.services.components_service import (
            is_ai_runtime_installed,
            is_demucs_model_installed,
        )

        if not is_ai_runtime_installed()["installed"]:
            return False, "cpu", 0.0, "AI Engine not downloaded yet (open AI Models to download)"
        if not is_demucs_model_installed()["installed"]:
            return False, "cpu", 0.0, "Demucs vocal model not downloaded yet (open AI Models to download)"
    except Exception:
        pass

    resp = _call_worker(
        {
            "op": "demucs",
            "src_path": str(src_path.resolve()),
            "out_wav_path": str(out_wav_path.resolve()),
        },
        timeout_sec=180.0,
    )
    if resp.get("ok"):
        return (
            True,
            str(resp.get("device", "cpu")),
            float(resp.get("elapsed", 0.0)),
            "",
        )
    return False, "cpu", 0.0, str(resp.get("error", "Demucs worker failed"))


def run_mms_align_in_worker(
    vocal_wav_path: Path,
    transcript_words: List[str],
    transcript_compact: List[str],
    reg_start: float,
    reg_end: float,
    ctx_start: float,
    ctx_end: float,
    target_sr: int = 16000,
) -> Dict[str, Any]:
    """
    Run Meta `MMS_FA` acoustic emission + CTC forced alignment on the worker's main thread
    (GPU if available, auto-fallback to CPU).
    NEVER silently downloads models without user permission.
    """
    try:
        from backend.services.components_service import (
            is_ai_runtime_installed,
            is_mms_fa_model_installed,
        )

        if not is_ai_runtime_installed()["installed"]:
            return {
                "ok": False,
                "not_installed": True,
                "error": "AI Engine not downloaded yet (open AI Models to download)",
            }
        if not is_mms_fa_model_installed()["installed"]:
            return {
                "ok": False,
                "not_installed": True,
                "error": "Meta MMS model not downloaded yet (open AI Models to download)",
            }
    except Exception:
        pass

    return _call_worker(
        {
            "op": "mms_align",
            "vocal_wav_path": str(vocal_wav_path.resolve()),
            "transcript_words": transcript_words,
            "transcript_compact": transcript_compact,
            "reg_start": float(reg_start),
            "reg_end": float(reg_end),
            "ctx_start": float(ctx_start),
            "ctx_end": float(ctx_end),
            "target_sr": int(target_sr),
        },
        timeout_sec=180.0,
    )


# ============================================================================
# WORKER PROCESS MAIN LOOP (ALL PYTORCH / CUDA CALLS RUN STRICTLY ON MAIN THREAD)
# ============================================================================


def _worker_main() -> None:
    import torch
    import torchaudio
    import torchaudio.functional as TAF
    from backend.services.hardware_service import get_torch_device
    from backend.services.media_service import get_ffmpeg_binary

    ai_device = get_torch_device()
    demucs_model = None
    demucs_vocals_idx = 3
    demucs_unavailable = False

    ctc_model = None
    ctc_tokenizer = None
    ctc_aligner = None
    ctc_sr = 16000
    ctc_device = ai_device
    ctc_unavailable = False

    def _load_mono_16k(wav_path: Path, target_sr: int = 16000) -> np.ndarray:
        try:
            with wave.open(str(wav_path), "rb") as wf:
                if wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == target_sr:
                    raw = wf.readframes(wf.getnframes())
                    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        except Exception:
            pass
        ffmpeg_bin = get_ffmpeg_binary()
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(wav_path),
                "-f",
                "f32le",
                "-acodec",
                "pcm_f32le",
                "-ac",
                "1",
                "-ar",
                str(target_sr),
                "-loglevel",
                "error",
                "pipe:1",
            ],
            check=True,
            capture_output=True,
        )
        return np.frombuffer(proc.stdout, dtype=np.float32).copy()

    def _handle_demucs(req: Dict[str, Any]) -> Dict[str, Any]:
        nonlocal demucs_model, demucs_vocals_idx, demucs_unavailable
        if demucs_unavailable:
            return {"ok": False, "error": "demucs unavailable"}
        if demucs_model is None:
            try:
                from demucs.pretrained import get_model

                demucs_model = get_model("htdemucs")
                demucs_model.eval()
                demucs_vocals_idx = (
                    demucs_model.sources.index("vocals")
                    if "vocals" in demucs_model.sources
                    else 3
                )
            except Exception as exc:
                demucs_unavailable = True
                return {"ok": False, "error": f"Could not load Demucs: {exc}"}

        from demucs.apply import apply_model

        src_path = Path(req["src_path"])
        out_wav_path = Path(req["out_wav_path"])
        ffmpeg_bin = get_ffmpeg_binary()

        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(src_path),
                "-f",
                "f32le",
                "-acodec",
                "pcm_f32le",
                "-ac",
                "2",
                "-ar",
                str(demucs_model.samplerate),
                "-loglevel",
                "error",
                "pipe:1",
            ],
            check=True,
            capture_output=True,
            timeout=45,
        )
        pcm = np.frombuffer(proc.stdout, dtype=np.float32).copy()
        if pcm.size < demucs_model.samplerate:
            return {"ok": False, "error": "Audio too short for Demucs"}

        wav_stereo = torch.from_numpy(pcm.reshape(-1, 2).T)
        ref = wav_stereo.mean(dim=0)
        ref_mean = ref.mean()
        ref_std = ref.std().clamp(min=1e-6)
        wav_in = ((wav_stereo - ref_mean) / ref_std).unsqueeze(0)

        t0 = time.monotonic()
        used_device = ai_device
        with torch.inference_mode():
            try:
                stems = apply_model(
                    demucs_model,
                    wav_in,
                    device=ai_device,
                    shifts=1,
                    split=True,
                    segment=7,
                    overlap=0.25,
                    progress=False,
                )
            except Exception:
                if ai_device == "cpu":
                    raise
                used_device = "cpu"
                if ai_device == "cuda" and torch.cuda.is_available():
                    try:
                        torch.cuda.empty_cache()
                    except Exception:
                        pass
                demucs_model.to("cpu")
                stems = apply_model(
                    demucs_model,
                    wav_in,
                    device="cpu",
                    shifts=1,
                    split=True,
                    overlap=0.25,
                    progress=False,
                )

        vocals_stereo = stems[0, demucs_vocals_idx].detach().cpu() * ref_std + ref_mean
        if used_device == "cuda" and torch.cuda.is_available():
            try:
                del stems
                demucs_model.to("cpu")
                torch.cuda.empty_cache()
            except Exception:
                pass

        vocals_mono = vocals_stereo.mean(dim=0, keepdim=True)
        if demucs_model.samplerate != 16000:
            vocals_16k = TAF.resample(vocals_mono, demucs_model.samplerate, 16000)
        else:
            vocals_16k = vocals_mono

        samples_i16 = (
            vocals_16k.squeeze(0).clamp(-1.0, 1.0).numpy() * 32767.0
        ).astype(np.int16)

        out_wav_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(samples_i16.tobytes())

        return {
            "ok": True,
            "device": used_device,
            "elapsed": round(time.monotonic() - t0, 3),
        }

    def _handle_mms_align(req: Dict[str, Any]) -> Dict[str, Any]:
        nonlocal ctc_model, ctc_tokenizer, ctc_aligner, ctc_sr, ctc_device, ctc_unavailable
        if ctc_unavailable:
            return {"ok": False, "error": "MMS_FA unavailable"}
        if ctc_model is None:
            try:
                bundle = torchaudio.pipelines.MMS_FA
                ckpt_path = Path(torch.hub.get_dir()) / "checkpoints" / "mms_fa_model.pt"
                if ckpt_path.exists() and ckpt_path.stat().st_size > 100_000_000:
                    model = bundle.get_model(with_star=True, dl_kwargs={"file_name": "mms_fa_model.pt"})
                else:
                    model = bundle.get_model(with_star=True)
                model.eval()
                active_dev = ai_device
                if active_dev != "cpu":
                    try:
                        model = model.to(active_dev)
                    except Exception:
                        model = model.to("cpu")
                        active_dev = "cpu"
                ctc_model = model
                ctc_tokenizer = bundle.get_tokenizer()
                ctc_aligner = bundle.get_aligner()
                ctc_sr = int(getattr(bundle, "sample_rate", 16000))
                ctc_device = active_dev
            except Exception as exc:
                ctc_unavailable = True
                return {"ok": False, "error": f"Could not load MMS_FA: {exc}"}

        target_sr = int(req.get("target_sr", ctc_sr) or ctc_sr)
        samples = _load_mono_16k(Path(req["vocal_wav_path"]), target_sr=target_sr)
        if len(samples) < int(target_sr * 0.4):
            return {"ok": False, "error": "Audio too short"}

        reg_start = float(req["reg_start"])
        reg_end = float(req["reg_end"])
        ctx_start = float(req["ctx_start"])
        ctx_end = float(req["ctx_end"])

        s_samp = int(round(ctx_start * target_sr))
        e_samp = max(s_samp + 320, int(round(ctx_end * target_sr)))
        seg_samples = samples[s_samp:e_samp]
        waveform = torch.from_numpy(seg_samples).unsqueeze(0)

        t0 = time.monotonic()
        used_device = ctc_device
        with torch.inference_mode():
            try:
                wf_in = waveform.to(ctc_device) if ctc_device != "cpu" else waveform
                emission, _ = ctc_model(wf_in)
                emission = emission[0].detach().cpu()
                if ctc_device == "cuda" and torch.cuda.is_available():
                    del wf_in
                    torch.cuda.empty_cache()
            except Exception:
                if ctc_device == "cpu":
                    raise
                if ctc_device == "cuda" and torch.cuda.is_available():
                    try:
                        torch.cuda.empty_cache()
                    except Exception:
                        pass
                ctc_model.to("cpu")
                ctc_device = "cpu"
                used_device = "cpu"
                emission, _ = ctc_model(waveform)
                emission = emission[0].detach().cpu()

        num_frames = int(emission.size(0))
        if num_frames < 10:
            return {"ok": False, "error": "Too few emission frames"}

        frame_dur = (len(seg_samples) / float(target_sr)) / float(num_frames)
        f_lo = max(0, min(num_frames - 4, int(math.floor((reg_start - ctx_start) / frame_dur))))
        f_hi = max(f_lo + 4, min(num_frames, int(math.ceil((reg_end - ctx_start) / frame_dur))))
        emission_crop = emission[f_lo:f_hi]
        crop_origin_sec = ctx_start + f_lo * frame_dur

        transcript_words: List[str] = req["transcript_words"]
        transcript_compact: List[str] = req["transcript_compact"]
        used_compact = False

        tokenized = ctc_tokenizer(transcript_words)
        total_targets = sum(len(ts) for ts in tokenized)
        if emission_crop.size(0) < total_targets + 2:
            tokenized = ctc_tokenizer(transcript_compact)
            total_targets = sum(len(ts) for ts in tokenized)
            if emission_crop.size(0) < total_targets + 2:
                return {
                    "ok": False,
                    "error": f"Insufficient frames ({int(emission_crop.size(0))}) for {total_targets} targets",
                }
            used_compact = True

        aligned_spans = ctc_aligner(emission_crop, tokenized)
        serialized_spans = [
            [[int(sp.start), int(sp.end), float(sp.score)] for sp in sp_list]
            for sp_list in aligned_spans
        ]

        return {
            "ok": True,
            "used_compact": used_compact,
            "frame_dur": frame_dur,
            "crop_origin_sec": crop_origin_sec,
            "device": used_device,
            "elapsed": round(time.monotonic() - t0, 3),
            "spans": serialized_spans,
        }

    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            req = json.loads(raw_line)
            op = req.get("op")
            if op == "demucs":
                resp = _handle_demucs(req)
            elif op == "mms_align":
                resp = _handle_mms_align(req)
            elif op == "ping":
                resp = {"ok": True, "device": ai_device}
            else:
                resp = {"ok": False, "error": f"Unknown op: {op}"}
        except Exception as exc:
            resp = {"ok": False, "error": str(exc)}
        sys.stdout.write(_RESP_PREFIX + json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    _worker_main()
