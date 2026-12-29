import hashlib
import io
import secrets
import time
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import status
import httpx

from app.core.config import get_settings
from app.core.errors import AppError
from app.services.storage import EXT_BY_MIME, _r2_client, validate_magic_bytes

try:
    import boto3
    from botocore.config import Config as BotoConfig
except Exception:  # pragma: no cover
    boto3 = None
    BotoConfig = None

try:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = 16_000_000
except Exception:  # pragma: no cover
    Image = None
    ImageOps = None

ALLOWED_QR_MIMES = {"image/png", "image/jpeg", "image/webp"}
MAX_QR_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB cap after 1:1 PNG crop
MAX_MENU_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB raw mobile camera/gallery upload
MAX_MENU_PHOTO_WIDTH = 1080


def normalize_qr_to_crisp_png(content: bytes, mime_type: str) -> bytes:
    """Validate magic bytes + size (<= 2 MB), strip EXIF, and output crisp PNG bytes."""
    if mime_type not in ALLOWED_QR_MIMES:
        raise AppError(
            "INVALID_FILE_TYPE",
            "Allowed QR image formats: PNG, JPG, or WebP",
            status.HTTP_400_BAD_REQUEST,
        )
    if not content:
        raise AppError("EMPTY_FILE", "Uploaded QR image is empty", status.HTTP_400_BAD_REQUEST)
    if len(content) > MAX_QR_UPLOAD_BYTES:
        raise AppError(
            "FILE_TOO_LARGE",
            "QR image must be 2 MB or smaller",
            413,
        )
    if not validate_magic_bytes(content, mime_type):
        raise AppError(
            "INVALID_FILE_CONTENT",
            "File contents do not match PNG/JPG/WebP format",
            status.HTTP_400_BAD_REQUEST,
        )

    if not Image:
        return content

    try:
        with Image.open(io.BytesIO(content)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(content)) as img:
            if img.mode not in ("RGB", "RGBA", "L"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            out = buf.getvalue()
            if len(out) > MAX_QR_UPLOAD_BYTES:
                raise AppError(
                    "FILE_TOO_LARGE",
                    "Optimized QR PNG exceeds 2 MB limit",
                    413,
                )
            return out
    except AppError:
        raise
    except Image.DecompressionBombError as exc:
        raise AppError(
            "IMAGE_TOO_LARGE",
            "Image resolution exceeds 16 megapixels limit",
            status.HTTP_400_BAD_REQUEST,
        ) from exc
    except Exception as exc:
        raise AppError(
            "INVALID_FILE_CONTENT",
            "Could not decode QR image",
            status.HTTP_400_BAD_REQUEST,
        ) from exc


def _s3_client():
    settings = get_settings()
    if not boto3:
        raise AppError("STORAGE_MISCONFIGURED", "boto3 is not installed for S3 storage", status.HTTP_500_INTERNAL_SERVER_ERROR)
    if not settings.S3_BUCKET or not settings.S3_ACCESS_KEY_ID or not settings.S3_SECRET_ACCESS_KEY:
        raise AppError("STORAGE_MISCONFIGURED", "S3 storage credentials are not configured", status.HTTP_500_INTERNAL_SERVER_ERROR)
    kwargs: dict = {
        "aws_access_key_id": settings.S3_ACCESS_KEY_ID,
        "aws_secret_access_key": settings.S3_SECRET_ACCESS_KEY,
        "region_name": settings.S3_REGION or "ap-south-1",
        "config": BotoConfig(signature_version="s3v4"),
    }
    if settings.S3_ENDPOINT_URL:
        kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL
    return boto3.client("s3", **kwargs)


def _upload_to_cloudinary(
    image_bytes: bytes,
    *,
    public_id: str,
    filename: str,
    content_type: str,
    version_tag: str,
) -> str:
    settings = get_settings()
    if not settings.CLOUDINARY_CLOUD_NAME or not settings.CLOUDINARY_API_KEY or not settings.CLOUDINARY_API_SECRET:
        raise AppError(
            "STORAGE_MISCONFIGURED",
            "Cloudinary storage credentials are not configured",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    timestamp = int(time.time())
    folder = settings.CLOUDINARY_UPLOAD_FOLDER or "messora/qr"
    sig_payload = f"folder={folder}&public_id={public_id}&timestamp={timestamp}{settings.CLOUDINARY_API_SECRET}"
    signature = hashlib.sha1(sig_payload.encode("utf-8")).hexdigest()

    url = f"https://api.cloudinary.com/v1_1/{settings.CLOUDINARY_CLOUD_NAME}/image/upload"
    resp = httpx.post(
        url,
        data={
            "api_key": settings.CLOUDINARY_API_KEY,
            "timestamp": str(timestamp),
            "folder": folder,
            "public_id": public_id,
            "signature": signature,
        },
        files={"file": (filename, image_bytes, content_type)},
        timeout=15.0,
    )
    if resp.status_code >= 400:
        raise AppError("UPLOAD_FAILED", "Cloudinary upload failed", status.HTTP_502_BAD_GATEWAY)
    secure_url = resp.json().get("secure_url")
    if not secure_url:
        raise AppError("UPLOAD_FAILED", "Cloudinary did not return an asset URL", status.HTTP_502_BAD_GATEWAY)
    return f"{secure_url}?v={version_tag}"


def _persist_public_image(
    *,
    object_key: str,
    image_bytes: bytes,
    content_type: str,
    cloudinary_public_id: str,
    filename: str,
    version_tag: str,
) -> str:
    settings = get_settings()
    provider = settings.effective_storage_provider

    if provider == "r2":
        client = _r2_client()
        client.put_object(
            Bucket=settings.R2_PUBLIC_BUCKET,
            Key=object_key,
            Body=image_bytes,
            ContentType=content_type,
        )
        base_url = (
            f"{settings.R2_PUBLIC_BASE_URL.rstrip('/')}/{object_key}"
            if settings.R2_PUBLIC_BASE_URL
            else f"/uploads/{object_key}"
        )
        return f"{base_url}?v={version_tag}"

    if provider == "s3":
        client = _s3_client()
        client.put_object(
            Bucket=settings.S3_BUCKET,
            Key=object_key,
            Body=image_bytes,
            ContentType=content_type,
        )
        base_url = (
            f"{settings.S3_PUBLIC_BASE_URL.rstrip('/')}/{object_key}"
            if settings.S3_PUBLIC_BASE_URL
            else f"https://{settings.S3_BUCKET}.s3.{settings.S3_REGION}.amazonaws.com/{object_key}"
        )
        return f"{base_url}?v={version_tag}"

    if provider == "cloudinary":
        return _upload_to_cloudinary(
            image_bytes,
            public_id=cloudinary_public_id,
            filename=filename,
            content_type=content_type,
            version_tag=version_tag,
        )

    base = Path(settings.UPLOAD_DIR).resolve()
    dest = (base / object_key).resolve()
    if not str(dest).startswith(str(base)):
        raise AppError("INVALID_OBJECT_KEY", "Invalid storage key", status.HTTP_400_BAD_REQUEST)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(image_bytes)
    return f"/uploads/{object_key}?v={version_tag}"


def save_upi_qr_image(*, mess_id: UUID, content: bytes, mime_type: str) -> str:
    """Validate and store owner UPI QR PNG in configured object storage; return short URL only (never DB blob)."""
    png_bytes = normalize_qr_to_crisp_png(content, mime_type)
    version_tag = hashlib.sha256(png_bytes).hexdigest()[:10]
    object_key = f"public-media/mess/{mess_id}/upi-qr-{secrets.token_hex(8)}{EXT_BY_MIME['image/png']}"
    return _persist_public_image(
        object_key=object_key,
        image_bytes=png_bytes,
        content_type="image/png",
        cloudinary_public_id=f"upi-qr-{mess_id}-{version_tag}",
        filename="upi-qr.png",
        version_tag=version_tag,
    )


def optimize_daily_menu_photo(content: bytes, mime_type: str) -> tuple[bytes, str, str]:
    """Validate daily menu photo (<= 5 MB), resize to <= 1080px wide, strip EXIF, and encode compact WebP."""
    if mime_type not in ALLOWED_QR_MIMES:
        raise AppError(
            "INVALID_FILE_TYPE",
            "Allowed food photo formats: JPG, PNG, or WebP",
            status.HTTP_400_BAD_REQUEST,
        )
    if not content:
        raise AppError("EMPTY_FILE", "Uploaded photo is empty", status.HTTP_400_BAD_REQUEST)
    if len(content) > MAX_MENU_PHOTO_BYTES:
        raise AppError("FILE_TOO_LARGE", "Menu photo must be 5 MB or smaller", 413)
    if not validate_magic_bytes(content, mime_type):
        raise AppError(
            "INVALID_FILE_CONTENT",
            "File contents do not match JPG/PNG/WebP image format",
            status.HTTP_400_BAD_REQUEST,
        )
    if not Image:
        ext = EXT_BY_MIME.get(mime_type, ".jpg")
        return content, mime_type, ext

    try:
        with Image.open(io.BytesIO(content)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(content)) as raw_img:
            img = ImageOps.exif_transpose(raw_img) if ImageOps else raw_img
            if img.width > MAX_MENU_PHOTO_WIDTH:
                new_h = max(1, int(round(img.height * (MAX_MENU_PHOTO_WIDTH / img.width))))
                img = img.resize((MAX_MENU_PHOTO_WIDTH, new_h), Image.Resampling.LANCZOS)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="WEBP", quality=80, method=4)
            return buf.getvalue(), "image/webp", ".webp"
    except AppError:
        raise
    except Image.DecompressionBombError as exc:
        raise AppError(
            "IMAGE_TOO_LARGE",
            "Image resolution exceeds 16 megapixels limit",
            status.HTTP_400_BAD_REQUEST,
        ) from exc
    except Exception as exc:
        raise AppError(
            "INVALID_FILE_CONTENT",
            "Could not decode uploaded food photo",
            status.HTTP_400_BAD_REQUEST,
        ) from exc


def save_daily_menu_photo(*, mess_id: UUID, content: bytes, mime_type: str) -> str:
    """Compress & persist an optional daily menu food photo and return its cache-busted URL."""
    compressed, out_mime, ext = optimize_daily_menu_photo(content, mime_type)
    version_tag = hashlib.sha256(compressed).hexdigest()[:10]
    object_key = f"public-media/mess/{mess_id}/menu-{secrets.token_hex(8)}{ext}"
    return _persist_public_image(
        object_key=object_key,
        image_bytes=compressed,
        content_type=out_mime,
        cloudinary_public_id=f"menu-{mess_id}-{version_tag}",
        filename=f"daily-menu{ext}",
        version_tag=version_tag,
    )


def delete_local_asset_if_applicable(asset_url: Optional[str]) -> None:
    """Safely remove a locally stored /uploads/... image when replaced or deleted."""
    if not asset_url or not asset_url.startswith("/uploads/"):
        return
    clean_rel = asset_url.split("?", 1)[0][len("/uploads/") :].lstrip("/")
    if not clean_rel:
        return
    settings = get_settings()
    base = Path(settings.UPLOAD_DIR).resolve()
    target = (base / clean_rel).resolve()
    if str(target).startswith(str(base)) and target.is_file():
        try:
            target.unlink()
        except OSError:
            pass


def delete_stored_asset_if_applicable(asset_url: Optional[str]) -> None:
    """Delete a previously stored daily menu / QR asset (local disk, R2, or S3), ignoring missing files."""
    if not asset_url:
        return
    if asset_url.startswith("/uploads/"):
        delete_local_asset_if_applicable(asset_url)
        return

    settings = get_settings()
    provider = settings.effective_storage_provider
    clean_url = asset_url.split("?", 1)[0]
    if provider not in {"r2", "s3"}:
        return

    marker = "public-media/mess/"
    idx = clean_url.find(marker)
    if idx < 0:
        return
    object_key = clean_url[idx:]
    try:
        if provider == "r2":
            _r2_client().delete_object(Bucket=settings.R2_PUBLIC_BUCKET, Key=object_key)
        else:
            _s3_client().delete_object(Bucket=settings.S3_BUCKET, Key=object_key)
    except Exception:
        pass
