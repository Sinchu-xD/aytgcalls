"""Pluggable media extractor registry with configurable fallback chains."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

from ..config import DEFAULT_YOUTUBE_BACKENDS
from ..exceptions import ExtractorError
from ..logger import get_logger
from ..types import AudioSource, SourceKind
from .cache import get_resolution_cache
from .saavn import is_saavn_source, resolve_saavn
from .source import validate_source
from .youtube import (
    _cookie_path,
    _youtube_music_url,
    _ytdlp_cli_extract,
    is_youtube_query,
    is_youtube_url,
    is_ytdlp_url,
    resolve_aytube,
    search_aytube,
)
from .yt_fast import fast_youtube_extract, fast_youtube_search

logger = get_logger("media.extractors")

ExtractorCallable = Callable[[str], Awaitable[str | AudioSource | None] | str | AudioSource | None]

__all__ = [
    "BaseExtractor",
    "FunctionExtractor",
    "YouTubeExtractor",
    "SaavnExtractor",
    "ExtractorRegistry",
    "ExtractorCallable",
]


class BaseExtractor(ABC):
    """Contract for modular URL/query resolvers (e.g. ``yt:``, ``saavn:``, custom prefixes)."""

    name: str = "base"
    prefixes: tuple[str, ...] = ()

    def supports(self, source: str) -> bool:
        """Return ``True`` if this extractor handles ``source``."""
        lowered = source.strip().lower()
        return any(lowered.startswith(p.lower()) for p in self.prefixes)

    @abstractmethod
    async def extract(
        self,
        source: str,
        *,
        audio_only: bool = True,
        cache_ttl: float = 900.0,
    ) -> AudioSource | None:
        """Resolve ``source`` to a playable :class:`AudioSource` or return ``None``."""


class FunctionExtractor(BaseExtractor):
    """Wraps a user-supplied sync/async callback registered via ``@client.extractor``."""

    def __init__(self, prefix: str, fn: ExtractorCallable, *, name: str | None = None) -> None:
        normalized = prefix if prefix.endswith(":") else f"{prefix}:"
        self.prefixes = (normalized, prefix)
        self.name = name or f"custom:{normalized}"
        self._fn = fn

    def supports(self, source: str) -> bool:
        lowered = source.strip().lower()
        return lowered.startswith(self.prefixes[0].lower())

    async def extract(
        self,
        source: str,
        *,
        audio_only: bool = True,
        cache_ttl: float = 900.0,
    ) -> AudioSource | None:
        result = self._fn(source)
        if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
            result = await result
        if result is None:
            return None
        if isinstance(result, AudioSource):
            return result
        return validate_source(str(result))


class SaavnExtractor(BaseExtractor):
    """Built-in extractor for ``saavn:`` queries and JioSaavn URLs."""

    name = "saavn"
    prefixes = ("saavn:", "jiosaavn:")

    def supports(self, source: str) -> bool:
        return is_saavn_source(source)

    async def extract(
        self,
        source: str,
        *,
        audio_only: bool = True,
        cache_ttl: float = 900.0,
    ) -> AudioSource | None:
        resolved = await resolve_saavn(source, cache_ttl=cache_ttl)
        if resolved is None:
            raise ExtractorError(f"Could not resolve JioSaavn track: {source!r}")
        return resolved


class YouTubeExtractor(BaseExtractor):
    """Configurable YouTube/media extractor supporting fallback chains."""

    name = "youtube"
    prefixes = ("yt:", "youtube:")

    def __init__(self, fallback_chain: tuple[str, ...] = DEFAULT_YOUTUBE_BACKENDS) -> None:
        self.fallback_chain = fallback_chain

    def supports(self, source: str) -> bool:
        return is_youtube_query(source) or is_ytdlp_url(source)

    async def extract(
        self,
        source: str,
        *,
        audio_only: bool = True,
        cache_ttl: float = 900.0,
        fallback_chain: tuple[str, ...] | None = None,
    ) -> AudioSource | None:
        chain = self.fallback_chain if fallback_chain is None else fallback_chain
        cache_key = f"youtube:{chain!r}:{audio_only}:{source}"
        cache = get_resolution_cache()
        if cache_ttl > 0 and (cached := cache.get(cache_key)) is not None:
            return cached

        query = source.split(":", 1)[1].strip() if is_youtube_query(source) else None
        for backend in chain:
            try:
                resolved = await self._resolve_backend(
                    backend, source, query, audio_only=audio_only, cache_ttl=cache_ttl,
                )
            except Exception:
                logger.debug("YouTube backend %s failed for %r", backend, source, exc_info=True)
                continue
            if resolved is not None:
                cache.put(cache_key, resolved, ttl=cache_ttl)
                return resolved
        kind = "query" if query is not None else "URL"
        raise ExtractorError(
            f"Could not resolve YouTube {kind}: {source!r}. "
            f"Configured backends: {', '.join(chain) or '(none)'}."
        )

    async def _resolve_backend(
        self,
        backend: str,
        source: str,
        query: str | None,
        *,
        audio_only: bool,
        cache_ttl: float,
    ) -> AudioSource | None:
        cookies = _cookie_path()
        url: str | None
        if query is None and not is_youtube_url(source) and backend not in ("yt_dlp", "yt-dlp"):
            return None
        if backend == "yt_fast":
            title = None
            if query is not None:
                hit = await fast_youtube_search(query)
                if hit is None:
                    return None
                _, source, title = hit
            result = await fast_youtube_extract(
                source, audio_only=audio_only, cookies_file=cookies, include_title=title is None,
            )
            if result is None:
                return None
            url, stream_title = result
            title = stream_title or title
        elif backend == "aytube":
            if query is not None:
                return await search_aytube(
                    source, audio_only=audio_only, cache_ttl=cache_ttl, use_fallbacks=False,
                )
            return await resolve_aytube(
                source, audio_only=audio_only, cache_ttl=cache_ttl, use_fast=False,
            )
        elif backend == "youtube_music":
            if query is not None or not audio_only:
                return None
            url, title = await _youtube_music_url(source, cookies), None
        elif backend in ("yt_dlp", "yt-dlp"):
            url, title = await _ytdlp_cli_extract(
                source if query is None else f"ytsearch1:{query}",
                audio_only=audio_only, cookies=cookies,
            )
        else:
            raise ValueError(f"Unknown YouTube backend {backend!r}")

        if url and not urlparse(url).path.endswith((".m3u8", ".mpd")):
            return AudioSource(uri=url, kind=SourceKind.URL, title=title or query)
        return None


class ExtractorRegistry:
    """Registry managing custom user extractors + built-in fallback extractors."""

    def __init__(
        self,
        *,
        fallback_chains: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self._custom: list[BaseExtractor] = []
        self._fallback_chains = dict(fallback_chains or {})
        yt_chain = self._fallback_chains.get("yt:", DEFAULT_YOUTUBE_BACKENDS)
        self._builtins: list[BaseExtractor] = [
            SaavnExtractor(),
            YouTubeExtractor(fallback_chain=yt_chain),
        ]

    def register(
        self,
        prefix_or_extractor: str | BaseExtractor,
        fn: ExtractorCallable | None = None,
        *,
        name: str | None = None,
    ) -> None:
        """Register a :class:`BaseExtractor` instance or prefix callable."""
        if isinstance(prefix_or_extractor, BaseExtractor):
            self._custom.insert(0, prefix_or_extractor)
            return
        if fn is None:
            raise ValueError("Provide an extractor function when registering by prefix.")
        self._custom.insert(0, FunctionExtractor(prefix_or_extractor, fn, name=name))

    def decorator(self, prefix: str, *, name: str | None = None) -> Callable[[ExtractorCallable], ExtractorCallable]:
        """Return a decorator registering ``fn`` for ``prefix`` (e.g. ``'spotify:'``)."""

        def _wrap(fn: ExtractorCallable) -> ExtractorCallable:
            self.register(prefix, fn, name=name)
            return fn

        return _wrap

    @property
    def registered_prefixes(self) -> tuple[str, ...]:
        prefixes: list[str] = []
        for ext in (*self._custom, *self._builtins):
            if ext.prefixes:
                prefixes.append(ext.prefixes[0])
        return tuple(prefixes)

    async def resolve_query(
        self,
        query: str,
        *,
        audio_only: bool = True,
        cache_ttl: float = 900.0,
    ) -> AudioSource | None:
        """Try registered custom extractors first, then built-in extractors."""
        for extractor in (*self._custom, *self._builtins):
            if extractor.supports(query):
                if isinstance(extractor, YouTubeExtractor):
                    chain = self._fallback_chains.get("yt:", extractor.fallback_chain)
                    return await extractor.extract(
                        query,
                        audio_only=audio_only,
                        cache_ttl=cache_ttl,
                        fallback_chain=chain,
                    )
                try:
                    resolved = await extractor.extract(
                        query, audio_only=audio_only, cache_ttl=cache_ttl
                    )
                except ExtractorError:
                    raise
                except Exception as exc:
                    raise ExtractorError(
                        f"Extractor {extractor.name!r} failed for {query!r}: {exc}"
                    ) from exc
                if resolved is None:
                    raise ExtractorError(
                        f"Extractor {extractor.name!r} returned no stream for {query!r}"
                    )
                return resolved
        return None
