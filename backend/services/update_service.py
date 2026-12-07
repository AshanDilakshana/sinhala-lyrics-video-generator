"""
GitHub Release Auto-Update Checker & One-Click Self-Updater.
Checks GitHub Releases (with fallback to Git tags and raw `VERSION` on `main`)
so every PC running this studio automatically sees when a new version is released.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

logger = logging.getLogger("backend.services.update_service")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
VERSION_FILE = PROJECT_ROOT / "VERSION"
DEFAULT_GITHUB_REPO = "AshanDilakshana/sinhala-lyrics-video-generator"

_CHECK_CACHE: Dict[str, Any] = {"ts": 0.0, "payload": None}
_CACHE_TTL_SEC = 600.0  # 10 minutes

_UPDATE_STATE: Dict[str, Any] = {
    "status": "idle",  # idle | running | completed | failed
    "progress": 0,
    "step": "",
    "message": "",
    "error": None,
    "restart_required": False,
    "updated_to": None,
}
_UPDATE_LOCK = asyncio.Lock()


def get_local_version() -> str:
    """Read current installed version string from root `VERSION` file."""
    try:
        if VERSION_FILE.exists():
            txt = VERSION_FILE.read_text(encoding="utf-8").strip()
            if txt:
                return txt.lstrip("vV")
    except Exception:
        pass
    return "1.0.0"


def parse_semver(ver: str) -> Tuple[int, ...]:
    """Parse version string like `v1.2.3` into comparable integer tuple `(1, 2, 3)`."""
    clean = (ver or "").strip().lstrip("vV")
    nums = re.findall(r"\d+", clean)
    if not nums:
        return (0, 0, 0)
    parts = [int(x) for x in nums[:4]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer_version(latest: str, current: str) -> bool:
    return parse_semver(latest) > parse_semver(current)


def detect_github_repo() -> str:
    """Resolve `owner/repo` from env `GITHUB_REPO` or `git remote get-url origin`."""
    env_repo = (os.getenv("GITHUB_REPO") or "").strip()
    if env_repo and "/" in env_repo:
        return env_repo.strip("/")

    try:
        res = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=3,
        )
        if res.returncode == 0:
            url = res.stdout.strip()
            m = re.search(r"github\.com[:/]([^/\s]+/[^/\s.]+?)(?:\.git)?$", url)
            if m:
                return m.group(1)
    except Exception:
        pass

    return DEFAULT_GITHUB_REPO


def get_local_git_info() -> Dict[str, Any]:
    """Return local git commit hash, branch, and whether one-click git auto-update is supported."""
    git_dir = PROJECT_ROOT / ".git"
    has_git_bin = bool(shutil.which("git"))
    if not git_dir.exists() or not has_git_bin:
        return {"can_auto_update": False, "commit": None, "branch": None}
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=3,
        ).stdout.strip()
        branch = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=3,
        ).stdout.strip()
        return {
            "can_auto_update": True,
            "commit": sha or None,
            "branch": branch or "main",
        }
    except Exception:
        return {"can_auto_update": False, "commit": None, "branch": None}


async def check_for_updates(force: bool = False) -> Dict[str, Any]:
    """
    Check GitHub for a newer release/version.
    1. Checks GitHub Releases API (`/releases/latest`)
    2. Falls back to GitHub Tags API (`/tags`) + raw `VERSION` on `main`
    Never raises on network errors (returns `offline: True` gracefully).
    """
    now = time.time()
    if not force and _CHECK_CACHE["payload"] and (now - _CHECK_CACHE["ts"]) < _CACHE_TTL_SEC:
        cached = dict(_CHECK_CACHE["payload"])
        cached["current_version"] = get_local_version()
        cached["update_available"] = bool(
            cached.get("latest_version")
            and is_newer_version(cached["latest_version"], cached["current_version"])
        )
        return cached

    current_ver = get_local_version()
    repo = detect_github_repo()
    git_info = await asyncio.to_thread(get_local_git_info)
    repo_url = f"https://github.com/{repo}"

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"TikTok-Sinhala-Studio/{current_ver}",
    }
    gh_token = (os.getenv("GITHUB_TOKEN") or "").strip()
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    latest_ver: Optional[str] = None
    release_name: Optional[str] = None
    release_notes: str = ""
    release_url: str = f"{repo_url}/releases"
    installer_download_url: Optional[str] = None
    published_at: Optional[str] = None
    source: str = "github_release"
    offline = False
    error_msg: Optional[str] = None

    try:
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
            # 1. Primary: Official GitHub Latest Release
            rel_res = await client.get(
                f"https://api.github.com/repos/{repo}/releases/latest",
                headers=headers,
            )
            if rel_res.status_code == 200:
                data = rel_res.json()
                tag = str(data.get("tag_name") or "").strip()
                if tag:
                    latest_ver = tag.lstrip("vV")
                    release_name = str(data.get("name") or f"Version {latest_ver}").strip()
                    release_notes = str(data.get("body") or "").strip()
                    release_url = str(data.get("html_url") or release_url)
                    published_at = data.get("published_at")
                    source = "github_release"
                    for asset in data.get("assets") or []:
                        aname = str(asset.get("name") or "")
                        dl_url = str(asset.get("browser_download_url") or "")
                        if aname.lower().endswith(".exe") and "setup" in aname.lower() and dl_url:
                            installer_download_url = dl_url
                            break

            # 2. Fallback: Check GitHub Tags (if user pushed a git tag like v1.1.0 without creating a Release)
            if not latest_ver:
                tags_res = await client.get(
                    f"https://api.github.com/repos/{repo}/tags?per_page=10",
                    headers=headers,
                )
                if tags_res.status_code == 200:
                    tags = tags_res.json()
                    if isinstance(tags, list) and tags:
                        best_tag = max(tags, key=lambda t: parse_semver(str(t.get("name", ""))))
                        tag_name = str(best_tag.get("name") or "").strip()
                        if tag_name and any(ch.isdigit() for ch in tag_name):
                            latest_ver = tag_name.lstrip("vV")
                            release_name = f"Release {tag_name}"
                            release_url = f"{repo_url}/releases/tag/{tag_name}"
                            source = "github_tag"

            # 3. Fallback: Check raw `VERSION` file on `main` branch
            if not latest_ver:
                raw_res = await client.get(
                    f"https://raw.githubusercontent.com/{repo}/main/VERSION",
                    headers={"User-Agent": headers["User-Agent"]},
                )
                if raw_res.status_code == 200:
                    raw_ver = raw_res.text.strip().lstrip("vV")
                    if raw_ver and any(ch.isdigit() for ch in raw_ver):
                        latest_ver = raw_ver
                        release_name = f"Version {raw_ver}"
                        release_url = f"{repo_url}/commits/main"
                        source = "github_version_file"
    except Exception as exc:
        offline = True
        error_msg = str(exc)
        logger.debug("Update check skipped (offline or unreachable): %s", exc)

    update_avail = bool(latest_ver and is_newer_version(latest_ver, current_ver))
    can_auto_update = bool(git_info["can_auto_update"] or installer_download_url)
    payload = {
        "current_version": current_ver,
        "latest_version": latest_ver or current_ver,
        "update_available": update_avail,
        "release_name": release_name or f"v{latest_ver or current_ver}",
        "release_notes": release_notes,
        "release_url": release_url,
        "installer_download_url": installer_download_url,
        "published_at": published_at,
        "source": source,
        "repo": repo,
        "repo_url": repo_url,
        "can_auto_update": can_auto_update,
        "update_mode": "git" if git_info["can_auto_update"] else ("exe" if installer_download_url else "manual"),
        "local_commit": git_info["commit"],
        "local_branch": git_info["branch"],
        "offline": offline,
        "error": error_msg,
        "checked_at": int(now),
    }
    if not offline:
        _CHECK_CACHE["ts"] = now
        _CHECK_CACHE["payload"] = payload
    return payload


def get_update_status() -> Dict[str, Any]:
    return dict(_UPDATE_STATE)


async def _run_cmd(cmd: list[str], cwd: Path) -> Tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    return (
        proc.returncode or 0,
        out.decode("utf-8", errors="replace"),
        err.decode("utf-8", errors="replace"),
    )


async def _perform_auto_update_task() -> None:
    global _UPDATE_STATE
    try:
        _UPDATE_STATE.update(
            status="running",
            progress=10,
            step="fetching",
            message="Fetching latest release from GitHub...",
            error=None,
            restart_required=False,
        )

        old_sha_rc, old_sha_out, _ = await _run_cmd(["git", "rev-parse", "HEAD"], PROJECT_ROOT)
        old_sha = old_sha_out.strip() if old_sha_rc == 0 else ""

        rc, _, err = await _run_cmd(["git", "fetch", "--tags", "origin"], PROJECT_ROOT)
        if rc != 0:
            raise RuntimeError(f"git fetch failed: {err.strip()[-250:]}")

        _UPDATE_STATE.update(
            progress=30,
            step="pulling",
            message="Downloading and applying latest code...",
        )
        branch = get_local_git_info().get("branch") or "main"
        rc, _, err = await _run_cmd(["git", "pull", "--ff-only", "origin", branch], PROJECT_ROOT)
        if rc != 0:
            raise RuntimeError(
                f"Could not fast-forward local branch '{branch}'. Commit or stash local changes first. ({err.strip()[-200:]})"
            )

        changed_files: set[str] = set()
        if old_sha:
            rc_d, diff_out, _ = await _run_cmd(
                ["git", "diff", "--name-only", old_sha, "HEAD"], PROJECT_ROOT
            )
            if rc_d == 0:
                changed_files = {line.strip() for line in diff_out.splitlines() if line.strip()}

        # Update lightweight core Python dependencies only if requirements changed
        # (never silently download 2.4 GB PyTorch unless user explicitly downloaded it in AI Models!)
        if "requirements-core.txt" in changed_files or "requirements.txt" in changed_files:
            _UPDATE_STATE.update(
                progress=50,
                step="python_deps",
                message="Updating core Python backend dependencies...",
            )
            req_file = (
                "requirements-core.txt"
                if (PROJECT_ROOT / "requirements-core.txt").exists()
                else "requirements.txt"
            )
            rc, _, err = await _run_cmd(
                [sys.executable, "-m", "pip", "install", "-r", req_file],
                PROJECT_ROOT,
            )
            if rc != 0:
                logger.warning("pip install warning during update: %s", err[-200:])

        # Update Node dependencies & rebuild production UI if frontend changed
        frontend_dir = PROJECT_ROOT / "frontend"
        npm_bin = "npm.cmd" if os.name == "nt" else "npm"
        frontend_changed = any(f.startswith("frontend/") for f in changed_files) or not (
            frontend_dir / "out" / "index.html"
        ).exists()

        if any(f in ("frontend/package.json", "frontend/package-lock.json") for f in changed_files):
            _UPDATE_STATE.update(
                progress=65,
                step="node_deps",
                message="Installing updated frontend packages...",
            )
            await _run_cmd([npm_bin, "install"], frontend_dir)

        if frontend_changed and (frontend_dir / "package.json").exists():
            _UPDATE_STATE.update(
                progress=80,
                step="building_ui",
                message="Building updated production UI...",
            )
            rc, _, err = await _run_cmd([npm_bin, "run", "build"], frontend_dir)
            if rc != 0:
                raise RuntimeError(f"Frontend production build failed: {err.strip()[-250:]}")

        new_ver = get_local_version()
        _CHECK_CACHE["ts"] = 0.0
        _CHECK_CACHE["payload"] = None

        _UPDATE_STATE.update(
            status="completed",
            progress=100,
            step="done",
            message=f"Updated cleanly to v{new_ver}! Please restart the app to finish.",
            error=None,
            restart_required=True,
            updated_to=new_ver,
        )
    except Exception as exc:
        logger.exception("Auto-update failed")
        _UPDATE_STATE.update(
            status="failed",
            progress=100,
            step="failed",
            message="Update failed.",
            error=str(exc),
            restart_required=False,
        )


async def _perform_exe_auto_update_task(installer_url: str) -> None:
    """Download TikTokStudioPro-Setup-*.exe from GitHub Releases and apply silently in-place."""
    global _UPDATE_STATE
    import tempfile

    tmp_exe = Path(tempfile.gettempdir()) / f"TikTokStudioPro-Update-{int(time.time())}.exe"
    try:
        _UPDATE_STATE.update(
            status="running",
            progress=10,
            step="downloading_exe",
            message="Downloading latest Windows release installer from GitHub...",
            error=None,
            restart_required=False,
        )
        async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
            async with client.stream(
                "GET",
                installer_url,
                headers={"User-Agent": "TikTokStudioPro-Updater/1.0"},
            ) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                with open(tmp_exe, "wb") as out_f:
                    async for chunk in resp.aiter_bytes(256 * 1024):
                        out_f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = 10 + int(round((downloaded / total) * 65))
                            _UPDATE_STATE.update(
                                progress=min(75, pct),
                                message=f"Downloading update ({downloaded / (1024*1024):.1f} / {total / (1024*1024):.1f} MB)...",
                            )

        _UPDATE_STATE.update(
            progress=82,
            step="applying_exe",
            message="Applying update files (preserving your AI models & exports)...",
        )
        rc, _, err = await _run_cmd(
            [str(tmp_exe), "--silent", "--dir", str(PROJECT_ROOT)],
            PROJECT_ROOT,
        )
        if rc != 0:
            raise RuntimeError(f"Silent installer update failed (code {rc}): {err.strip()[-200:]}")

        new_ver = get_local_version()
        _CHECK_CACHE["ts"] = 0.0
        _CHECK_CACHE["payload"] = None

        _UPDATE_STATE.update(
            status="completed",
            progress=100,
            step="done",
            message=f"Updated cleanly to v{new_ver}! Please restart TikTok Studio Pro.",
            error=None,
            restart_required=True,
            updated_to=new_ver,
        )
    except Exception as exc:
        logger.exception("EXE auto-update failed")
        _UPDATE_STATE.update(
            status="failed",
            progress=100,
            step="failed",
            message="Update failed.",
            error=str(exc),
            restart_required=False,
        )
    finally:
        try:
            if tmp_exe.exists():
                tmp_exe.unlink()
        except Exception:
            pass


async def trigger_auto_update() -> Dict[str, Any]:
    async with _UPDATE_LOCK:
        if _UPDATE_STATE["status"] == "running":
            return get_update_status()

        git_ok = get_local_git_info()["can_auto_update"]
        installer_url = None
        if not git_ok:
            info = await check_for_updates(force=True)
            installer_url = info.get("installer_download_url")
            if not installer_url:
                raise RuntimeError(
                    "No Windows Setup .exe asset found on the latest GitHub Release. Please download the release from GitHub."
                )

        _UPDATE_STATE.update(
            status="running",
            progress=5,
            step="starting",
            message="Starting update...",
            error=None,
            restart_required=False,
        )
        if git_ok:
            asyncio.create_task(_perform_auto_update_task())
        else:
            asyncio.create_task(_perform_exe_auto_update_task(installer_url))
        return get_update_status()
