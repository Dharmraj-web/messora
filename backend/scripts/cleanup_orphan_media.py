"""Clean up unreferenced local or R2 media files older than 24 hours.

Usage:
    python scripts/cleanup_orphan_media.py           # dry run
    python scripts/cleanup_orphan_media.py --apply   # delete orphans
"""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import MediaAsset, MenuItem, MessDocument, MessPhoto, Review
from app.db.session import AsyncSessionLocal


async def find_and_clean(apply: bool) -> None:
    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)

    async with AsyncSessionLocal() as db:
        referenced: set[str] = set()
        for url in (await db.scalars(select(MessPhoto.photo_url))).all():
            if url:
                referenced.add(url.lstrip("/").removeprefix("uploads/"))
        for url in (await db.scalars(select(MessDocument.file_url))).all():
            if url:
                referenced.add(url.lstrip("/").removeprefix("uploads/"))
        for url in (await db.scalars(select(MenuItem.image_url))).all():
            if url:
                referenced.add(url.lstrip("/").removeprefix("uploads/"))
        for urls in (await db.scalars(select(Review.photo_urls))).all():
            for url in urls or []:
                referenced.add(str(url).lstrip("/").removeprefix("uploads/"))

        old_assets = (
            await db.scalars(select(MediaAsset).where(MediaAsset.created_at < cutoff))
        ).all()

        orphans = [a for a in old_assets if a.object_key not in referenced]
        print(f"Found {len(orphans)} orphan media asset(s) older than 24h.")

        if apply:
            upload_dir = Path(settings.UPLOAD_DIR)
            for asset in orphans:
                local_file = upload_dir / asset.object_key
                if local_file.exists():
                    local_file.unlink()
                await db.delete(asset)
            await db.commit()
            print(f"Deleted {len(orphans)} orphan asset(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(find_and_clean(args.apply))
