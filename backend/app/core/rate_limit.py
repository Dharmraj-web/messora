import threading
import time
from collections import defaultdict
from typing import Optional

from fastapi import Request, status

from app.core.config import get_settings
from app.core.errors import AppError

try:
    import redis.asyncio as aioredis
except Exception:  # pragma: no cover
    aioredis = None


# NOTE: In-memory sliding-window fallback is per-process only.
# Configure REDIS_URL in production for multi-worker deployments.
_MEMORY_LOCK = threading.Lock()
_MEMORY_BUCKETS: dict[str, list[float]] = defaultdict(list)
_REDIS_CLIENT = None


def _get_redis():
    global _REDIS_CLIENT
    settings = get_settings()
    if not settings.REDIS_URL or not aioredis:
        return None
    if _REDIS_CLIENT is None:
        _REDIS_CLIENT = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _REDIS_CLIENT


def reset_rate_limiter() -> None:
    with _MEMORY_LOCK:
        _MEMORY_BUCKETS.clear()


async def enforce_rate_limit(key: str, *, limit: int, window_seconds: int = 60) -> None:
    now = time.time()
    client = _get_redis()
    if client is not None:
        try:
            rkey = f"rl:{key}"
            pipe = client.pipeline()
            pipe.zremrangebyscore(rkey, 0, now - window_seconds)
            pipe.zadd(rkey, {f"{now}:{id(pipe)}": now})
            pipe.zcard(rkey)
            pipe.expire(rkey, window_seconds)
            _, _, count, _ = await pipe.execute()
            if int(count) > limit:
                raise AppError(
                    "RATE_LIMIT_EXCEEDED",
                    "Too many requests. Please wait a minute and try again.",
                    status.HTTP_429_TOO_MANY_REQUESTS,
                )
            return
        except AppError:
            raise
        except Exception:
            # Graceful fallback to in-memory if Redis temporarily unreachable
            pass

    with _MEMORY_LOCK:
        bucket = [ts for ts in _MEMORY_BUCKETS[key] if now - ts < window_seconds]
        if len(bucket) >= limit:
            _MEMORY_BUCKETS[key] = bucket
            raise AppError(
                "RATE_LIMIT_EXCEEDED",
                "Too many requests. Please wait a minute and try again.",
                status.HTTP_429_TOO_MANY_REQUESTS,
            )
        bucket.append(now)
        _MEMORY_BUCKETS[key] = bucket


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit_dependency(prefix: str, limit: int, window_seconds: int = 60):
    async def dep(request: Request) -> None:
        ip = client_ip(request)
        await enforce_rate_limit(f"{prefix}:{ip}", limit=limit, window_seconds=window_seconds)

    return dep
