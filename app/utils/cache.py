"""Minimal in-process TTL cache with prefix invalidation.

Bounded: expired entries are swept on every set, and insertion past
`max_size` evicts soonest-expiring entries first (I2).
"""
import time
from threading import Lock


class TTLCache:
    def __init__(self, ttl_seconds: float, max_size: int = 500):
        self.ttl = ttl_seconds
        self.max_size = max_size
        self._store: dict = {}
        self._lock = Lock()

    def set(self, key: str, value) -> None:
        with self._lock:
            now = time.monotonic()
            # sweep expired entries, then evict soonest-expiring past max_size
            expired = [k for k, (_, exp) in self._store.items() if now > exp]
            for k in expired:
                del self._store[k]
            while len(self._store) >= self.max_size:
                soonest = min(self._store, key=lambda k: self._store[k][1])
                del self._store[soonest]
            self._store[key] = (value, now + self.ttl)

    def get(self, key: str):
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, expires_at = entry
            if time.monotonic() > expires_at:
                del self._store[key]
                return None
            return value

    def invalidate(self, prefix: str) -> None:
        with self._lock:
            self._store = {
                k: v for k, v in self._store.items() if not k.startswith(prefix)
            }
