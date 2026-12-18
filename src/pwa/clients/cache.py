"""簡易執行期 TTL 快取，減少重複呼叫中央氣象署與環境部開放資料 API。"""

from __future__ import annotations

import threading
import time
from typing import Any


class TTLCache:
    """執行緒安全之記憶體 TTL 快取。"""

    def __init__(self) -> None:
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        """若快取存在且未過期則回傳資料，否則回傳 None。"""
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now >= expires_at:
                del self._store[key]
                return None
            return value

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        """寫入快取並指定存活秒數。"""
        expires_at = time.monotonic() + max(1, ttl_seconds)
        with self._lock:
            self._store[key] = (expires_at, value)

    def clear(self) -> None:
        """清除所有快取項目。"""
        with self._lock:
            self._store.clear()


_GLOBAL_CACHE = TTLCache()


def get_shared_cache() -> TTLCache:
    """取得全應用程式共用之 API 快取實例。"""
    return _GLOBAL_CACHE
