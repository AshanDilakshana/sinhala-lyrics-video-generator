import asyncio
import json
import logging
import os
import re
import shutil
import sys
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response

from backend.config import (
    CLEANUP_INTERVAL_MINUTES,
    DOWNLOADS_EXPORT_DIR,
    DRAFTS_EXPORT_DIR,
    FONTS_DIR,
    FRONTEND_ORIGIN,
    OUTPUT_DIR,
    OUTPUT_TTL_HOURS,
    SONGS_CACHE_DIR,
    TEMP_CACHE_TTL_HOURS,
    TEMP_DIR,
    TEMP_JOB_TTL_HOURS,
)

# Detect GPU hardware once on the main thread at startup so `/api/health` is instant
# and never calls PyTorch from a background thread (all PyTorch AI inference runs in
# the dedicated main-thread subprocess `backend.services.ai_gpu_worker`).
from backend.services.hardware_service import get_hardware_summary as _preload_hw_summary
try:
    _preload_hw_summary()
except Exception:
    pass
from backend.models import (
    ColorGradePreset,
    FrameLayout,
    JobStage,
    JobStatusResponse,
    LoopMode,
    LyricLine,
    LyricTransition,
    LyricsResult,
    LyricsSourceTier,
    StylePreset,
    VideoEditConfig,
)
from backend.services.font_service import (
    delete_custom_font,
    download_font_from_internet,
    extract_system_font_ttf,
    list_available_fonts,
    render_ffmpeg_font_preview_png,
    save_uploaded_font,
)
from backend.services.lyrics_service import (
    fetch_lrclib_lyrics,
    fetch_spotify_lyrics,
    lines_to_lrc,
    resolve_synced_lyrics,
)
from backend.services.sri_lanka_lyrics_service import fetch_sri_lankan_lyrics_by_title
from backend.services.media_service import (
    download_media_from_url,
    extract_audio_from_video,
    get_media_duration,
    probe_video_qualities,
    save_uploaded_file,
    save_uploaded_visual_clips,
)
from backend.services.subtitle_service import generate_ass_subtitles
from backend.services.video_service import (
    cleanup_temp_directory,
    parse_kept_video_segments,
    remap_lyrics_to_segments,
    render_aesthetic_lyrics_video,
    slice_audio_by_segments,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("backend.main")


def _path_latest_mtime(path: Path) -> float:
    """Return the newest modification timestamp of `path` (or files inside it)."""
    try:
        newest = path.stat().st_mtime
        if path.is_dir():
            for child in path.rglob("*"):
                try:
                    newest = max(newest, child.stat().st_mtime)
                except OSError:
                    pass
        return newest
    except OSError:
        return 0.0


def cleanup_expired_storage() -> Dict[str, int]:
    """
    Auto-expire and delete unused temporary caches, leftover job dirs, and old
    internal `outputs/` renders based on configured TTLs.
    Never deletes `DOWNLOADS_EXPORT_DIR`, `DRAFTS_EXPORT_DIR`, `jobs_state.json`,
    or directories belonging to currently running jobs.
    """
    now = time.time()
    cache_cutoff = now - max(0.25, TEMP_CACHE_TTL_HOURS) * 3600.0
    job_cutoff = now - max(0.25, TEMP_JOB_TTL_HOURS) * 3600.0
    output_cutoff = now - max(0.5, OUTPUT_TTL_HOURS) * 3600.0

    active_job_ids = {
        jid
        for jid, job in JOBS.items()
        if job.stage not in (JobStage.COMPLETED, JobStage.FAILED)
    }

    removed_temp = 0
    removed_outputs = 0

    if SONGS_CACHE_DIR.exists():
        for entry in list(SONGS_CACHE_DIR.iterdir()):
            if _path_latest_mtime(entry) < cache_cutoff:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
                removed_temp += 1

    if TEMP_DIR.exists():
        for entry in list(TEMP_DIR.iterdir()):
            if entry.name in ("songs_cache", "jobs_state.json") or entry.name in active_job_ids:
                continue
            cutoff = cache_cutoff if entry.name.startswith("fetched_clip_") else job_cutoff
            if _path_latest_mtime(entry) < cutoff:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
                removed_temp += 1

    if OUTPUT_DIR.exists():
        for entry in list(OUTPUT_DIR.iterdir()):
            if entry.stem in active_job_ids:
                continue
            if _path_latest_mtime(entry) < output_cutoff:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
                removed_outputs += 1

    if removed_temp or removed_outputs:
        logger.info(
            "Auto-cleanup expired %d temp item(s) and %d internal output file(s).",
            removed_temp,
            removed_outputs,
        )
    return {"removed_temp": removed_temp, "removed_outputs": removed_outputs}


async def _periodic_storage_cleanup_loop() -> None:
    interval_sec = max(60.0, CLEANUP_INTERVAL_MINUTES * 60.0)
    while True:
        try:
            await asyncio.sleep(interval_sec)
            cleanup_expired_storage()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.debug("Periodic storage cleanup warning: %s", exc)


@asynccontextmanager
async def _app_lifespan(_app: FastAPI):
    cleanup_expired_storage()
    cleanup_task = asyncio.create_task(_periodic_storage_cleanup_loop())
    try:
        yield
    finally:
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="TikTok Aesthetic AI Lyrics Video Editor API",
    description=(
        "Full-stack TikTok / Musical.ly Video Editor with Sinhala Vocal-Formant DP Aligner, "
        "Live Audio-to-Caption Sync Studio, Custom Sinhala Font Manager, and FFmpeg Renderer."
    ),
    version="3.0.0",
    lifespan=_app_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN, "http://localhost:3000", "http://127.0.0.1:3000", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount isolated Photo Editor Studio router (`/api/photo-editor/*`)
from backend.photo_editor import photo_editor_router
app.include_router(photo_editor_router)

JOBS: Dict[str, JobStatusResponse] = {}
JOBS_STATE_FILE = TEMP_DIR / "jobs_state.json"


def _persist_jobs_state() -> None:
    try:
        TEMP_DIR.mkdir(parents=True, exist_ok=True)
        # Keep the 40 most recent jobs
        recent_items = list(JOBS.items())[-40:]
        serializable = {jid: job.model_dump(mode="json") for jid, job in recent_items}
        JOBS_STATE_FILE.write_text(json.dumps(serializable, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        logger.debug("Could not persist jobs state: %s", exc)


def _load_jobs_state() -> None:
    if not JOBS_STATE_FILE.exists():
        return
    try:
        raw = json.loads(JOBS_STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return
        changed = False
        for jid, data in raw.items():
            if not isinstance(data, dict):
                continue
            job = JobStatusResponse(**data)
            if job.stage not in (JobStage.COMPLETED, JobStage.FAILED):
                job.stage = JobStage.FAILED
                job.progress = 100
                job.message = "Server reloaded while job was running."
                job.error = "Backend server restarted while job was running. Please click Render again."
                changed = True
            JOBS[jid] = job
        if changed:
            _persist_jobs_state()
    except Exception as exc:
        logger.debug("Could not load persisted jobs state: %s", exc)


_load_jobs_state()


def _update_job(
    job_id: str,
    stage: JobStage,
    progress: int,
    message: str,
    **kwargs,
) -> JobStatusResponse:
    current = JOBS.get(job_id)
    payload = current.model_dump() if current else {"job_id": job_id}
    payload.update(
        {
            "stage": stage,
            "progress": progress,
            "message": message,
            **kwargs,
        }
    )
    updated = JobStatusResponse(**payload)
    JOBS[job_id] = updated
    _persist_jobs_state()
    return updated


# ============================================================================
# INSTANT SONG FETCHER, AUDIO PREVIEW & SINHALA CAPTION AUTO-SYNC ENDPOINTS
# ============================================================================

@app.post("/api/fetch-song")
async def fetch_song_endpoint(
    request: Request,
    song_url: Optional[str] = Form(default=None),
    song_file: Optional[UploadFile] = File(default=None),
    song_name: str = Form(default=""),
    artist_name: str = Form(default=""),
    manual_lyrics: str = Form(default=""),
    language: str = Form(default="si"),
    audio_start_sec: float = Form(default=0.0),
    audio_max_duration_sec: float = Form(default=0.0),
):
    """
    Fetch a song from a TikTok URL, YouTube URL, uploaded audio file, or Song Title search query.
    Extracts playable M4A preview audio AND 16kHz WAV waveform, detects title/artist/duration,
    and immediately runs Sinhala Vocal-Formant + Breath-Dip Forced Alignment on `manual_lyrics`
    so the user gets frame-accurate synced captions right in the browser preview!
    """
    target_query = (song_url or "").strip()
    if not target_query and song_name.strip():
        target_query = f"{song_name.strip()} {artist_name.strip()}".strip()

    has_upload = bool(song_file and song_file.filename)
    if not target_query and not has_upload:
        raise HTTPException(
            status_code=400,
            detail="Please enter a TikTok link, YouTube link, upload an audio file, or enter a Song Title.",
        )

    song_id = uuid.uuid4().hex[:10]
    song_dir = SONGS_CACHE_DIR / song_id
    song_dir.mkdir(parents=True, exist_ok=True)

    try:
        meta = {}
        if has_upload and song_file:
            downloaded_path = await save_uploaded_file(song_file, song_dir, prefix="raw_song")
            meta = {"title": Path(song_file.filename or "Uploaded Song").stem, "artist": ""}
        else:
            downloaded_path, meta = await download_media_from_url(
                url=target_query,
                job_temp_dir=song_dir,
                prefix="raw_song",
                audio_only=True,
            )

        if await request.is_disconnected():
            shutil.rmtree(song_dir, ignore_errors=True)
            raise HTTPException(status_code=499, detail="Song fetching stopped by user.")

        raw_duration = await get_media_duration(downloaded_path)
        safe_start_sec = (
            max(0.0, min(audio_start_sec, max(0.0, raw_duration - 1.5)))
            if raw_duration > 1.5
            else 0.0
        )

        m4a_path, duration = await extract_audio_from_video(
            video_path=downloaded_path,
            job_temp_dir=song_dir,
            output_format="m4a",
            start_sec=safe_start_sec,
            max_duration_sec=audio_max_duration_sec,
        )
        wav_path, _ = await extract_audio_from_video(
            video_path=downloaded_path,
            job_temp_dir=song_dir,
            output_format="wav",
            sample_rate=16000,
            start_sec=safe_start_sec,
            max_duration_sec=audio_max_duration_sec,
        )

        if await request.is_disconnected():
            shutil.rmtree(song_dir, ignore_errors=True)
            raise HTTPException(status_code=499, detail="Song fetching stopped by user.")

        resolved_title = song_name.strip() or (meta.get("title") or "").strip()
        resolved_artist = artist_name.strip() or (meta.get("artist") or "").strip()
        alt_title = (meta.get("alt_title") or "").strip()

        # Run 3-Tier Lyrics (with Shazam song catching & vocal-anchored alignment)
        lyrics_res = await resolve_synced_lyrics(
            audio_path=wav_path,
            job_temp_dir=song_dir,
            total_duration=duration,
            song_name=resolved_title,
            artist_name=resolved_artist,
            manual_lyrics=manual_lyrics,
            language=language,
            raw_audio_path=downloaded_path,
            alt_title=alt_title,
        )

        if await request.is_disconnected():
            shutil.rmtree(song_dir, ignore_errors=True)
            raise HTTPException(status_code=499, detail="Song fetching stopped by user.")

        final_title = lyrics_res.detected_title or resolved_title or "Fetched Song"
        final_artist = lyrics_res.detected_artist or resolved_artist

        # Prune stale song cache folders when count exceeds 20 (preserve draft_* bundles)
        try:
            cached_dirs = [
                d for d in SONGS_CACHE_DIR.iterdir()
                if d.is_dir() and d.name != song_id and not d.name.startswith("draft_")
            ]
            if len(cached_dirs) > 20:
                cached_dirs.sort(key=lambda d: d.stat().st_mtime)
                for stale_dir in cached_dirs[: len(cached_dirs) - 20]:
                    shutil.rmtree(stale_dir, ignore_errors=True)
        except Exception:
            pass

        return {
            "status": "ok",
            "song_id": song_id,
            "title": final_title,
            "artist": final_artist,
            "duration": round(duration, 2),
            "raw_duration": round(raw_duration, 2),
            "audio_start_sec": round(safe_start_sec, 2),
            "audio_preview_url": f"/api/song-preview/{song_id}",
            "fetched_lyrics": lyrics_res.full_lyrics_text or "\n".join(line.text for line in lyrics_res.lines),
            "aligned_lines": [line.model_dump() for line in lyrics_res.lines],
            "lyrics_tier": lyrics_res.tier,
            "lyrics_source": lyrics_res.lyrics_source,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to fetch song for %r", target_query)
        shutil.rmtree(song_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=f"Song fetch failed: {exc}")


@app.post("/api/sync-lyrics")
async def sync_lyrics_to_cached_song_endpoint(
    cached_song_id: str = Form(...),
    manual_lyrics: str = Form(default=""),
    song_name: str = Form(default=""),
    artist_name: str = Form(default=""),
    language: str = Form(default="si"),
    start_line_index: int = Form(default=-1),
):
    """
    Re-run the Sinhala Vocal-Formant + Breath-Dip Forced Aligner whenever the user edits
    their Sinhala lyrics text or selects the starting lyric line, without re-downloading the song!
    """
    safe_id = Path(cached_song_id).name
    song_dir = SONGS_CACHE_DIR / safe_id
    wav_path = song_dir / "extracted_audio.wav"
    if not wav_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Cached song audio not found. Please click 'Fetch Song Audio' first.",
        )

    from backend.services.media_service import get_media_duration

    raw_candidates = sorted(song_dir.glob("raw_song*"))
    raw_audio_path = raw_candidates[0] if raw_candidates else wav_path

    duration = await get_media_duration(wav_path)
    lyrics_res = await resolve_synced_lyrics(
        audio_path=wav_path,
        job_temp_dir=song_dir,
        total_duration=duration,
        song_name=song_name,
        artist_name=artist_name,
        manual_lyrics=manual_lyrics,
        language=language,
        raw_audio_path=raw_audio_path,
        start_line_index=start_line_index,
        force_refresh_asr=True,
    )
    return {
        "status": "ok",
        "duration": round(duration, 2),
        "title": lyrics_res.detected_title or song_name,
        "artist": lyrics_res.detected_artist or artist_name,
        "fetched_lyrics": lyrics_res.full_lyrics_text or "\n".join(line.text for line in lyrics_res.lines),
        "aligned_lines": [line.model_dump() for line in lyrics_res.lines],
        "lrc_content": lyrics_res.raw_lrc,
        "lyrics_tier": lyrics_res.tier,
        "lyrics_source": lyrics_res.lyrics_source,
    }


@app.post("/api/trim-cached-song")
async def trim_cached_song_endpoint(
    cached_song_id: str = Form(...),
    audio_start_sec: float = Form(default=0.0),
    audio_max_duration_sec: float = Form(default=0.0),
    manual_lyrics: str = Form(default=""),
    song_name: str = Form(default=""),
    artist_name: str = Form(default=""),
    language: str = Form(default="si"),
):
    """
    Cut any custom start/duration range out of an already-downloaded cached song (e.g. a
    1.5-minute song started from 0:32) WITHOUT re-downloading the URL, then re-sync captions.
    """
    safe_id = Path(cached_song_id).name
    song_dir = SONGS_CACHE_DIR / safe_id
    if not song_dir.exists():
        raise HTTPException(
            status_code=404,
            detail="Cached song not found. Please click 'Fetch & Auto-Sync Song' first.",
        )

    raw_candidates = sorted(song_dir.glob("raw_song*"))
    raw_source = raw_candidates[0] if raw_candidates else (song_dir / "extracted_audio.m4a")
    if not raw_source.exists():
        raise HTTPException(status_code=404, detail="Cached source audio missing.")

    raw_duration = await get_media_duration(raw_source)
    safe_start_sec = (
        max(0.0, min(audio_start_sec, max(0.0, raw_duration - 1.5)))
        if raw_duration > 1.5
        else 0.0
    )
    safe_max_dur = max(0.0, audio_max_duration_sec)

    # Clear cached ASR window JSON files and vocal-isolated WAVs because the audio slice boundaries changed
    for stale_file in (*song_dir.glob("asr_windows_*.json"), song_dir / "vocal_isolated_ctc.wav", song_dir / "vocal_filtered_asr.wav"):
        try:
            stale_file.unlink(missing_ok=True)
        except Exception:
            pass

    _, duration = await extract_audio_from_video(
        video_path=raw_source,
        job_temp_dir=song_dir,
        output_format="m4a",
        start_sec=safe_start_sec,
        max_duration_sec=safe_max_dur,
    )
    wav_path, _ = await extract_audio_from_video(
        video_path=raw_source,
        job_temp_dir=song_dir,
        output_format="wav",
        sample_rate=16000,
        start_sec=safe_start_sec,
        max_duration_sec=safe_max_dur,
    )

    lyrics_res = await resolve_synced_lyrics(
        audio_path=wav_path,
        job_temp_dir=song_dir,
        total_duration=duration,
        song_name=song_name.strip(),
        artist_name=artist_name.strip(),
        manual_lyrics=manual_lyrics,
        language=language,
        raw_audio_path=raw_source,
    )

    cache_bust = uuid.uuid4().hex[:6]
    return {
        "status": "ok",
        "song_id": safe_id,
        "title": lyrics_res.detected_title or song_name,
        "artist": lyrics_res.detected_artist or artist_name,
        "duration": round(duration, 2),
        "raw_duration": round(raw_duration, 2),
        "audio_start_sec": round(safe_start_sec, 2),
        "audio_preview_url": f"/api/song-preview/{safe_id}?v={cache_bust}",
        "fetched_lyrics": lyrics_res.full_lyrics_text or "\n".join(line.text for line in lyrics_res.lines),
        "aligned_lines": [line.model_dump() for line in lyrics_res.lines],
        "lyrics_tier": lyrics_res.tier,
        "lyrics_source": lyrics_res.lyrics_source,
    }


@app.post("/api/search-sinhala-lyrics")
async def search_sinhala_lyrics_endpoint(
    query: str = Form(...),
    artist_name: str = Form(default=""),
):
    """
    Search Sinhala song lyrics by Song Title (Sinhala Unicode or Singlish/English),
    Artist, or direct LyriHub / Lyrics-LK / Smule URL across lyrihub.lk & lyrics-lk.com.
    """
    clean_q = (query or "").strip()
    if not clean_q:
        raise HTTPException(status_code=400, detail="Please enter a song title or lyrics URL.")

    best, candidates = await fetch_sri_lankan_lyrics_by_title(
        query=clean_q,
        artist_name=artist_name.strip(),
        max_candidates=5,
    )
    if not best:
        raise HTTPException(
            status_code=404,
            detail=f"No Sinhala lyrics found on LyriHub.lk / Lyrics-LK.com for '{clean_q}'.",
        )

    return {
        "status": "ok",
        "best_match": best,
        "candidates": candidates,
    }


@app.get("/api/song-preview/{song_id}")
async def serve_song_preview(song_id: str):
    """Stream the extracted M4A audio for instant playback & live caption sync in Track 2."""
    safe_id = Path(song_id).name
    m4a_file = SONGS_CACHE_DIR / safe_id / "extracted_audio.m4a"
    if not m4a_file.exists():
        raise HTTPException(status_code=404, detail="Song preview audio not found.")
    return FileResponse(
        path=str(m4a_file),
        media_type="audio/mp4",
        filename=f"song_{safe_id}.m4a",
        headers={"Cache-Control": "no-store"},
    )


_FETCH_CLIP_PROGRESS: Dict[str, Dict[str, Any]] = {}


@app.get("/api/fetch-visual-clip/progress/{progress_id}")
async def get_fetch_visual_clip_progress(progress_id: str):
    """Return live download progress (0-100% + status message) for an active video fetch."""
    safe_pid = Path(progress_id).name
    return _FETCH_CLIP_PROGRESS.get(
        safe_pid,
        {"progress": 0, "message": "Preparing download...", "done": False},
    )


@app.post("/api/fetch-visual-clip/qualities")
async def probe_visual_clip_qualities_endpoint(
    video_url: str = Form(...),
):
    """Inspect available video qualities/resolutions for a pasted TikTok/YouTube URL."""
    clean_url = (video_url or "").strip()
    if not clean_url:
        return {
            "title": "",
            "qualities": [
                {"value": "1080", "label": "1080p Full HD (Default)"},
                {"value": "best", "label": "Best Available (Original)"},
            ],
        }
    return await probe_video_qualities(clean_url)


@app.post("/api/fetch-visual-clip")
async def fetch_visual_clip_endpoint(
    request: Request,
    video_url: str = Form(...),
    progress_id: str = Form(default=""),
    quality: str = Form(default="1080"),
    include_audio: bool = Form(default=True),
    language: str = Form(default="si"),
    song_name: str = Form(default=""),
    artist_name: str = Form(default=""),
    manual_lyrics: str = Form(default=""),
):
    """
    Download a TikTok / YouTube / direct video URL into temporary cache so the user can
    add remote video clips directly into the Media & Loop studio without manual downloading.
    When `include_audio=True` (default), also extracts the video's sound track into the song
    cache, identifies/analyzes the song, and returns time-synced lyrics ready for the timeline.
    """
    clean_url = (video_url or "").strip()
    if not clean_url:
        raise HTTPException(status_code=400, detail="Please enter a TikTok or YouTube video link.")

    clip_id = uuid.uuid4().hex[:10]
    safe_pid = Path(progress_id.strip()).name if progress_id.strip() else clip_id
    clip_dir = TEMP_DIR / f"fetched_clip_{clip_id}"
    clip_dir.mkdir(parents=True, exist_ok=True)
    song_dir: Optional[Path] = None

    def _set_progress(pct: int, msg: str, done: bool = False) -> None:
        _FETCH_CLIP_PROGRESS[safe_pid] = {
            "progress": max(0, min(100, int(pct))),
            "message": msg,
            "done": done,
        }

    def _on_download_progress(pct: int, msg: str) -> None:
        if include_audio:
            mapped = min(56, max(4, int(pct * 0.56)))
            _set_progress(mapped, msg)
        else:
            _set_progress(pct, msg)

    _set_progress(
        3,
        "Starting video & sound download..." if include_audio else "Starting video download...",
    )

    try:
        from backend.services.media_service import (
            ensure_downloaded_video_quality,
            get_media_duration,
        )

        clean_q = (quality or "1080").strip()
        max_height = int(clean_q) if clean_q.isdigit() else None

        downloaded_path, meta = await download_media_from_url(
            url=clean_url,
            job_temp_dir=clip_dir,
            prefix="visual",
            audio_only=False,
            progress_cb=_on_download_progress,
            max_height=max_height,
        )
        if await request.is_disconnected():
            shutil.rmtree(clip_dir, ignore_errors=True)
            _FETCH_CLIP_PROGRESS.pop(safe_pid, None)
            raise HTTPException(status_code=499, detail="Video fetching stopped by user.")

        # Guarantee crisp 1080p H.264 MP4 when 1080p or Best is chosen (respect lower explicit resolutions)
        target_q = max_height if max_height else 1080
        downloaded_path, video_stream_info = await ensure_downloaded_video_quality(
            downloaded_path,
            target_quality=target_q,
            progress_cb=_on_download_progress,
        )
        if await request.is_disconnected():
            shutil.rmtree(clip_dir, ignore_errors=True)
            _FETCH_CLIP_PROGRESS.pop(safe_pid, None)
            raise HTTPException(status_code=499, detail="Video fetching stopped by user.")

        _set_progress(57 if include_audio else 96, "Reading downloaded video metadata...")
        duration = await get_media_duration(downloaded_path)
        if duration <= 0.2:
            shutil.rmtree(clip_dir, ignore_errors=True)
            _FETCH_CLIP_PROGRESS.pop(safe_pid, None)
            raise HTTPException(status_code=400, detail="Downloaded file has no valid video stream.")

        song_payload: Optional[Dict[str, Any]] = None
        audio_warning: Optional[str] = None

        if include_audio:
            song_id = uuid.uuid4().hex[:10]
            song_dir = SONGS_CACHE_DIR / song_id
            song_dir.mkdir(parents=True, exist_ok=True)
            try:
                _set_progress(60, "Extracting sound track from video...")
                audio_source_path = downloaded_path
                try:
                    m4a_path, song_duration = await extract_audio_from_video(
                        video_path=audio_source_path,
                        job_temp_dir=song_dir,
                        output_format="m4a",
                    )
                except Exception as first_audio_exc:
                    music_url = (meta.get("music_url") or "").strip()
                    if music_url.startswith(("http://", "https://")):
                        from backend.config import create_resilient_async_client

                        fallback_audio = song_dir / "fallback_music.mp3"
                        async with create_resilient_async_client(timeout=20.0) as client:
                            m_resp = await client.get(
                                music_url, headers={"Referer": "https://www.tiktok.com/"}
                            )
                            if m_resp.status_code == 200 and len(m_resp.content) > 1024:
                                fallback_audio.write_bytes(m_resp.content)
                                audio_source_path = fallback_audio
                                m4a_path, song_duration = await extract_audio_from_video(
                                    video_path=audio_source_path,
                                    job_temp_dir=song_dir,
                                    output_format="m4a",
                                )
                            else:
                                raise first_audio_exc
                    else:
                        raise first_audio_exc

                raw_song_path = song_dir / "raw_song.m4a"
                shutil.copy2(m4a_path, raw_song_path)

                wav_path, _ = await extract_audio_from_video(
                    video_path=audio_source_path,
                    job_temp_dir=song_dir,
                    output_format="wav",
                    sample_rate=16000,
                )

                if await request.is_disconnected():
                    shutil.rmtree(clip_dir, ignore_errors=True)
                    shutil.rmtree(song_dir, ignore_errors=True)
                    _FETCH_CLIP_PROGRESS.pop(safe_pid, None)
                    raise HTTPException(status_code=499, detail="Video fetching stopped by user.")

                _set_progress(68, "Analyzing song, detecting lyrics & syncing captions...")
                resolved_title = song_name.strip() or (meta.get("title") or "").strip()
                resolved_artist = artist_name.strip() or (meta.get("artist") or "").strip()
                alt_title = (meta.get("alt_title") or "").strip()

                lyrics_res = await resolve_synced_lyrics(
                    audio_path=wav_path,
                    job_temp_dir=song_dir,
                    total_duration=song_duration,
                    song_name=resolved_title,
                    artist_name=resolved_artist,
                    manual_lyrics=manual_lyrics,
                    language=language,
                    raw_audio_path=raw_song_path,
                    alt_title=alt_title,
                )

                if await request.is_disconnected():
                    shutil.rmtree(clip_dir, ignore_errors=True)
                    shutil.rmtree(song_dir, ignore_errors=True)
                    _FETCH_CLIP_PROGRESS.pop(safe_pid, None)
                    raise HTTPException(status_code=499, detail="Video fetching stopped by user.")

                final_title = lyrics_res.detected_title or resolved_title or "Fetched Song"
                final_artist = lyrics_res.detected_artist or resolved_artist

                # Prune stale song cache folders when count exceeds 20 (preserve draft_* bundles)
                try:
                    cached_dirs = [
                        d for d in SONGS_CACHE_DIR.iterdir()
                        if d.is_dir() and d.name != song_id and not d.name.startswith("draft_")
                    ]
                    if len(cached_dirs) > 20:
                        cached_dirs.sort(key=lambda d: d.stat().st_mtime)
                        for stale_dir in cached_dirs[: len(cached_dirs) - 20]:
                            shutil.rmtree(stale_dir, ignore_errors=True)
                except Exception:
                    pass

                song_payload = {
                    "song_id": song_id,
                    "title": final_title,
                    "artist": final_artist,
                    "duration": round(song_duration, 2),
                    "raw_duration": round(song_duration, 2),
                    "audio_start_sec": 0.0,
                    "audio_preview_url": f"/api/song-preview/{song_id}",
                    "fetched_lyrics": lyrics_res.full_lyrics_text
                    or "\n".join(line.text for line in lyrics_res.lines),
                    "aligned_lines": [line.model_dump() for line in lyrics_res.lines],
                    "lyrics_tier": lyrics_res.tier,
                    "lyrics_source": lyrics_res.lyrics_source,
                }
            except HTTPException:
                raise
            except Exception as audio_exc:
                logger.warning(
                    "Fetched video clip %s successfully, but audio/lyrics analysis failed: %s",
                    clip_id,
                    audio_exc,
                )
                audio_warning = str(audio_exc)
                if song_dir and song_dir.exists():
                    shutil.rmtree(song_dir, ignore_errors=True)
                song_dir = None

        # Prune stale fetched_clip_* folders beyond latest 10
        try:
            old_clips = [
                d for d in TEMP_DIR.iterdir()
                if d.is_dir() and d.name.startswith("fetched_clip_") and d.name != f"fetched_clip_{clip_id}"
            ]
            if len(old_clips) > 10:
                old_clips.sort(key=lambda d: d.stat().st_mtime)
                for stale in old_clips[: len(old_clips) - 10]:
                    shutil.rmtree(stale, ignore_errors=True)
        except Exception:
            pass

        vid_w = int(video_stream_info.get("width") or 0)
        vid_h = int(video_stream_info.get("height") or 0)
        vid_short = min(vid_w, vid_h) if vid_w > 0 and vid_h > 0 else 0
        res_label = f"{vid_short}p ({vid_w}×{vid_h})" if vid_short > 0 else ""

        _set_progress(
            100,
            (
                "Video, sound & synced lyrics ready! Loading into studio..."
                if song_payload
                else "Video downloaded! Loading into studio..."
            ),
            done=True,
        )
        return {
            "status": "ok",
            "clip_id": clip_id,
            "filename": downloaded_path.name,
            "title": (
                (song_payload or {}).get("title")
                or (meta.get("title") or "").strip()
                or downloaded_path.stem
            ),
            "duration": round(duration, 2),
            "video_width": vid_w,
            "video_height": vid_h,
            "video_codec": str(video_stream_info.get("codec") or ""),
            "resolution_label": res_label,
            "upscaled_to_1080p": bool(video_stream_info.get("upscaled", False)),
            "clip_url": f"/api/fetched-clip/{clip_id}",
            "song": song_payload,
            "audio_warning": audio_warning,
        }
    except HTTPException:
        raise
    except Exception as exc:
        shutil.rmtree(clip_dir, ignore_errors=True)
        if song_dir and song_dir.exists():
            shutil.rmtree(song_dir, ignore_errors=True)
        _FETCH_CLIP_PROGRESS.pop(safe_pid, None)
        raise HTTPException(status_code=400, detail=f"Video fetch failed: {exc}")


@app.get("/api/fetched-clip/{clip_id}")
async def serve_fetched_visual_clip(clip_id: str):
    """Serve a downloaded remote video clip so the frontend can load it as a studio File."""
    safe_id = Path(clip_id).name
    clip_dir = TEMP_DIR / f"fetched_clip_{safe_id}"
    if not clip_dir.is_dir():
        raise HTTPException(status_code=404, detail="Fetched video clip not found.")
    candidates = [p for p in sorted(clip_dir.iterdir()) if p.is_file() and p.name.startswith("visual")]
    if not candidates:
        raise HTTPException(status_code=404, detail="Fetched video clip file missing.")
    clip_path = candidates[0]
    ext = clip_path.suffix.lower()
    media_type = "video/webm" if ext == ".webm" else "video/quicktime" if ext == ".mov" else "video/mp4"
    return FileResponse(
        path=str(clip_path),
        media_type=media_type,
        filename=clip_path.name,
        headers={"Cache-Control": "no-store"},
    )


# ============================================================================
# SINHALA & CUSTOM FONT MANAGER ENDPOINTS
# ============================================================================

@app.get("/api/fonts")
async def get_fonts_endpoint():
    return list_available_fonts()


@app.post("/api/fonts/upload")
async def upload_font_endpoint(font_file: UploadFile = File(...)):
    try:
        saved_font = await save_uploaded_font(font_file)
        return {"status": "ok", "font": saved_font, "all_fonts": list_available_fonts()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/fonts/download")
async def download_font_endpoint(
    catalog_id: Optional[str] = Form(default=None),
    font_url: Optional[str] = Form(default=None),
):
    try:
        downloaded = await download_font_from_internet(font_url=font_url, catalog_id=catalog_id)
        return {"status": "ok", "font": downloaded, "all_fonts": list_available_fonts()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/fonts/{font_identifier}")
async def delete_font_endpoint(font_identifier: str):
    try:
        deleted_files = await asyncio.to_thread(delete_custom_font, font_identifier)
        return {
            "status": "ok",
            "deleted": deleted_files,
            "all_fonts": list_available_fonts(),
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/fonts/file/{filename}")
async def serve_font_file(filename: str):
    safe_path = (FONTS_DIR / Path(filename).name).resolve()
    if not safe_path.exists() or safe_path.parent != FONTS_DIR.resolve():
        raise HTTPException(status_code=404, detail="Font file not found.")
    media_type = "font/otf" if safe_path.suffix.lower() == ".otf" else "font/ttf"
    return FileResponse(path=str(safe_path), media_type=media_type, filename=safe_path.name)


@app.get("/api/fonts/system/{slug}")
async def serve_system_font_file(slug: str):
    ttf_bytes = await asyncio.to_thread(extract_system_font_ttf, Path(slug).name)
    if not ttf_bytes:
        raise HTTPException(status_code=404, detail="System font not found.")
    return Response(
        content=ttf_bytes,
        media_type="font/ttf",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/api/fonts/render-preview")
async def render_font_preview_endpoint(
    font_family: str = "Sinhala Sangam MN",
    sample_text: str = "මගේ අභියස ලෝකයක් තියා",
    font_size: int = 44,
    font_thickness: float = 0.0,
    font_brightness: float = 1.0,
    primary_color_hex: str = "#FFFFFF",
    outline_width: float = 1.8,
    shadow_depth: float = 2.8,
    bold_text: bool = True,
    italic_text: bool = False,
):
    """
    Renders a real 1-frame FFmpeg + libass + HarfBuzz PNG preview of the selected Sinhala/custom font.
    """
    try:
        png_bytes = await asyncio.to_thread(
            render_ffmpeg_font_preview_png,
            font_family=font_family,
            sample_text=sample_text,
            font_size=font_size,
            font_thickness=font_thickness,
            font_brightness=font_brightness,
            primary_color_hex=primary_color_hex,
            outline_width=outline_width,
            shadow_depth=shadow_depth,
            bold_text=bold_text,
            italic_text=italic_text,
        )
        return Response(content=png_bytes, media_type="image/png")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ============================================================================
# VIDEO EDITOR & LYRICS PIPELINE
# ============================================================================

async def execute_video_pipeline(
    job_id: str,
    job_temp_dir: Path,
    visual_clip_paths: List[Path],
    visual_url: Optional[str],
    song_url: Optional[str],
    cached_song_id: Optional[str],
    uploaded_song_path: Optional[Path],
    song_name: str,
    artist_name: str,
    manual_lyrics: str,
    custom_lines_json: str,
    language: str,
    edit_config: VideoEditConfig,
    is_draft: bool = False,
    source_draft_filename: str = "",
    dual_top_photo_path: Optional[Path] = None,
    dual_bottom_photo_path: Optional[Path] = None,
) -> JobStatusResponse:
    try:
        _update_job(
            job_id,
            stage=JobStage.EXTRACTING_MEDIA,
            progress=12,
            message="Step A: Preparing song audio & normalizing AI animated clips...",
        )

        inferred_title = song_name.strip()
        inferred_artist = artist_name.strip()
        inferred_alt_title = ""

        song_source_path: Optional[Path] = None
        if cached_song_id:
            cached_m4a = SONGS_CACHE_DIR / Path(cached_song_id).name / "extracted_audio.m4a"
            if cached_m4a.exists():
                song_source_path = cached_m4a

        if song_source_path is None and uploaded_song_path and uploaded_song_path.exists():
            song_source_path = uploaded_song_path
        elif song_source_path is None and song_url and song_url.strip():
            song_source_path, meta = await download_media_from_url(
                url=song_url.strip(),
                job_temp_dir=job_temp_dir,
                prefix="song_source",
                audio_only=True,
            )
            if not inferred_title and meta.get("title"):
                inferred_title = meta["title"]
            if not inferred_artist and meta.get("artist"):
                inferred_artist = meta["artist"]
            if meta.get("alt_title"):
                inferred_alt_title = meta["alt_title"]
        elif song_source_path is None and inferred_title:
            query = f"{inferred_title} {inferred_artist}".strip()
            song_source_path, _ = await download_media_from_url(
                url=query,
                job_temp_dir=job_temp_dir,
                prefix="song_search_source",
                audio_only=True,
            )

        resolved_visual_clips: List[Path] = list(visual_clip_paths)
        if not resolved_visual_clips and visual_url and visual_url.strip():
            dl_visual, v_meta = await download_media_from_url(
                url=visual_url.strip(),
                job_temp_dir=job_temp_dir,
                prefix="visual_source",
                audio_only=False,
            )
            resolved_visual_clips.append(dl_visual)
            if not inferred_title and v_meta.get("title"):
                inferred_title = v_meta["title"]
            if not inferred_alt_title and v_meta.get("alt_title"):
                inferred_alt_title = v_meta["alt_title"]

        if not resolved_visual_clips and song_url and song_url.strip():
            dl_video, _ = await download_media_from_url(
                url=song_url.strip(),
                job_temp_dir=job_temp_dir,
                prefix="fallback_visual",
                audio_only=False,
            )
            resolved_visual_clips.append(dl_video)

        if not resolved_visual_clips:
            raise ValueError("Please upload at least one AI animated video clip (or provide a video URL).")

        if song_source_path is None:
            song_source_path = resolved_visual_clips[0]

        # Avoid double-trimming if using already-trimmed cached song audio
        trim_start = 0.0 if cached_song_id else edit_config.audio_start_sec
        trim_max = 0.0 if cached_song_id else edit_config.audio_max_duration_sec

        wav_audio_path, total_duration = await extract_audio_from_video(
            video_path=song_source_path,
            job_temp_dir=job_temp_dir,
            output_format="wav",
            sample_rate=16000,
            start_sec=trim_start,
            max_duration_sec=trim_max,
        )
        master_audio_path, _ = await extract_audio_from_video(
            video_path=song_source_path,
            job_temp_dir=job_temp_dir,
            output_format="m4a",
            start_sec=trim_start,
            max_duration_sec=trim_max,
        )

        # STEP B: 3-Tier Lyrics & Timing Engine (or Custom Synced Timeline Edits)
        lyrics_result: Optional[LyricsResult] = None
        if custom_lines_json and custom_lines_json.strip():
            try:
                raw_list = json.loads(custom_lines_json)
                parsed_custom = [LyricLine(**item) for item in raw_list if item.get("text", "").strip()]
                # Guard against stale custom_lines_json only if manual_lyrics was completely replaced
                # with different lyrics text (mid-song slices & line edits stay valid!).
                clean_manual_lines = [
                    l.strip()
                    for l in manual_lyrics.splitlines()
                    if l.strip() and not (l.strip().startswith("[") and l.strip().endswith("]"))
                ]
                custom_texts = [c.text.strip() for c in parsed_custom]
                manual_set = set(clean_manual_lines)
                overlap_count = sum(1 for t in custom_texts if t in manual_set)
                is_stale = (
                    bool(clean_manual_lines)
                    and len(clean_manual_lines) >= 3
                    and len(custom_texts) >= 2
                    and overlap_count == 0
                )
                if parsed_custom and not is_stale:
                    lyrics_result = LyricsResult(
                        tier=LyricsSourceTier.TIER_3_ALIGNMENT,
                        lines=parsed_custom,
                        raw_lrc=lines_to_lrc(parsed_custom),
                    )
                elif is_stale:
                    logger.info(
                        "Ignoring stale custom_lines_json (%d lines) because manual_lyrics changed (%d lines).",
                        len(custom_texts),
                        len(clean_manual_lines),
                    )
            except Exception as exc:
                logger.warning("Could not parse custom_lines_json, falling back to engine: %s", exc)

        if lyrics_result is None:
            if manual_lyrics.strip():
                _update_job(
                    job_id,
                    stage=JobStage.ALIGNING_AUDIO,
                    progress=38,
                    message="Step B (Tier 3): Syncing Sinhala captions to vocal phrases & breath dips...",
                    song_duration=total_duration,
                )
            else:
                _update_job(
                    job_id,
                    stage=JobStage.FETCHING_LYRICS,
                    progress=35,
                    message=f"Step B: Searching synced lyrics (LRCLIB -> Spotify -> AI Alignment) for '{inferred_title or 'Song'}'...",
                    song_duration=total_duration,
                )

            lyrics_result = await resolve_synced_lyrics(
                audio_path=wav_audio_path,
                job_temp_dir=job_temp_dir,
                total_duration=total_duration,
                song_name=inferred_title,
                artist_name=inferred_artist,
                manual_lyrics=manual_lyrics,
                language=language,
                raw_audio_path=song_source_path,
                alt_title=inferred_alt_title,
            )

        # LINKED A/V CUTS: When audio is linked to the main video clip (e.g. fetched from a link
        # with sound), slice master audio & remap synced lyrics to match the exact kept video cuts
        # so the exported MP4 matches the user's cut duration (e.g. 0:58 instead of full 2:55)!
        effective_ass_config = edit_config
        if edit_config.link_audio_to_video_cuts and len(resolved_visual_clips) == 1:
            clip_dur_for_link = await get_media_duration(resolved_visual_clips[0])
            kept_segs = parse_kept_video_segments(
                edit_config=edit_config,
                source_duration=min(clip_dur_for_link, total_duration)
                if clip_dur_for_link > 0 and total_duration > 0
                else max(clip_dur_for_link, total_duration),
            )
            if kept_segs:
                raw_kept_sum = sum(e - s for s, e in kept_segs)
                is_actually_cut = (
                    len(kept_segs) > 1
                    or kept_segs[0][0] > 0.05
                    or raw_kept_sum < total_duration - 0.15
                )
                if is_actually_cut:
                    logger.info(
                        "Linked A/V cuts active: slicing audio & remapping lyrics to %d segment(s) (%.2fs kept, speed=%.2fx)",
                        len(kept_segs),
                        raw_kept_sum,
                        edit_config.clip_speed,
                    )
                    linked_audio_path = job_temp_dir / "linked_cut_audio.m4a"
                    master_audio_path, total_duration = await slice_audio_by_segments(
                        audio_path=master_audio_path,
                        segments=kept_segs,
                        output_path=linked_audio_path,
                        clip_speed=edit_config.clip_speed,
                    )
                    remapped_lines = remap_lyrics_to_segments(
                        lines=lyrics_result.lines,
                        segments=kept_segs,
                        clip_speed=edit_config.clip_speed,
                        lyrics_offset_sec=edit_config.lyrics_offset_sec,
                    )
                    lyrics_result = LyricsResult(
                        tier=lyrics_result.tier,
                        lines=remapped_lines,
                        raw_lrc=lines_to_lrc(remapped_lines),
                        full_lyrics_text=lyrics_result.full_lyrics_text,
                        detected_title=lyrics_result.detected_title,
                        detected_artist=lyrics_result.detected_artist,
                        lyrics_source=lyrics_result.lyrics_source,
                    )
                    effective_ass_config = edit_config.model_copy(
                        update={"lyrics_offset_sec": 0.0}
                    )

        # STEP C: Subtitle Generation with Custom Font & Per-Word Onset Timings (.ass)
        _update_job(
            job_id,
            stage=JobStage.GENERATING_SUBTITLES,
            progress=65,
            message=(
                f"Step C: Building .ass subtitles"
                f"{f' for {lyrics_result.detected_title}' if lyrics_result.detected_title else ''}"
                f" ({lyrics_result.lyrics_source or lyrics_result.tier.value}, {len(lyrics_result.lines)} lines)..."
            ),
            lyrics_tier=lyrics_result.tier,
            detected_title=lyrics_result.detected_title,
            detected_artist=lyrics_result.detected_artist,
            lyrics_source=lyrics_result.lyrics_source,
            lrc_content=lyrics_result.raw_lrc,
            lyrics_preview=lyrics_result.lines,
            song_duration=total_duration,
        )

        ass_path = job_temp_dir / "subtitles.ass"
        await asyncio.to_thread(
            generate_ass_subtitles,
            lines=lyrics_result.lines,
            output_ass_path=ass_path,
            preset=effective_ass_config.style_preset,
            frame_layout=effective_ass_config.frame_layout,
            watermark_text=effective_ass_config.watermark_text,
            total_duration=total_duration,
            play_res_x=1080,
            play_res_y=1920,
            edit_config=effective_ass_config,
        )

        # STEP D: Aesthetic Video Editing & Rendering (FFmpeg)
        _update_job(
            job_id,
            stage=JobStage.RENDERING_VIDEO,
            progress=82,
            message=(
                "Step D: Rendering Draft 9:16 video to draft folder..."
                if is_draft
                else "Step D: Rendering 9:16 card, custom Sinhala font, color grade, boomerang loop & audio..."
            ),
        )

        render_target_path = (
            job_temp_dir / f"draft_video_{job_id}.mp4"
            if is_draft
            else OUTPUT_DIR / f"lyrics_video_{job_id}.mp4"
        )
        await render_aesthetic_lyrics_video(
            visual_clips=resolved_visual_clips,
            song_audio_path=master_audio_path,
            ass_subtitle_path=ass_path,
            output_video_path=render_target_path,
            job_temp_dir=job_temp_dir,
            target_duration=total_duration,
            edit_config=edit_config,
            dual_top_photo_path=dual_top_photo_path,
            dual_bottom_photo_path=dual_bottom_photo_path,
        )

        effective_export_title = (
            song_name.strip()
            or (lyrics_result.detected_title if lyrics_result and lyrics_result.detected_title else "")
            or inferred_title
        )

        if is_draft:
            draft_saved = _save_render_to_dir(
                render_target_path,
                DRAFTS_EXPORT_DIR,
                effective_export_title,
                job_id,
                move=True,
            )
            if not draft_saved:
                raise RuntimeError(f"Could not save draft video into '{DRAFTS_EXPORT_DIR}'.")

            _save_draft_project_bundle(
                job_id=job_id,
                draft_mp4_path=draft_saved,
                visual_clips=resolved_visual_clips,
                master_audio_path=master_audio_path,
                wav_audio_path=wav_audio_path,
                song_source_path=song_source_path,
                cached_song_id=cached_song_id,
                song_url=song_url,
                song_name=effective_export_title,
                artist_name=artist_name or (lyrics_result.detected_artist if lyrics_result else "") or inferred_artist,
                language=language,
                manual_lyrics=(
                    lyrics_result.full_lyrics_text
                    if (lyrics_result and lyrics_result.full_lyrics_text)
                    else manual_lyrics
                ),
                lyrics_result=lyrics_result,
                total_duration=total_duration,
                edit_config=edit_config,
            )
            if (
                source_draft_filename
                and source_draft_filename.strip()
                and Path(source_draft_filename).name != draft_saved.name
            ):
                _delete_draft_file_if_exists(source_draft_filename)

            done_msg = f"Draft video & project settings saved to Downloads/{DOWNLOADS_EXPORT_DIR.name}/draft/{draft_saved.name}"
            return _update_job(
                job_id,
                stage=JobStage.COMPLETED,
                progress=100,
                message=done_msg,
                is_draft=True,
                output_filename=draft_saved.name,
                video_url=f"/api/rendered-videos/file/draft/{quote(draft_saved.name)}",
            )

        downloads_copy = _copy_render_to_downloads(render_target_path, effective_export_title, job_id)
        removed_draft_name: Optional[str] = None
        if source_draft_filename and source_draft_filename.strip():
            removed_draft_name = _delete_draft_file_if_exists(source_draft_filename)

        done_msg = (
            f"TikTok video rendered & saved to Downloads/{DOWNLOADS_EXPORT_DIR.name}/{downloads_copy.name}"
            if downloads_copy
            else "TikTok aesthetic lyrics video rendered with synced Sinhala captions!"
        )
        if removed_draft_name:
            done_msg += " (Draft removed from draft folder)"

        return _update_job(
            job_id,
            stage=JobStage.COMPLETED,
            progress=100,
            message=done_msg,
            is_draft=False,
            output_filename=downloads_copy.name if downloads_copy else render_target_path.name,
            promoted_from_draft=removed_draft_name,
            video_url=f"/api/download/{job_id}",
        )

    except Exception as exc:
        logger.exception("Pipeline failed for job %s", job_id)
        return _update_job(
            job_id,
            stage=JobStage.FAILED,
            progress=100,
            message="Failed to process video.",
            error=str(exc),
        )
    finally:
        cleanup_temp_directory(job_temp_dir)


@app.post("/process-video", response_model=JobStatusResponse)
@app.post("/api/process-video", response_model=JobStatusResponse)
async def process_video_endpoint(
    background_tasks: BackgroundTasks,
    visual_files: Optional[List[UploadFile]] = File(default=None),
    video_file: Optional[UploadFile] = File(default=None),
    visual_url: Optional[str] = Form(default=None),
    song_url: Optional[str] = Form(default=None),
    video_url: Optional[str] = Form(default=None),
    cached_song_id: Optional[str] = Form(default=None),
    song_file: Optional[UploadFile] = File(default=None),
    song_name: str = Form(default=""),
    artist_name: str = Form(default=""),
    manual_lyrics: str = Form(default=""),
    custom_lines_json: str = Form(default=""),
    language: str = Form(default="si"),
    style_preset: StylePreset = Form(default=StylePreset.RW_AESTHETIC_SINHALA),
    lyric_transition: LyricTransition = Form(default=LyricTransition.AUTO),
    lyric_animation_speed: float = Form(default=1.0),
    frame_layout: FrameLayout = Form(default=FrameLayout.ROUNDED_SQUARE_CARD),
    color_grade: ColorGradePreset = Form(default=ColorGradePreset.GOLDEN_SUNSET),
    font_family: str = Form(default="Sinhala Sangam MN"),
    font_size: int = Form(default=40),
    font_thickness: float = Form(default=0.0),
    font_brightness: float = Form(default=1.0),
    primary_color_hex: str = Form(default="#FFFFFF"),
    outline_width: float = Form(default=1.8),
    shadow_depth: float = Form(default=2.8),
    text_pos_y_percent: int = Form(default=50),
    bold_text: bool = Form(default=True),
    italic_text: bool = Form(default=False),
    lyrics_offset_sec: float = Form(default=0.0),
    clip_trim_start: float = Form(default=0.0),
    clip_trim_end: float = Form(default=0.0),
    clip_segments_json: str = Form(default=""),
    link_audio_to_video_cuts: bool = Form(default=False),
    loop_mode: LoopMode = Form(default=LoopMode.CROSSFADE),
    video_zoom: float = Form(default=1.0),
    video_pos_x_percent: float = Form(default=50.0),
    video_pos_y_percent: float = Form(default=50.0),
    mirror_flip: bool = Form(default=False),
    brightness: float = Form(default=-0.3),
    contrast: float = Form(default=1.0),
    saturation: float = Form(default=1.0),
    vignette: bool = Form(default=False),
    blur_transition_interval: float = Form(default=0.0),
    clip_speed: float = Form(default=1.0),
    corner_radius: int = Form(default=48),
    watermark_text: str = Form(default="The_Black Hart 🖤"),
    watermark_size: int = Form(default=15),
    watermark_pos_x_percent: int = Form(default=50),
    watermark_pos_y_percent: int = Form(default=98),
    audio_start_sec: float = Form(default=0.0),
    audio_max_duration_sec: float = Form(default=0.0),
    fade_in_out: bool = Form(default=True),
    audio_fade: bool = Form(default=True),
    dual_top_photo: Optional[UploadFile] = File(default=None),
    dual_bottom_photo: Optional[UploadFile] = File(default=None),
    dual_overlay_mask_id: str = Form(default="classic_torn_paper"),
    dual_top_scale: float = Form(default=1.0),
    dual_top_offset_x: float = Form(default=0.0),
    dual_top_offset_y: float = Form(default=0.0),
    dual_bottom_scale: float = Form(default=1.0),
    dual_bottom_offset_x: float = Form(default=0.0),
    dual_bottom_offset_y: float = Form(default=0.0),
    dual_edge_shadow: bool = Form(default=True),
    dual_edge_border_px: int = Form(default=0),
    dual_edge_border_color: str = Form(default="#f8fafc"),
    dual_top_brightness: float = Form(default=0.0),
    dual_bottom_brightness: float = Form(default=0.0),
    dual_top_filter: str = Form(default="original"),
    dual_bottom_filter: str = Form(default="original"),
    is_draft: bool = Form(default=False),
    source_draft_filename: str = Form(default=""),
    async_mode: bool = Form(default=True),
):
    effective_song_url = (song_url or video_url or "").strip() or None
    effective_visual_url = (visual_url or "").strip() or None

    has_visual_uploads = bool(visual_files and any(f.filename for f in visual_files)) or bool(
        video_file and video_file.filename
    )

    if not has_visual_uploads and not effective_visual_url and not effective_song_url:
        raise HTTPException(
            status_code=400,
            detail="Please upload your AI animated video clip(s) and provide a TikTok/YouTube song link.",
        )

    job_id = uuid.uuid4().hex[:12]
    job_temp_dir = TEMP_DIR / job_id
    job_temp_dir.mkdir(parents=True, exist_ok=True)

    saved_visual_clips: List[Path] = []
    if visual_files:
        saved_visual_clips.extend(await save_uploaded_visual_clips(visual_files, job_temp_dir))
    if video_file and video_file.filename:
        saved_visual_clips.append(
            await save_uploaded_file(video_file, job_temp_dir, prefix="single_visual")
        )

    saved_song_path: Optional[Path] = None
    if song_file and song_file.filename:
        saved_song_path = await save_uploaded_file(song_file, job_temp_dir, prefix="uploaded_song")

    saved_dual_top_path: Optional[Path] = None
    if dual_top_photo and dual_top_photo.filename:
        saved_dual_top_path = await save_uploaded_file(
            dual_top_photo, job_temp_dir, prefix="dual_top_photo"
        )

    saved_dual_bottom_path: Optional[Path] = None
    if dual_bottom_photo and dual_bottom_photo.filename:
        saved_dual_bottom_path = await save_uploaded_file(
            dual_bottom_photo, job_temp_dir, prefix="dual_bottom_photo"
        )

    edit_config = VideoEditConfig(
        frame_layout=frame_layout,
        color_grade=color_grade,
        style_preset=style_preset,
        lyric_transition=lyric_transition,
        lyric_animation_speed=lyric_animation_speed,
        font_family=font_family,
        font_size=font_size,
        font_thickness=font_thickness,
        font_brightness=font_brightness,
        primary_color_hex=primary_color_hex,
        outline_width=outline_width,
        shadow_depth=shadow_depth,
        text_pos_y_percent=text_pos_y_percent,
        bold_text=bold_text,
        italic_text=italic_text,
        lyrics_offset_sec=lyrics_offset_sec,
        clip_trim_start=clip_trim_start,
        clip_trim_end=clip_trim_end,
        clip_segments_json=clip_segments_json,
        link_audio_to_video_cuts=link_audio_to_video_cuts,
        loop_mode=loop_mode,
        video_zoom=video_zoom,
        video_pos_x_percent=video_pos_x_percent,
        video_pos_y_percent=video_pos_y_percent,
        mirror_flip=mirror_flip,
        brightness=brightness,
        contrast=contrast,
        saturation=saturation,
        vignette=vignette,
        blur_transition_interval=blur_transition_interval,
        clip_speed=clip_speed,
        corner_radius=corner_radius,
        watermark_text=watermark_text,
        watermark_size=watermark_size,
        watermark_pos_x_percent=watermark_pos_x_percent,
        watermark_pos_y_percent=watermark_pos_y_percent,
        audio_start_sec=audio_start_sec,
        audio_max_duration_sec=audio_max_duration_sec,
        fade_in_out=fade_in_out,
        audio_fade=audio_fade,
        dual_overlay_mask_id=dual_overlay_mask_id,
        dual_top_scale=dual_top_scale,
        dual_top_offset_x=dual_top_offset_x,
        dual_top_offset_y=dual_top_offset_y,
        dual_bottom_scale=dual_bottom_scale,
        dual_bottom_offset_x=dual_bottom_offset_x,
        dual_bottom_offset_y=dual_bottom_offset_y,
        dual_edge_shadow=dual_edge_shadow,
        dual_edge_border_px=dual_edge_border_px,
        dual_edge_border_color=dual_edge_border_color,
        dual_top_brightness=dual_top_brightness,
        dual_bottom_brightness=dual_bottom_brightness,
        dual_top_filter=dual_top_filter,
        dual_bottom_filter=dual_bottom_filter,
    )

    initial_status = _update_job(
        job_id,
        stage=JobStage.QUEUED,
        progress=5,
        message=(
            "Draft job initialized and queued in the Video Editor pipeline..."
            if is_draft
            else "Job initialized and queued in the Video Editor pipeline..."
        ),
        is_draft=is_draft,
    )

    if async_mode:
        background_tasks.add_task(
            execute_video_pipeline,
            job_id=job_id,
            job_temp_dir=job_temp_dir,
            visual_clip_paths=saved_visual_clips,
            visual_url=effective_visual_url,
            song_url=effective_song_url,
            cached_song_id=cached_song_id,
            uploaded_song_path=saved_song_path,
            song_name=song_name,
            artist_name=artist_name,
            manual_lyrics=manual_lyrics,
            custom_lines_json=custom_lines_json,
            language=language,
            edit_config=edit_config,
            is_draft=is_draft,
            source_draft_filename=source_draft_filename,
            dual_top_photo_path=saved_dual_top_path,
            dual_bottom_photo_path=saved_dual_bottom_path,
        )
        return initial_status

    return await execute_video_pipeline(
        job_id=job_id,
        job_temp_dir=job_temp_dir,
        visual_clip_paths=saved_visual_clips,
        visual_url=effective_visual_url,
        song_url=effective_song_url,
        cached_song_id=cached_song_id,
        uploaded_song_path=saved_song_path,
        song_name=song_name,
        artist_name=artist_name,
        manual_lyrics=manual_lyrics,
        custom_lines_json=custom_lines_json,
        language=language,
        edit_config=edit_config,
        is_draft=is_draft,
        source_draft_filename=source_draft_filename,
        dual_top_photo_path=saved_dual_top_path,
        dual_bottom_photo_path=saved_dual_bottom_path,
    )


@app.get("/status/{job_id}", response_model=JobStatusResponse)
@app.get("/api/status/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str):
    job = JOBS.get(job_id)
    if job:
        return job

    safe_job_id = Path(job_id).name
    # Check if the video already finished rendering on disk before restart
    if DRAFTS_EXPORT_DIR.exists():
        draft_matches = sorted(DRAFTS_EXPORT_DIR.glob(f"*({safe_job_id})*.mp4"))
        if draft_matches:
            found = draft_matches[0]
            return _update_job(
                safe_job_id,
                stage=JobStage.COMPLETED,
                progress=100,
                message=f"Draft video saved to Downloads/{DOWNLOADS_EXPORT_DIR.name}/draft/{found.name}",
                is_draft=True,
                output_filename=found.name,
                video_url=f"/api/rendered-videos/file/draft/{quote(found.name)}",
            )

    if DOWNLOADS_EXPORT_DIR.exists():
        dl_matches = sorted(DOWNLOADS_EXPORT_DIR.glob(f"*({safe_job_id})*.mp4"))
        if dl_matches:
            found = dl_matches[0]
            return _update_job(
                safe_job_id,
                stage=JobStage.COMPLETED,
                progress=100,
                message=f"TikTok video rendered & saved to Downloads/{DOWNLOADS_EXPORT_DIR.name}/{found.name}",
                is_draft=False,
                output_filename=found.name,
                video_url=f"/api/download/{safe_job_id}",
            )

    output_file = OUTPUT_DIR / f"lyrics_video_{safe_job_id}.mp4"
    if output_file.exists():
        return _update_job(
            safe_job_id,
            stage=JobStage.COMPLETED,
            progress=100,
            message="TikTok aesthetic lyrics video rendered!",
            is_draft=False,
            output_filename=output_file.name,
            video_url=f"/api/download/{safe_job_id}",
        )

    # Return a terminal FAILED status instead of 404 so active frontend pollers stop immediately
    return _update_job(
        safe_job_id,
        stage=JobStage.FAILED,
        progress=100,
        message="Server reloaded while job was running.",
        error="Backend server restarted while job was running. Please click Render again.",
    )


@app.get("/download/{job_id}")
@app.get("/api/download/{job_id}")
async def download_rendered_video(job_id: str, download: int = 0):
    safe_job_id = Path(job_id).name
    output_file = OUTPUT_DIR / f"lyrics_video_{safe_job_id}.mp4"
    if not output_file.exists() and DOWNLOADS_EXPORT_DIR.exists():
        # Fallback if moved or only present in Downloads folder
        matches = sorted(DOWNLOADS_EXPORT_DIR.glob(f"*({safe_job_id})*.mp4"))
        if matches:
            output_file = matches[0]
    if not output_file.exists() and DRAFTS_EXPORT_DIR.exists():
        draft_matches = sorted(DRAFTS_EXPORT_DIR.glob(f"*({safe_job_id})*.mp4"))
        if draft_matches:
            output_file = draft_matches[0]
    if not output_file.exists():
        raise HTTPException(status_code=404, detail="Rendered video file not found.")
    if download:
        return FileResponse(
            path=str(output_file),
            media_type="video/mp4",
            filename=f"tiktok_aesthetic_lyrics_{safe_job_id}.mp4",
        )
    return FileResponse(
        path=str(output_file),
        media_type="video/mp4",
        headers={"Accept-Ranges": "bytes", "Cache-Control": "no-cache"},
    )


def _build_export_filename(song_name: str, job_id: str) -> str:
    raw_title = (song_name or "").strip()
    safe_title = re.sub(r'[\\/:*?"<>|]+', "", raw_title).strip()
    safe_title = re.sub(r"\s+", " ", safe_title)[:60].strip()
    return f"{safe_title} ({job_id}).mp4" if safe_title else f"tiktok_lyrics_{job_id}.mp4"


def _save_render_to_dir(
    src_path: Path,
    target_dir: Path,
    song_name: str,
    job_id: str,
    move: bool = False,
) -> Optional[Path]:
    """Save or move a finished render into `target_dir` with a clean filename."""
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        dest_name = _build_export_filename(song_name, job_id)
        dest_path = target_dir / dest_name
        if move:
            shutil.move(str(src_path), str(dest_path))
        else:
            shutil.copy2(src_path, dest_path)
        logger.info("Saved rendered MP4 to %s", dest_path)
        return dest_path
    except Exception as exc:
        logger.warning("Could not save rendered video to '%s': %s", target_dir, exc)
        return None


def _copy_render_to_downloads(src_path: Path, song_name: str, job_id: str) -> Optional[Path]:
    """Copy a finished render into `~/Downloads/Titok video meker` with a clean filename."""
    return _save_render_to_dir(src_path, DOWNLOADS_EXPORT_DIR, song_name, job_id, move=False)


def _get_draft_projects_root() -> Path:
    return (DRAFTS_EXPORT_DIR / ".draft_projects").resolve()


def _save_draft_project_bundle(
    job_id: str,
    draft_mp4_path: Path,
    visual_clips: List[Path],
    master_audio_path: Path,
    wav_audio_path: Path,
    song_source_path: Optional[Path],
    cached_song_id: Optional[str],
    song_url: Optional[str],
    song_name: str,
    artist_name: str,
    language: str,
    manual_lyrics: str,
    lyrics_result: LyricsResult,
    total_duration: float,
    edit_config: VideoEditConfig,
) -> None:
    """
    Save all visual clips, song audio cache, synced lyrics timeline, and `VideoEditConfig`
    settings alongside a Draft MP4 so the user can load the draft back into the editor,
    re-edit any setting/lyrics/clips, and render to final!
    """
    try:
        proj_dir = _get_draft_projects_root() / job_id
        proj_dir.mkdir(parents=True, exist_ok=True)

        saved_clip_names: List[str] = []
        for idx, clip_p in enumerate(visual_clips):
            if clip_p and clip_p.exists():
                ext = clip_p.suffix or ".mp4"
                dest_clip = proj_dir / f"visual_clip_{idx:02d}{ext}"
                shutil.copy2(clip_p, dest_clip)
                saved_clip_names.append(dest_clip.name)

        # Always store a dedicated durable audio copy in SONGS_CACHE_DIR / draft_<job_id>
        # AND inside proj_dir so pruning can never break a saved Draft re-edit.
        effective_song_id = f"draft_{job_id}"
        song_cache_dir = SONGS_CACHE_DIR / effective_song_id
        song_cache_dir.mkdir(parents=True, exist_ok=True)
        raw_src = song_source_path
        if cached_song_id and cached_song_id.strip():
            prev_cache = SONGS_CACHE_DIR / Path(cached_song_id).name
            raw_cands = sorted(prev_cache.glob("raw_song*")) if prev_cache.is_dir() else []
            if raw_cands:
                raw_src = raw_cands[0]
        if master_audio_path and master_audio_path.exists():
            shutil.copy2(master_audio_path, song_cache_dir / "extracted_audio.m4a")
            shutil.copy2(master_audio_path, proj_dir / "extracted_audio.m4a")
        if wav_audio_path and wav_audio_path.exists():
            shutil.copy2(wav_audio_path, song_cache_dir / "extracted_audio.wav")
        if raw_src and raw_src.exists():
            raw_name = f"raw_song{raw_src.suffix or '.mp3'}"
            shutil.copy2(raw_src, song_cache_dir / raw_name)
            shutil.copy2(raw_src, proj_dir / raw_name)

        project_payload = {
            "job_id": job_id,
            "draft_filename": draft_mp4_path.name,
            "song_name": song_name,
            "artist_name": artist_name,
            "song_url": song_url or "",
            "cached_song_id": effective_song_id,
            "audio_preview_url": f"/api/song-preview/{effective_song_id}",
            "duration": round(total_duration, 2),
            "language": language,
            "manual_lyrics": manual_lyrics or "\n".join(line.text for line in lyrics_result.lines),
            "aligned_lines": [line.model_dump(mode="json") for line in lyrics_result.lines],
            "lyrics_source": lyrics_result.lyrics_source or "",
            "edit_config": edit_config.model_dump(mode="json"),
            "visual_clip_files": saved_clip_names,
        }
        (proj_dir / "project.json").write_text(
            json.dumps(project_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("Saved draft project bundle for '%s' in %s", draft_mp4_path.name, proj_dir)
    except Exception as exc:
        logger.warning("Failed to save draft project bundle for %s: %s", job_id, exc)


def _delete_draft_project_bundle(draft_filename: str) -> None:
    try:
        jid = _extract_job_id_from_filename(draft_filename)
        if not jid:
            return
        proj_dir = (_get_draft_projects_root() / jid).resolve()
        if proj_dir.parent == _get_draft_projects_root() and proj_dir.is_dir():
            shutil.rmtree(proj_dir, ignore_errors=True)
            logger.info("Removed draft project bundle: %s", proj_dir)
        draft_song_dir = (SONGS_CACHE_DIR / f"draft_{jid}").resolve()
        if draft_song_dir.parent == SONGS_CACHE_DIR.resolve() and draft_song_dir.is_dir():
            shutil.rmtree(draft_song_dir, ignore_errors=True)
    except Exception as exc:
        logger.debug("Could not remove draft project bundle for %s: %s", draft_filename, exc)


def _delete_draft_file_if_exists(draft_filename: str) -> Optional[str]:
    """Remove a draft MP4 (and its saved draft project bundle) from `DRAFTS_EXPORT_DIR` after final render."""
    try:
        safe_name = Path(draft_filename).name
        if not safe_name:
            return None
        _delete_draft_project_bundle(safe_name)
        draft_root = DRAFTS_EXPORT_DIR.resolve()
        candidate = (draft_root / safe_name).resolve()
        if candidate.parent == draft_root and candidate.is_file():
            candidate.unlink(missing_ok=True)
            logger.info("Removed finalized draft from draft folder: %s", candidate.name)
            return candidate.name
    except Exception as exc:
        logger.warning("Failed to remove draft '%s': %s", draft_filename, exc)
    return None


def _extract_job_id_from_filename(name: str) -> str:
    m_paren = re.search(r"\(([a-f0-9]{12})\)\.mp4$", name, re.IGNORECASE)
    if m_paren:
        return m_paren.group(1)
    m_under = re.search(r"_([a-f0-9]{12})\.mp4$", name, re.IGNORECASE)
    return m_under.group(1) if m_under else ""


def _resolve_rendered_video_dir(location: str) -> Path:
    if location == "downloads":
        return DOWNLOADS_EXPORT_DIR.resolve()
    if location == "outputs":
        return OUTPUT_DIR.resolve()
    if location == "draft":
        return DRAFTS_EXPORT_DIR.resolve()
    raise HTTPException(status_code=400, detail="Invalid video location.")


def _list_rendered_videos_sync() -> List[Dict[str, Any]]:
    downloads_by_job: Dict[str, Path] = {}
    items: List[Dict[str, Any]] = []
    seen_job_ids: set = set()

    if DOWNLOADS_EXPORT_DIR.exists():
        for mp4 in sorted(DOWNLOADS_EXPORT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
            jid = _extract_job_id_from_filename(mp4.name)
            if jid:
                downloads_by_job[jid] = mp4
                seen_job_ids.add(jid)
            st = mp4.stat()
            items.append(
                {
                    "id": f"downloads:{mp4.name}",
                    "filename": mp4.name,
                    "job_id": jid,
                    "location": "downloads",
                    "is_draft": False,
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                    "created_at": st.st_mtime,
                    "created_label": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "saved_in_downloads": True,
                    "downloads_path": str(mp4),
                    "stream_url": f"/api/rendered-videos/file/downloads/{quote(mp4.name)}",
                    "download_url": f"/api/rendered-videos/file/downloads/{quote(mp4.name)}?download=1",
                }
            )

    if OUTPUT_DIR.exists():
        for mp4 in sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
            jid = _extract_job_id_from_filename(mp4.name)
            if jid and jid in seen_job_ids:
                continue
            st = mp4.stat()
            dl_match = downloads_by_job.get(jid) if jid else None
            items.append(
                {
                    "id": f"outputs:{mp4.name}",
                    "filename": mp4.name,
                    "job_id": jid,
                    "location": "outputs",
                    "is_draft": False,
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                    "created_at": st.st_mtime,
                    "created_label": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "saved_in_downloads": bool(dl_match),
                    "downloads_path": str(dl_match) if dl_match else "",
                    "stream_url": f"/api/rendered-videos/file/outputs/{quote(mp4.name)}",
                    "download_url": f"/api/rendered-videos/file/outputs/{quote(mp4.name)}?download=1",
                }
            )

    if DRAFTS_EXPORT_DIR.exists():
        proj_root = _get_draft_projects_root()
        for mp4 in sorted(DRAFTS_EXPORT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
            jid = _extract_job_id_from_filename(mp4.name)
            st = mp4.stat()
            has_proj = bool(jid and (proj_root / jid / "project.json").is_file())
            items.append(
                {
                    "id": f"draft:{mp4.name}",
                    "filename": mp4.name,
                    "job_id": jid,
                    "location": "draft",
                    "is_draft": True,
                    "has_project_state": has_proj,
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                    "created_at": st.st_mtime,
                    "created_label": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "saved_in_downloads": False,
                    "downloads_path": str(mp4),
                    "stream_url": f"/api/rendered-videos/file/draft/{quote(mp4.name)}",
                    "download_url": f"/api/rendered-videos/file/draft/{quote(mp4.name)}?download=1",
                }
            )

    items.sort(key=lambda x: x["created_at"], reverse=True)
    return items


@app.get("/api/rendered-videos")
async def list_rendered_videos_endpoint():
    videos = await asyncio.to_thread(_list_rendered_videos_sync)
    return {
        "folder": str(DOWNLOADS_EXPORT_DIR),
        "folder_label": f"Downloads/{DOWNLOADS_EXPORT_DIR.name}",
        "draft_folder": str(DRAFTS_EXPORT_DIR),
        "draft_folder_label": f"Downloads/{DOWNLOADS_EXPORT_DIR.name}/draft",
        "videos": videos,
    }


@app.get("/api/rendered-videos/file/{location}/{filename}")
async def serve_rendered_video_file(location: str, filename: str, download: int = 0):
    base_dir = _resolve_rendered_video_dir(location)
    safe_file = (base_dir / Path(filename).name).resolve()
    if not safe_file.exists() or safe_file.parent != base_dir:
        raise HTTPException(status_code=404, detail="Rendered video file not found.")
    if download:
        return FileResponse(path=str(safe_file), media_type="video/mp4", filename=safe_file.name)
    return FileResponse(
        path=str(safe_file),
        media_type="video/mp4",
        headers={"Accept-Ranges": "bytes", "Cache-Control": "no-cache"},
    )


@app.get("/api/rendered-videos/draft/{filename}/project")
async def get_draft_project_state(filename: str):
    """
    Load the saved project settings, synced lyrics timeline, song audio preview, and
    visual clip URLs for a draft video so the user can re-edit it and render to final.
    """
    draft_root = DRAFTS_EXPORT_DIR.resolve()
    safe_name = Path(filename).name
    safe_file = (draft_root / safe_name).resolve()
    if not safe_file.exists() or safe_file.parent != draft_root:
        raise HTTPException(status_code=404, detail="Draft video file not found.")

    jid = _extract_job_id_from_filename(safe_name)
    proj_file = (_get_draft_projects_root() / jid / "project.json") if jid else None

    if proj_file and proj_file.is_file():
        data = json.loads(proj_file.read_text(encoding="utf-8"))
        # Ensure cached song directory exists for previewing & trimming during re-edit
        c_song_id = Path(str(data.get("cached_song_id") or f"draft_{jid}")).name
        target_song_dir = SONGS_CACHE_DIR / c_song_id
        proj_parent = proj_file.parent
        if not (target_song_dir / "extracted_audio.m4a").is_file() and (proj_parent / "extracted_audio.m4a").is_file():
            target_song_dir.mkdir(parents=True, exist_ok=True)
            for fname in ("extracted_audio.m4a",):
                src_a = proj_parent / fname
                if src_a.is_file():
                    shutil.copy2(src_a, target_song_dir / fname)
            for raw_f in proj_parent.glob("raw_song*"):
                if raw_f.is_file():
                    shutil.copy2(raw_f, target_song_dir / raw_f.name)
            data["cached_song_id"] = c_song_id
            data["audio_preview_url"] = f"/api/song-preview/{c_song_id}"
        clip_files = data.get("visual_clip_files") or []
        data["visual_clip_urls"] = [
            {
                "url": f"/api/rendered-videos/draft/{quote(safe_name)}/clip/{idx}",
                "filename": cname,
            }
            for idx, cname in enumerate(clip_files)
        ]
        data["draft_filename"] = safe_name
        return data

    # Fallback for older draft MP4s saved before project bundles were introduced
    job_info = JOBS.get(jid) if jid else None
    clean_title = re.sub(r"\s*\([a-f0-9]{12}\)\.mp4$", "", safe_name, flags=re.IGNORECASE).strip()
    return {
        "job_id": jid,
        "draft_filename": safe_name,
        "song_name": (job_info.detected_title if job_info and job_info.detected_title else clean_title),
        "artist_name": (job_info.detected_artist if job_info and job_info.detected_artist else ""),
        "song_url": "",
        "cached_song_id": "",
        "audio_preview_url": "",
        "duration": (job_info.song_duration if job_info and job_info.song_duration else 0.0),
        "language": "si",
        "manual_lyrics": "\n".join(l.text for l in (job_info.lyrics_preview or [])) if job_info else "",
        "aligned_lines": [l.model_dump(mode="json") for l in (job_info.lyrics_preview or [])] if job_info else [],
        "lyrics_source": (job_info.lyrics_source if job_info and job_info.lyrics_source else ""),
        "edit_config": None,
        "visual_clip_urls": [],
    }


@app.get("/api/rendered-videos/draft/{filename}/clip/{clip_idx}")
async def serve_draft_project_visual_clip(filename: str, clip_idx: int):
    """Stream a saved visual clip from a draft project bundle for re-editing."""
    safe_name = Path(filename).name
    jid = _extract_job_id_from_filename(safe_name)
    if not jid:
        raise HTTPException(status_code=404, detail="Invalid draft filename.")
    proj_dir = (_get_draft_projects_root() / jid).resolve()
    proj_file = proj_dir / "project.json"
    if not proj_file.is_file():
        raise HTTPException(status_code=404, detail="Draft project bundle not found.")
    data = json.loads(proj_file.read_text(encoding="utf-8"))
    clip_files = data.get("visual_clip_files") or []
    if clip_idx < 0 or clip_idx >= len(clip_files):
        raise HTTPException(status_code=404, detail="Draft visual clip index out of range.")
    clip_path = (proj_dir / Path(clip_files[clip_idx]).name).resolve()
    if not clip_path.is_file() or clip_path.parent != proj_dir:
        raise HTTPException(status_code=404, detail="Draft visual clip file missing.")
    return FileResponse(path=str(clip_path), media_type="video/mp4", filename=clip_path.name)


@app.post("/api/rendered-videos/draft/{filename}/render")
async def render_draft_to_final_folder(filename: str):
    """
    Finalize/render a draft video: remove it from the `draft` folder and move it
    into the original rendered-videos save folder (`DOWNLOADS_EXPORT_DIR`).
    """
    draft_root = DRAFTS_EXPORT_DIR.resolve()
    safe_file = (draft_root / Path(filename).name).resolve()
    if not safe_file.exists() or not safe_file.is_file() or safe_file.parent != draft_root:
        raise HTTPException(status_code=404, detail="Draft video file not found.")

    DOWNLOADS_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    dest_path = DOWNLOADS_EXPORT_DIR / safe_file.name
    if dest_path.exists():
        stem = safe_file.stem
        suffix = safe_file.suffix or ".mp4"
        dest_path = DOWNLOADS_EXPORT_DIR / f"{stem}_{uuid.uuid4().hex[:6]}{suffix}"

    await asyncio.to_thread(shutil.move, str(safe_file), str(dest_path))
    _delete_draft_project_bundle(safe_file.name)
    logger.info("Promoted draft video '%s' -> '%s'", safe_file.name, dest_path)

    return {
        "status": "ok",
        "removed_from_draft": safe_file.name,
        "filename": dest_path.name,
        "location": "downloads",
        "folder": str(DOWNLOADS_EXPORT_DIR),
        "stream_url": f"/api/rendered-videos/file/downloads/{quote(dest_path.name)}",
        "download_url": f"/api/rendered-videos/file/downloads/{quote(dest_path.name)}?download=1",
    }


@app.delete("/api/rendered-videos/{location}/{filename}")
async def delete_rendered_video_file(location: str, filename: str):
    base_dir = _resolve_rendered_video_dir(location)
    safe_file = (base_dir / Path(filename).name).resolve()
    if not safe_file.exists() or safe_file.parent != base_dir:
        raise HTTPException(status_code=404, detail="Rendered video file not found.")
    jid = _extract_job_id_from_filename(safe_file.name)
    safe_file.unlink(missing_ok=True)
    if location == "draft":
        _delete_draft_project_bundle(safe_file.name)
    # Only clean matching copy across downloads/outputs for final videos (not draft deletes)
    if jid and location != "draft":
        for other_dir in (OUTPUT_DIR, DOWNLOADS_EXPORT_DIR):
            if other_dir.exists():
                for candidate in other_dir.glob(f"*{jid}*.mp4"):
                    candidate.unlink(missing_ok=True)
    return {"status": "ok", "deleted": safe_file.name}


@app.get("/api/health")
async def studio_health_endpoint():
    """Real-time studio diagnostics for the NLE top status bar."""
    from backend.services.hardware_service import get_hardware_summary
    from backend.services.media_service import get_ffmpeg_binary, get_ffprobe_binary
    from backend.services.update_service import get_local_version

    ffmpeg_bin = get_ffmpeg_binary()
    ffprobe_bin = get_ffprobe_binary()
    custom_fonts = (
        [
            f.name
            for f in FONTS_DIR.iterdir()
            if f.is_file()
            and not f.name.startswith(".")
            and f.suffix.lower() in (".ttf", ".otf")
        ]
        if FONTS_DIR.exists()
        else []
    )
    rendered_items = await asyncio.to_thread(_list_rendered_videos_sync)
    hw = await asyncio.to_thread(get_hardware_summary)
    active_jobs = sum(
        1 for j in JOBS.values() if j.stage not in (JobStage.COMPLETED, JobStage.FAILED)
    )
    return {
        "status": "ok",
        "version": get_local_version(),
        "platform": sys.platform,
        "engine": "FFmpeg + libass HarfBuzz",
        "color_pipeline": "BT.709 / Full-Range Canvas Parity",
        "ffmpeg_ready": bool(ffmpeg_bin),
        "ffprobe_ready": bool(ffprobe_bin),
        "custom_fonts_count": len(custom_fonts),
        "rendered_videos_count": len(rendered_items),
        "active_jobs": active_jobs,
        "gpu_active": hw["gpu_active"],
        "gpu_name": hw["gpu_name"],
        "vram_mb": hw["vram_mb"],
        "video_encoder": hw["video_encoder"],
        "video_encoder_mode": hw["video_encoder_mode"],
        "video_encoder_label": hw["video_encoder_label"],
        "ai_device": hw["ai_device"],
    }


@app.get("/api/updates/check")
async def check_updates_endpoint(force: bool = False):
    """Check GitHub Releases / Tags for a newer version of the studio."""
    from backend.services.update_service import check_for_updates

    return await check_for_updates(force=force)


@app.post("/api/updates/apply")
async def apply_update_endpoint():
    """Start one-click self-update (git pull + rebuild production UI)."""
    from backend.services.update_service import trigger_auto_update

    try:
        return await trigger_auto_update()
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/updates/status")
async def update_status_endpoint():
    """Poll live progress of an active one-click self-update."""
    from backend.services.update_service import get_update_status

    return get_update_status()


@app.get("/api/components")
async def list_components_endpoint():
    """List all optional downloadable AI runtimes/models with local status and exact sizes."""
    from backend.services.components_service import get_components_catalog

    return await asyncio.to_thread(get_components_catalog)


@app.get("/api/components/status")
async def component_download_status_endpoint():
    """Poll live download progress for optional AI components."""
    from backend.services.components_service import get_download_status

    return get_download_status()


@app.post("/api/components/{component_id}/download")
async def download_component_endpoint(component_id: str, request: Request):
    """
    Download an optional AI component ONLY after explicit user permission (`confirmed: true`).
    Never runs silently in the background.
    """
    from backend.services.components_service import start_component_download

    try:
        body = await request.json()
    except Exception:
        body = {}

    confirmed = bool(body.get("confirmed", False))
    variant = body.get("variant")
    if not confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit user permission (confirmed=true) is required before starting any download.",
        )
    try:
        return start_component_download(component_id=component_id, confirmed=True, variant=variant)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/components/cancel")
async def cancel_component_download_endpoint():
    """Immediately cancel an active optional component download."""
    from backend.services.components_service import cancel_active_download

    return cancel_active_download()


# ==============================================================================
# PRODUCTION SINGLE-PORT STATIC FRONTEND SERVING (`frontend/out`)
# When `npm run build` has exported the production UI to `frontend/out`, FastAPI
# serves both the API (`/api/*`) and the full Studio UI on port 8000 directly!
# ==============================================================================
_FRONTEND_OUT_DIR = (Path(__file__).resolve().parent.parent / "frontend" / "out").resolve()
if (_FRONTEND_OUT_DIR / "index.html").exists():
    from fastapi.staticfiles import StaticFiles

    _next_static_dir = _FRONTEND_OUT_DIR / "_next"
    if _next_static_dir.exists():
        app.mount("/_next", StaticFiles(directory=str(_next_static_dir)), name="next_static")

    @app.get("/", include_in_schema=False)
    async def serve_prod_home():
        return FileResponse(str(_FRONTEND_OUT_DIR / "index.html"))

    @app.get("/photo-editor", include_in_schema=False)
    @app.get("/photo-editor/", include_in_schema=False)
    async def serve_prod_photo_editor():
        for cand in (
            _FRONTEND_OUT_DIR / "photo-editor" / "index.html",
            _FRONTEND_OUT_DIR / "photo-editor.html",
        ):
            if cand.exists():
                return FileResponse(str(cand))
        return FileResponse(str(_FRONTEND_OUT_DIR / "index.html"))

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_prod_static_fallback(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = (_FRONTEND_OUT_DIR / full_path).resolve()
        if str(candidate).startswith(str(_FRONTEND_OUT_DIR)):
            if candidate.is_file():
                return FileResponse(str(candidate))
            idx = candidate / "index.html"
            if idx.is_file():
                return FileResponse(str(idx))
        raise HTTPException(status_code=404, detail="Page not found.")


if __name__ == "__main__":
    import uvicorn

import utils.transport
import utils.session
    uvicorn.run(
        "backend.main:app",
        host=os.getenv("BACKEND_HOST", "0.0.0.0"),
        port=int(os.getenv("BACKEND_PORT", "8000")),
        reload=False,
    )
