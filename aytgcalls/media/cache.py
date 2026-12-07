"""Bounded TTL cache for resolved stream URLs (YouTube, JioSaavn, etc.).

Avoids repeating 1–3s external stream extraction when the same track or query is
requested again within the link's validity window.
"""

from __future__ import annotations

import collections
import time
from dataclasses import replace

from ..types import AudioSource

__all__ = ["ResolutionCache", "get_resolution_cache"]


class ResolutionCache:
    """In-memory LRU + TTL cache mapping raw queries/URLs to resolved :class:`AudioSource`."""

    def __init__(self, *, maxsize: int = 512, default_ttl: float = 900.0) -> None:
        self._maxsize = max(1, maxsize)
        self._default_ttl = max(0.0, default_ttl)
        self._entries: collections.OrderedDict[str, tuple[float, AudioSource]] = (
            collections.OrderedDict()
        )
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> AudioSource | None:
        """Return a fresh copy of the cached :class:`AudioSource`, or ``None`` if expired/missing."""
        if self._default_ttl <= 0:
            self.misses += 1
            return None
        entry = self._entries.get(key)
        if entry is None:
            self.misses += 1
            return None
        expires_at, source = entry
        if time.monotonic() >= expires_at:
            self._entries.pop(key, None)
            self.misses += 1
            return None
        self._entries.move_to_end(key)
        self.hits += 1
        # Give each caller a distinct AudioSource id so player tracking stays independent.
        return replace(source, id=AudioSource(uri=source.uri, kind=source.kind).id)

    def put(self, key: str, source: AudioSource, *, ttl: float | None = None) -> None:
        effective_ttl = self._default_ttl if ttl is None else max(0.0, ttl)
        if effective_ttl <= 0:
            return
        self._entries[key] = (time.monotonic() + effective_ttl, source)
        self._entries.move_to_end(key)
        while len(self._entries) > self._maxsize:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        return len(self._entries)


_GLOBAL_CACHE = ResolutionCache()


def get_resolution_cache() -> ResolutionCache:
    """Return the process-wide stream resolution cache."""
    return _GLOBAL_CACHE
