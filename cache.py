"""Simple disk cache — same pattern as sales-agent-draft/backend/cache.py."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from config import CACHE_DIR

logger = logging.getLogger(__name__)

TTL_SEARCH  = 72 * 3600   # 72 h — company discovery queries
TTL_CONTACT = 24 * 3600   # 24 h — Hunter / Apollo lookups
TTL_LLM     = 7 * 24 * 3600  # 7 days — LLM extraction results

try:
    import diskcache
    _cache: "diskcache.Cache | None" = None

    def _get_cache() -> "diskcache.Cache":
        global _cache
        if _cache is None:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            _cache = diskcache.Cache(str(CACHE_DIR), size_limit=200 * 1024 * 1024)
        return _cache

    def cache_get(key: str) -> Any | None:
        return _get_cache().get(key)

    def cache_set(key: str, value: Any, ttl: int = TTL_SEARCH) -> None:
        _get_cache().set(key, value, expire=ttl)

except ImportError:
    # Fallback: JSON file cache (no diskcache installed)
    import time

    def _file_path(key: str) -> Path:
        return CACHE_DIR / f"{key}.json"

    def cache_get(key: str) -> Any | None:  # type: ignore[misc]
        fp = _file_path(key)
        if not fp.exists():
            return None
        data = json.loads(fp.read_text())
        if data.get("expires_at", 0) < time.time():
            fp.unlink(missing_ok=True)
            return None
        return data.get("value")

    def cache_set(key: str, value: Any, ttl: int = TTL_SEARCH) -> None:  # type: ignore[misc]
        import time as _t
        _file_path(key).write_text(json.dumps({"value": value, "expires_at": _t.time() + ttl}))


def make_key(prefix: str, *args: Any) -> str:
    raw = json.dumps([prefix, *args], sort_keys=True, default=str)
    return f"{prefix}:{hashlib.sha256(raw.encode()).hexdigest()[:16]}"
