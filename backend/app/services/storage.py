import io
import os
import secrets
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import status

from app.core.config import get_settings
from app.core.errors import AppError

try:
    import boto3
    from botocore.config import Config as BotoConfig
except Exception:  # pragma: no cover
    boto3 = None
    BotoConfig = None

try:
    from PIL import Image

    # Cap decoded image dimensions to 16 MP to mitigate decompression-bomb / parser risks (CVE-2026-137940)
    Image.MAX_IMAGE_PIXELS = 16_000_000
except Exception:  # pragma: no cover
    Image = None

ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_DOC_MIMES = {"image/jpeg", "image/png", "image/webp", "application/pdf"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

EXT_BY_MIME = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}


def validate_magic_bytes(content: bytes, mime_type: str) -> bool:
    if len(content) < 4:
        return False
    if mime_type == "image/jpeg":
        return content[:3] == b"\xff\xd8\xff"
    if mime_type == "image/png":
        return content[:8] == b"\x89PNG\r\n\x1a\n"
    if mime_type == "image/webp":
        return content[:4] == b"RIFF" and content[8:12] == b"WEBP"
    if mime_type == "application/pdf":
        return content[:5] == b"%PDF-"
    return False


def strip_exif_if_image(content: bytes, mime_type: str) -> bytes:
    if len(content) > MAX_UPLOAD_BYTES:
        raise AppError("FILE_TOO_LARGE", "Maximum file size is 5 MB", status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    if not Image or mime_type not in ALLOWED_IMAGE_MIMES:
        return content
    try:
        with Image.open(io.BytesIO(content)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(content)) as img:
            buf = io.BytesIO()
            fmt = "WEBP" if mime_type == "image/webp" else ("PNG" if mime_type == "image/png" else "JPEG")
            if fmt == "JPEG" and img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            img.save(buf, format=fmt, quality=85, optimize=True)
            return buf.getvalue()
    except Image.DecompressionBombError:
        raise AppError("IMAGE_TOO_LARGE", "Image resolution exceeds 16 megapixels limit", status.HTTP_400_BAD_REQUEST)
    except Exception:
        return content


def _r2_client():
    settings = get_settings()
    if not boto3:
        raise AppError("STORAGE_MISCONFIGURED", "boto3 not installed for R2", status.HTTP_500_INTERNAL_SERVER_ERROR)
    return boto3.client(
        "s3",
        endpoint_url=settings.R2_ENDPOINT_URL,
        aws_access_key_id=settings.R2_ACCESS_KEY_ID,
        aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
        config=BotoConfig(signature_version="s3v4"),
        region_name="auto",
    )


def build_object_key(scope: str, mess_id: Optional[UUID], mime_type: str) -> str:
    ext = EXT_BY_MIME.get(mime_type, ".bin")
    folder = f"mess/{mess_id}" if mess_id else "general"
    prefix = "private-docs" if scope == "PRIVATE" else "public-media"
    return f"{prefix}/{folder}/{secrets.token_hex(12)}{ext}"


def create_presigned_upload(
    *,
    object_key: str,
    mime_type: str,
    scope: str,
) -> tuple[str, Optional[str]]:
    settings = get_settings()
    if settings.STORAGE_BACKEND == "r2":
        client = _r2_client()
        bucket = settings.R2_PRIVATE_BUCKET if scope == "PRIVATE" else settings.R2_PUBLIC_BUCKET
        upload_url = client.generate_presigned_url(
            "put_object",
            Params={"Bucket": bucket, "Key": object_key, "ContentType": mime_type},
            ExpiresIn=300,
        )
        public_url = None
        if scope == "PUBLIC" and settings.R2_PUBLIC_BASE_URL:
            public_url = f"{settings.R2_PUBLIC_BASE_URL.rstrip('/')}/{object_key}"
        return upload_url, public_url

    # Local dev backend
    upload_url = f"/api/v1/media/local-upload/{object_key}"
    public_url = f"/uploads/{object_key}" if scope == "PUBLIC" else None
    return upload_url, public_url


def save_local_object(object_key: str, content: bytes, mime_type: str) -> Path:
    settings = get_settings()
    if not validate_magic_bytes(content, mime_type):
        raise AppError("INVALID_FILE_CONTENT", "File contents do not match declared MIME type", status.HTTP_400_BAD_REQUEST)
    cleaned = strip_exif_if_image(content, mime_type)
    base = Path(settings.UPLOAD_DIR).resolve()
    dest = (base / object_key).resolve()
    if not str(dest).startswith(str(base)):
        raise AppError("INVALID_OBJECT_KEY", "Invalid storage key", status.HTTP_400_BAD_REQUEST)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(cleaned)
    return dest


def create_presigned_private_download(object_key: str, expires_seconds: int = 90) -> str:
    settings = get_settings()
    if settings.STORAGE_BACKEND == "r2":
        client = _r2_client()
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.R2_PRIVATE_BUCKET, "Key": object_key},
            ExpiresIn=expires_seconds,
        )
    return f"/api/v1/media/local-private/{object_key}"
