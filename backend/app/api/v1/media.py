from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import AuthContext, get_current_auth, get_db
from app.core.errors import AppError
from app.db.models import MediaAsset, MessDocument
from app.services.audit import record_audit_log
from app.services.storage import (
    ALLOWED_DOC_MIMES,
    ALLOWED_IMAGE_MIMES,
    MAX_UPLOAD_BYTES,
    build_object_key,
    create_presigned_private_download,
    create_presigned_upload,
    save_local_object,
)

router = APIRouter(prefix="/media", tags=["Media & Private Documents"])


class PresignUploadRequest(BaseModel):
    scope: str = Field(default="PUBLIC", pattern="^(PUBLIC|PRIVATE)$")
    mime_type: str
    size_bytes: int = Field(..., gt=0, le=MAX_UPLOAD_BYTES)
    sha256_hex: str = Field(..., min_length=64, max_length=64)


@router.post("/presign-upload")
async def presign_upload(
    payload: PresignUploadRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if auth.user.role == "MESS_EMPLOYEE" and "MANAGE_MENU" not in auth.permissions:
        raise AppError("PERMISSION_DENIED", "Employees need MANAGE_MENU permission to upload media", status.HTTP_403_FORBIDDEN)

    if payload.scope == "PRIVATE":
        if auth.user.role not in {"MESS_OWNER", "SUPER_ADMIN"}:
            raise AppError("FORBIDDEN", "Only mess owners can upload private verification documents", status.HTTP_403_FORBIDDEN)
        if payload.mime_type not in ALLOWED_DOC_MIMES:
            raise AppError("DISALLOWED_MIME_TYPE", f"Allowed document MIME types: {sorted(ALLOWED_DOC_MIMES)}")
    else:
        if payload.mime_type not in ALLOWED_IMAGE_MIMES:
            raise AppError("DISALLOWED_MIME_TYPE", f"Allowed image MIME types: {sorted(ALLOWED_IMAGE_MIMES)}")

    # SHA-256 deduplication per mess_id
    if auth.mess_id:
        existing = await db.scalar(
            select(MediaAsset).where(
                MediaAsset.mess_id == auth.mess_id,
                MediaAsset.sha256_hex == payload.sha256_hex.lower(),
                MediaAsset.scope == payload.scope,
            )
        )
        if existing:
            return {
                "deduplicated": True,
                "object_key": existing.object_key,
                "public_url": existing.public_url,
                "upload_url": None,
            }

    object_key = build_object_key(payload.scope, auth.mess_id, payload.mime_type)
    upload_url, public_url = create_presigned_upload(
        object_key=object_key,
        mime_type=payload.mime_type,
        scope=payload.scope,
    )
    asset = MediaAsset(
        mess_id=auth.mess_id,
        uploaded_by_id=auth.user.id,
        scope=payload.scope,
        object_key=object_key,
        public_url=public_url,
        sha256_hex=payload.sha256_hex.lower(),
        mime_type=payload.mime_type,
        size_bytes=payload.size_bytes,
    )
    db.add(asset)
    await db.commit()
    return {
        "deduplicated": False,
        "object_key": object_key,
        "public_url": public_url,
        "upload_url": upload_url,
    }


@router.put("/local-upload/{object_key:path}")
async def receive_local_upload(
    object_key: str,
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    asset = await db.scalar(select(MediaAsset).where(MediaAsset.object_key == object_key))
    if not asset:
        raise AppError("ASSET_NOT_FOUND", "Presigned upload key not registered", status.HTTP_404_NOT_FOUND)
    if asset.uploaded_by_id != auth.user.id and auth.user.role != "SUPER_ADMIN":
        raise AppError("FORBIDDEN", "Upload key belongs to another user", status.HTTP_403_FORBIDDEN)

    body = await request.body()
    if len(body) > MAX_UPLOAD_BYTES:
        raise AppError("FILE_TOO_LARGE", "Maximum file size is 5 MB", status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)

    save_local_object(object_key, body, asset.mime_type)
    return {"uploaded": True, "object_key": object_key, "public_url": asset.public_url}


@router.get("/private-doc/{doc_id}")
async def get_private_document_url(
    doc_id: UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    doc = await db.scalar(select(MessDocument).where(MessDocument.id == doc_id))
    if not doc:
        raise AppError("DOCUMENT_NOT_FOUND", "Document not found", status.HTTP_404_NOT_FOUND)

    is_admin = auth.user.role == "SUPER_ADMIN"
    is_owner = auth.user.role == "MESS_OWNER" and auth.mess_id == doc.mess_id
    if not (is_admin or is_owner):
        raise AppError("FORBIDDEN", "Private verification documents are restricted to owning owner or Super Admin", status.HTTP_403_FORBIDDEN)

    # Support object keys stored either directly or as /uploads/...
    key = doc.file_url.lstrip("/")
    if key.startswith("uploads/"):
        key = key[len("uploads/") :]
    download_url = create_presigned_private_download(key, expires_seconds=90)

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=doc.mess_id,
        action="PRIVATE_DOCUMENT_ACCESSED",
        entity_type="MESS_DOCUMENT",
        entity_id=str(doc.id),
        summary=f"Issued short-lived download URL for '{doc.file_name}'",
    )
    await db.commit()
    return {"document_id": str(doc.id), "file_name": doc.file_name, "download_url": download_url, "expires_in_seconds": 90}


@router.get("/local-private/{object_key:path}")
async def serve_local_private_file(
    object_key: str,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
):
    asset = await db.scalar(select(MediaAsset).where(MediaAsset.object_key == object_key, MediaAsset.scope == "PRIVATE"))
    if not asset:
        raise AppError("DOCUMENT_NOT_FOUND", "Private file not found", status.HTTP_404_NOT_FOUND)
    if auth.user.role != "SUPER_ADMIN" and not (auth.user.role == "MESS_OWNER" and auth.mess_id == asset.mess_id):
        raise AppError("FORBIDDEN", "Access denied for private document", status.HTTP_403_FORBIDDEN)

    settings = get_settings()
    base = Path(settings.UPLOAD_DIR).resolve()
    target = (base / object_key).resolve()
    if not str(target).startswith(str(base)) or not target.exists():
        raise AppError("DOCUMENT_NOT_FOUND", "File missing on disk", status.HTTP_404_NOT_FOUND)
    return FileResponse(path=str(target), media_type=asset.mime_type)
