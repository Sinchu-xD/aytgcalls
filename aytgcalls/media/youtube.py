"""YouTube (and yt-dlp supported sites) stream resolution with aytube and YouTubeMusic.

Prioritizes the high-performance ``aytube`` package (developed by Abhishek Thakur) for
instant, pure-Python stream extraction without yt-dlp binary overhead.
Falls back to ``YouTubeMusic`` (yt-dlp) if needed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shutil
import sys
import tempfile
from urllib.parse import urlparse

from ..exceptions import MediaSourceError
from ..types import AudioSource, SourceKind
from .cache import get_resolution_cache
from .yt_fast import fast_youtube_extract, fast_youtube_search

logger = logging.getLogger("media.youtube")

__all__ = [
    "resolve_url",
    "resolve_aytube",
    "search_aytube",
    "is_youtube_url",
    "is_ytdlp_url",
    "is_youtube_query",
    "AYTUBE_AVAILABLE",
    "YOUTUBE_MUSIC_AVAILABLE",
]

#: Well-known domains that aytube / YouTubeMusic / yt-dlp can handle.
_YT_DOMAINS: frozenset[str] = frozenset(
    {
        "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
        "youtube-nocookie.com", "www.youtube-nocookie.com",
        "vimeo.com", "www.vimeo.com", "player.vimeo.com",
        "soundcloud.com", "www.soundcloud.com", "on.soundcloud.com",
        "twitch.tv", "www.twitch.tv", "m.twitch.tv",
        "dailymotion.com", "www.dailymotion.com", "dai.ly",
        "streamable.com", "www.streamable.com",
        "bilibili.com", "www.bilibili.com",
        "tiktok.com", "www.tiktok.com",
        "instagram.com", "www.instagram.com",
        "twitter.com", "x.com", "www.twitter.com", "www.x.com",
        "facebook.com", "www.facebook.com", "fb.watch",
        "reddit.com", "www.reddit.com", "v.redd.it",
        "streamtape.com", "streamsb.net", "dood.to", "dood.watch",
        "mixdrop.co", "upstream.to",
        "jiosaavn.com", "www.jiosaavn.com", "saavn.com", "www.saavn.com",
    }
)
_YOUTUBE_HOSTS = frozenset({"youtube.com", "m.youtube.com", "youtu.be", "youtube-nocookie.com"})


def _cookie_path() -> str | None:
    """Return a cookie file path if one exists."""
    candidates = [
        os.environ.get("AYTG_COOKIES_FILE", ""),
        os.environ.get("YOUTUBE_COOKIES_FILE", ""),
        os.environ.get("AYTUBE_COOKIES_FILE", ""),
        os.path.join(os.getcwd(), "cookies.txt"),
        os.path.join(os.getcwd(), "cookies_file"),
        os.path.expanduser("~/.config/aytube/cookies_file"),
        os.path.expanduser("~/.config/aytube/cookies.txt"),
        os.path.join(tempfile.gettempdir(), "aytgcalls_cookies.txt"),
    ]
    for path in candidates:
        if path and os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
    return None


def AYTUBE_AVAILABLE() -> bool:
    """Return True if the aytube package is installed."""
    try:
        import aytube  # noqa: F401
        return True
    except ImportError:
        return False


def _find_ytdlp() -> str | None:
    sibling = os.path.join(os.path.dirname(sys.executable), "yt-dlp")
    return sibling if os.path.isfile(sibling) else shutil.which("yt-dlp")


def _js_runtime_args() -> list[str]:
    for name in ("deno", "node", "nodejs", "bun"):
        if shutil.which(name) is not None:
            rt = "node" if name == "nodejs" else name
            return ["--js-runtimes", rt, "--remote-components", "ejs:github"]
    return []


async def _ytdlp_cli_extract(
    target: str, *, audio_only: bool = True, cookies: str | None = None
) -> tuple[str | None, str | None]:
    """Extract ``(direct_url, title)`` via yt-dlp CLI, enabling JS runtime EJS when available."""
    binary = _find_ytdlp()
    if binary is None:
        return None, None
    fmt = "bestaudio/best" if audio_only else "best[ext=mp4]/best"
    base_cmd = [binary, "-4", "-f", fmt, "--no-playlist", "--print", "title", "--get-url"]
    if any(
        tok in target.lower()
        for tok in ("youtube.com", "youtu.be", "youtube-nocookie.com", "ytsearch")
    ):
        base_cmd += [
            "--extractor-args",
            "youtube:player_client=tv_samsung;player_skip=webpage,configs",
        ]
    base_cmd += _js_runtime_args()
    if cookies:
        base_cmd += ["--cookies", cookies]
    base_cmd.append(target)
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *base_cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=25.0)
        if proc.returncode == 0 and stdout:
            lines = [ln.strip() for ln in stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
            if len(lines) >= 2 and lines[-1].startswith("http"):
                return lines[-1], lines[0]
            if len(lines) == 1 and lines[0].startswith("http"):
                return lines[0], None
    except Exception as exc:
        logger.debug("yt-dlp CLI extraction failed for %r: %s", target, exc)
    finally:
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.communicate()
    return None, None


def YOUTUBE_MUSIC_AVAILABLE() -> bool:
    """Return True if the YouTubeMusic package or yt-dlp binary is available."""
    try:
        import YouTubeMusic  # noqa: F401
        return True
    except ImportError:
        return _find_ytdlp() is not None


def _hostname(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def is_youtube_url(url: str) -> bool:
    """Return whether the URL belongs to a YouTube host."""
    return _hostname(url) in _YOUTUBE_HOSTS


def is_ytdlp_url(url: str) -> bool:
    """Return whether the URL belongs to a supported extractor host."""
    host = _hostname(url)
    return host in _YT_DOMAINS or f"www.{host}" in _YT_DOMAINS


def is_youtube_query(source: str) -> bool:
    """Return True if source is a YouTube search prefix like 'yt:...' or 'youtube:...'."""
    if not isinstance(source, str):
        return False
    lower = source.lower()
    return lower.startswith("yt:") or lower.startswith("youtube:")


async def resolve_aytube(
    url: str,
    *,
    audio_only: bool = True,
    cache_ttl: float | None = None,
    include_title: bool = True,
    use_fast: bool = True,
) -> AudioSource | None:
    """Extract a direct stream using the fast Innertube/Node solver or ``aytube`` (with TTL cache)."""
    cache_key = f"aytube:{int(use_fast)}:{int(audio_only)}:{url}"
    cache = get_resolution_cache()
    if (cached := cache.get(cache_key)) is not None:
        return cached

    cookies = _cookie_path()
    fast_res = None
    if use_fast:
        fast_res = await fast_youtube_extract(
            url, audio_only=audio_only, cookies_file=cookies, include_title=include_title
        )
    if fast_res is not None:
        fast_url, fast_title = fast_res
        parsed_fast = urlparse(fast_url)
        if not parsed_fast.path.endswith((".m3u8", ".mpd")):
            logger.info("Resolved via fast Innertube/Node: %r -> %s", url, fast_title)
            source = AudioSource(
                uri=fast_url,
                kind=SourceKind.URL,
                title=fast_title,
                start_at=0.0,
                byte_offset=0,
            )
            cache.put(cache_key, source, ttl=cache_ttl)
            return source

    if not AYTUBE_AVAILABLE():
        return None

    import aytube

    loop = asyncio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lambda: aytube.get_stream_url(url, audio_only=audio_only, cookies_file=cookies),
        )
        if not result or not result.url:
            return None

        # Reject HLS/DASH manifests
        parsed = urlparse(result.url)
        if parsed.path.endswith((".m3u8", ".mpd")):
            return None

        logger.info("Resolved via aytube: %r -> %s", url, result.title)
        source = AudioSource(
            uri=result.url,
            kind=SourceKind.URL,
            title=result.title or None,
            start_at=0.0,
            byte_offset=0,
        )
        cache.put(cache_key, source, ttl=cache_ttl)
        return source
    except Exception as exc:
        logger.debug("aytube failed to resolve %r: %s", url, exc)
        return None


async def _finish_search_hit(
    url: str,
    title: str | None,
    *,
    audio_only: bool,
    cache_ttl: float | None,
    use_fallbacks: bool = True,
) -> AudioSource | None:
    source = await resolve_aytube(
        url, audio_only=audio_only, cache_ttl=cache_ttl, include_title=(not title),
        use_fast=use_fallbacks,
    )
    if source is None and use_fallbacks:
        source = await resolve_url(url, audio_only=audio_only, cache_ttl=cache_ttl)
    if source is not None and title and not source.title:
        from dataclasses import replace

        source = replace(source, title=title)
    return source


async def search_aytube(
    query: str, *, audio_only: bool = True, cache_ttl: float | None = None,
    use_fallbacks: bool = True,
) -> AudioSource | None:
    """Search YouTube via fast Innertube (or ``aytube`` fallback) and resolve the top result."""
    clean_query = query
    for prefix in ("yt:", "youtube:", "YT:", "YOUTUBE:"):
        if clean_query.startswith(prefix):
            clean_query = clean_query[len(prefix):].strip()
            break

    cache_key = f"ytsearch:{int(use_fallbacks)}:{int(audio_only)}:{clean_query.lower()}"
    cache = get_resolution_cache()
    if (cached := cache.get(cache_key)) is not None:
        return cached

    fast_hit = await fast_youtube_search(clean_query) if use_fallbacks else None
    if fast_hit is not None:
        _, url, title = fast_hit
        source = await _finish_search_hit(url, title, audio_only=audio_only, cache_ttl=cache_ttl)
        if source is not None:
            cache.put(cache_key, source, ttl=cache_ttl)
            return source

    if AYTUBE_AVAILABLE():
        import aytube

        loop = asyncio.get_running_loop()
        try:
            results = await loop.run_in_executor(None, aytube.search, clean_query)
            if results:
                top = results[0]
                url = top.get("url") or f"https://www.youtube.com/watch?v={top.get('video_id')}"
                title = top.get("title")
                source = await _finish_search_hit(
                    url, title, audio_only=audio_only, cache_ttl=cache_ttl,
                    use_fallbacks=use_fallbacks,
                )
                if source is not None:
                    cache.put(cache_key, source, ttl=cache_ttl)
                    return source
        except Exception as exc:
            logger.warning("aytube search failed for %r: %s", clean_query, exc)

    if not use_fallbacks:
        return None
    direct_url, title = await _ytdlp_cli_extract(
        f"ytsearch1:{clean_query}", audio_only=audio_only, cookies=_cookie_path()
    )
    if direct_url and not urlparse(direct_url).path.endswith((".m3u8", ".mpd")):
        source = AudioSource(
            uri=direct_url, kind=SourceKind.URL, title=title or clean_query, start_at=0.0, byte_offset=0
        )
        cache.put(cache_key, source, ttl=cache_ttl)
        return source
    return None


async def _youtube_music_url(url: str, cookies: str | None) -> str | None:
    try:
        from YouTubeMusic import get_stream

        direct_url: str | None = await get_stream(url, cookies)
    except ImportError:
        return None
    except Exception as exc:
        logger.debug("YouTubeMusic could not resolve %r: %s", url, exc)
        return None
    if direct_url and not urlparse(direct_url).path.endswith((".m3u8", ".mpd")):
        return direct_url
    return None


async def resolve_url(
    url: str, *, audio_only: bool = True, cache_ttl: float | None = None
) -> AudioSource | None:
    """Resolve a YouTube / streaming URL to a direct playable source (with TTL cache).

    Prioritizes ``aytube`` for YouTube domains, falling back to ``YouTubeMusic`` / ``yt-dlp``.
    """
    cache_key = f"url:{int(audio_only)}:{url}"
    cache = get_resolution_cache()
    if (cached := cache.get(cache_key)) is not None:
        return cached

    is_yt = is_youtube_url(url)
    if is_yt:
        source = await resolve_aytube(url, audio_only=audio_only, cache_ttl=cache_ttl)
        if source is not None:
            cache.put(cache_key, source, ttl=cache_ttl)
            return source

    direct_url: str | None = None
    extracted_title: str | None = None
    resolver_name = "yt-dlp"
    cookies = _cookie_path()
    if is_yt and audio_only:
        direct_url = await _youtube_music_url(url, cookies)
        if direct_url:
            resolver_name = "YouTubeMusic"

    if not direct_url:
        direct_url, extracted_title = await _ytdlp_cli_extract(
            url, audio_only=audio_only, cookies=cookies
        )
        if not direct_url:
            logger.debug("YouTubeMusic/yt-dlp could not resolve %r", url)
            return None

    parsed = urlparse(direct_url)
    if parsed.path.endswith((".m3u8", ".mpd")):
        logger.error("%s returned an HLS/DASH manifest for %r: %s — rejecting", resolver_name, url, parsed.path)
        raise MediaSourceError(
            f"Resolved URL is an HLS/DASH manifest, not a direct audio stream: {direct_url}"
        )

    logger.info("Resolved via %s %r -> direct stream URL (%s)", resolver_name, url, parsed.hostname)

    source = AudioSource(
        uri=direct_url,
        kind=SourceKind.URL,
        title=extracted_title,
        start_at=0.0,
        byte_offset=0,
    )
    cache.put(cache_key, source, ttl=cache_ttl)
    return source
