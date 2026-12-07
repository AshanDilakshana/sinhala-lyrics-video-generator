"""
Isolated FastAPI router for the Photo Editor Studio (`/api/photo-editor/*`).
Kept completely separate from the Video Creator routes to avoid any conflicts.
"""

from __future__ import annotations

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from backend.photo_editor.service import (
    DEFAULT_TEMPLATE_PATH,
    compose_photo_collage,
    enhance_image_ai,
)
from backend.photo_editor.sinhala_text_renderer import (
    compose_single_photo_with_sinhala_text,
)
from backend.photo_editor.templates_store import (
    delete_custom_template,
    list_all_templates,
    resolve_template_path,
    save_custom_template,
)

router = APIRouter(prefix="/api/photo-editor", tags=["Photo Editor"])


@router.get("/default-template")
async def get_default_template():
    """Serve the built-in default torn-paper collage template PNG."""
    if not DEFAULT_TEMPLATE_PATH.exists():
        raise HTTPException(status_code=404, detail="Default torn-paper template not found.")
    return FileResponse(
        path=str(DEFAULT_TEMPLATE_PATH),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/templates")
async def list_templates_endpoint():
    """Return all built-in and saved custom overlay templates in the Template Collection."""
    templates = await asyncio.to_thread(list_all_templates)
    return {"templates": templates}


@router.get("/templates/{template_id}")
async def get_template_file_endpoint(template_id: str):
    """Stream any built-in or custom template PNG by its ID."""
    path = await asyncio.to_thread(resolve_template_path, template_id)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail=f"Template '{template_id}' not found.")
    return FileResponse(
        path=str(path),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.post("/templates/upload")
async def upload_custom_template_endpoint(
    template_file: UploadFile = File(...),
    name: str = Form(default=""),
):
    """Permanently save a user-uploaded PNG/mask overlay template into the Template Collection."""
    raw = await template_file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty template file uploaded.")
    fallback_name = name.strip() or (template_file.filename or "Custom Template").rsplit(".", 1)[0]
    try:
        entry = await asyncio.to_thread(save_custom_template, raw, fallback_name)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid template image: {exc}") from exc
    return {"template": entry}


@router.delete("/templates/{template_id}")
async def delete_custom_template_endpoint(template_id: str):
    """Delete a user-uploaded custom template from the collection."""
    removed = await asyncio.to_thread(delete_custom_template, template_id)
    if not removed:
        raise HTTPException(
            status_code=404,
            detail="Custom template not found (built-in templates cannot be deleted).",
        )
    return {"deleted": True, "id": template_id}


@router.post("/enhance")
async def enhance_photo_endpoint(
    image: UploadFile = File(...),
    preset: str = Form(default="studio"),
    strength: float = Form(default=1.0),
):
    """AI-enhance an uploaded image (super-res upscale, denoise, HDR clarity, crisp detail)."""
    raw_bytes = await image.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty image file uploaded.")

    try:
        enhanced_bytes, orig_size, new_size = await asyncio.to_thread(
            enhance_image_ai,
            raw_bytes,
            preset,
            strength,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Image enhancement failed: {exc}") from exc

    return Response(
        content=enhanced_bytes,
        media_type="image/png",
        headers={
            "X-Original-Size": f"{orig_size[0]}x{orig_size[1]}",
            "X-Enhanced-Size": f"{new_size[0]}x{new_size[1]}",
            "Access-Control-Expose-Headers": "X-Original-Size, X-Enhanced-Size",
        },
    )


@router.post("/export")
async def export_collage_endpoint(
    config_json: str = Form(...),
    template_id: str = Form(default="classic_torn_paper"),
    photo1: Optional[UploadFile] = File(default=None),
    photo2: Optional[UploadFile] = File(default=None),
    custom_template: Optional[UploadFile] = File(default=None),
    logo_image: Optional[UploadFile] = File(default=None),
):
    """Render and export the full-resolution (1080x1920 HD or 2160x3840 4K) transparent PNG/JPG."""
    try:
        config = json.loads(config_json)
        if not isinstance(config, dict):
            raise ValueError("config_json must be a JSON object")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid config_json: {exc}") from exc

    photo1_bytes = await photo1.read() if photo1 and photo1.filename else None
    photo2_bytes = await photo2.read() if photo2 and photo2.filename else None
    tpl_bytes = await custom_template.read() if custom_template and custom_template.filename else None
    logo_bytes = await logo_image.read() if logo_image and logo_image.filename else None

    if not photo1_bytes and not photo2_bytes:
        raise HTTPException(status_code=400, detail="Please upload at least one photo before exporting.")

    try:
        out_bytes, media_type, saved_path = await asyncio.to_thread(
            compose_photo_collage,
            photo1_bytes,
            photo2_bytes,
            config,
            tpl_bytes,
            logo_bytes,
            template_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to export photo collage: {exc}") from exc

    ext = "jpg" if media_type == "image/jpeg" else "png"
    headers = {
        "Content-Disposition": f'attachment; filename="The_Black_Hart_Photo.{ext}"',
        "Access-Control-Expose-Headers": "X-Saved-Path",
    }
    if saved_path:
        headers["X-Saved-Path"] = str(saved_path)

    return Response(content=out_bytes, media_type=media_type, headers=headers)


@router.post("/export-text-photo")
async def export_sinhala_text_photo_endpoint(
    config_json: str = Form(...),
    photo: UploadFile = File(...),
    logo_image: Optional[UploadFile] = File(default=None),
):
    """Render and export a single photo with HarfBuzz-shaped Sinhala calligraphy text layers."""
    try:
        config = json.loads(config_json)
        if not isinstance(config, dict):
            raise ValueError("config_json must be a JSON object")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid config_json: {exc}") from exc

    photo_bytes = await photo.read()
    if not photo_bytes:
        raise HTTPException(status_code=400, detail="Please upload a photo before exporting.")
    logo_bytes = await logo_image.read() if logo_image and logo_image.filename else None

    try:
        out_bytes, media_type, saved_path = await asyncio.to_thread(
            compose_single_photo_with_sinhala_text,
            photo_bytes,
            config,
            logo_bytes,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to export Sinhala text photo: {exc}") from exc

    ext = "jpg" if media_type == "image/jpeg" else "png"
    headers = {
        "Content-Disposition": f'attachment; filename="The_Black_Hart_Sinhala_Photo.{ext}"',
        "Access-Control-Expose-Headers": "X-Saved-Path",
    }
    if saved_path:
        headers["X-Saved-Path"] = str(saved_path)

    return Response(content=out_bytes, media_type=media_type, headers=headers)
