from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import MediaAsset

router = APIRouter(prefix="/media", tags=["media"])


@router.get("/{asset_id}")
def get_media(asset_id: str, db: Session = Depends(get_db)):
    asset = db.get(MediaAsset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="media asset not found")
    path = os.path.join(settings.media_root, asset.filename)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="media file missing on disk")
    return FileResponse(path, media_type=asset.content_type, filename=asset.filename)


@router.get("/{asset_id}/meta")
def get_media_meta(asset_id: str, db: Session = Depends(get_db)):
    asset = db.get(MediaAsset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="media asset not found")
    return {
        "id": asset.id,
        "url": f"{settings.public_base_url}/media/{asset.id}",
        "content_type": asset.content_type,
        "width": asset.width,
        "height": asset.height,
        "kind": asset.kind,
        "alt_text": asset.alt_text,
        "caption": asset.caption,
        "surrounding_context": asset.surrounding_context,
    }
