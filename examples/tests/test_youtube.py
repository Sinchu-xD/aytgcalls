from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from aytgcalls.media import youtube
from aytgcalls.media.youtube import (
    AYTUBE_AVAILABLE,
    is_youtube_query,
    is_youtube_url,
    is_ytdlp_url,
    resolve_url,
    search_aytube,
)
from aytgcalls.types import AudioSource, SourceKind


def test_aytube_availability():
    pytest.importorskip("aytube")
    assert AYTUBE_AVAILABLE() is True


def test_youtube_url_detection():
    assert is_youtube_url("https://www.youtube.com/watch?v=1-xGerv5FOk")
    assert is_youtube_url("https://youtu.be/1-xGerv5FOk")
    assert is_ytdlp_url("https://www.youtube.com/watch?v=1-xGerv5FOk")
    assert not is_youtube_url("https://example.com/audio.mp3")


def test_youtube_query_detection():
    assert is_youtube_query("yt:Alone Alan Walker")
    assert is_youtube_query("youtube:Faded")
    assert is_youtube_query("YT:Believer")
    assert not is_youtube_query("saavn:Kesariya")
    assert not is_youtube_query("https://example.com/test.mp3")


@pytest.mark.skipif(
    os.environ.get("AYTGCALLS_LIVE_PROVIDERS") != "1",
    reason="requires live YouTube access",
)
async def test_live_search_aytube_resolution():
    source = await search_aytube("yt:Alone Alan Walker")
    assert source is not None
    assert isinstance(source, AudioSource)
    assert source.kind is SourceKind.URL
    assert "Alone" in (source.title or "")
    assert source.uri.startswith("http")


@pytest.mark.skipif(
    os.environ.get("AYTGCALLS_LIVE_PROVIDERS") != "1",
    reason="requires live YouTube access",
)
async def test_live_resolve_url():
    source = await resolve_url("https://www.youtube.com/watch?v=1-xGerv5FOk")
    assert source is not None
    assert isinstance(source, AudioSource)
    assert source.kind is SourceKind.URL
    assert source.uri.startswith("http")


async def test_search_aytube_resolution(monkeypatch):
    module = SimpleNamespace(
        search=lambda query: [
            {"url": "https://www.youtube.com/watch?v=1-xGerv5FOk", "title": "Alone"}
        ],
        get_stream_url=lambda *args, **kwargs: SimpleNamespace(
            url="https://cdn.example.test/music.mp3",
            title="Alone",
        ),
    )
    monkeypatch.setattr(youtube, "AYTUBE_AVAILABLE", lambda: True)
    monkeypatch.setitem(sys.modules, "aytube", module)
    fast = AsyncMock(return_value=None)
    monkeypatch.setattr(youtube, "fast_youtube_search", fast)
    source = await search_aytube("yt:Offline Alone", use_fallbacks=False)
    assert source is not None and source.kind is SourceKind.URL
    assert source.title == "Alone"
    fast.assert_not_awaited()


async def test_resolve_url(monkeypatch):
    monkeypatch.setattr(youtube, "resolve_aytube", AsyncMock(return_value=None))
    broken = SimpleNamespace(get_stream=AsyncMock(side_effect=RuntimeError("offline failure")))
    monkeypatch.setitem(sys.modules, "YouTubeMusic", broken)
    dlp = AsyncMock(return_value=("https://cdn.example.test/music.mp3", "Offline song"))
    monkeypatch.setattr(youtube, "_ytdlp_cli_extract", dlp)
    url = "https://www.youtube.com/watch?v=mockVID0001"
    source = await resolve_url(url)
    assert source is not None and source.uri == "https://cdn.example.test/music.mp3"
    dlp.assert_awaited_once()


async def test_explicit_video_query_uses_configured_backend(monkeypatch):
    from aytgcalls import CallConfig, GroupCall
    from aytgcalls.media import extractors

    dlp = AsyncMock(return_value=("https://cdn.example.test/video.mp4", "Video"))
    monkeypatch.setattr(extractors, "_ytdlp_cli_extract", dlp)
    call = GroupCall(
        SimpleNamespace(), config=CallConfig(extractor_fallbacks={"yt:": ("yt_dlp",)}),
    )
    try:
        source = await call.player._resolve_video_source("yt:Offline video query")
        assert source.uri == "https://cdn.example.test/video.mp4"
        assert dlp.call_args.args == ("ytsearch1:Offline video query",)
        assert dlp.call_args.kwargs["audio_only"] is False
    finally:
        await call.leave()
