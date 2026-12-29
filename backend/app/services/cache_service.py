import time
from typing import Any, Optional
from uuid import UUID

PUBLIC_MESS_LIST_TTL_SECONDS = 180  # 3 minutes
MAX_PUBLIC_CACHE_ENTRIES = 256

_public_mess_list_cache: dict[tuple[Any, ...], tuple[float, Any]] = {}


def get_cached_public_messes(cache_key: tuple[Any, ...]) -> Optional[Any]:
    entry = _public_mess_list_cache.get(cache_key)
    if not entry:
        return None
    expires_at, payload = entry
    if time.monotonic() >= expires_at:
        _public_mess_list_cache.pop(cache_key, None)
        return None
    return payload


def set_cached_public_messes(
    cache_key: tuple[Any, ...],
    payload: Any,
    ttl_seconds: int = PUBLIC_MESS_LIST_TTL_SECONDS,
) -> None:
    if len(_public_mess_list_cache) >= MAX_PUBLIC_CACHE_ENTRIES:
        now = time.monotonic()
        expired = [k for k, (exp, _) in _public_mess_list_cache.items() if exp <= now]
        for k in expired:
            _public_mess_list_cache.pop(k, None)
        if len(_public_mess_list_cache) >= MAX_PUBLIC_CACHE_ENTRIES:
            oldest_key = next(iter(_public_mess_list_cache), None)
            if oldest_key is not None:
                _public_mess_list_cache.pop(oldest_key, None)
    _public_mess_list_cache[cache_key] = (time.monotonic() + ttl_seconds, payload)


def invalidate_public_mess_cache(mess_id: Optional[UUID] = None) -> None:
    _ = mess_id
    _public_mess_list_cache.clear()
