"""Offline expected-behavior checks for findings in the AyCalls audit."""

import asyncio
import wave
from contextlib import suppress
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from aytgcalls import AyClient, CallConfig, GroupCall, GroupCallFactory
from aytgcalls.adapters import HydrogramAdapter, TelethonAdapter
from aytgcalls.exceptions import ExtractorError, GroupCallNotFound, InvalidAudioSource
from aytgcalls.media.buffer import PcmRingBuffer
from aytgcalls.types import AudioSource, SourceKind

pytestmark = pytest.mark.asyncio


def bare_client():
    return SimpleNamespace(name="audit", me=SimpleNamespace(id=1, is_bot=False))


@pytest.fixture
def short_wav(tmp_path):
    filename = tmp_path / "short.wav"
    with wave.open(str(filename), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes(b"\x28\x00\x28\x00" * 2400)
    return filename


async def test_short_audio_is_delivered_below_prefetch_threshold(short_wav):
    group_call = GroupCall(bare_client(), -1001)
    player = group_call.player
    try:
        await player.play(short_wav)
        for _ in range(12):
            await group_call._track.recv()
        assert group_call.stats.frames_encoded >= 3, (
            f"sent {group_call.stats.frames_encoded} frames and "
            f"buffered {player._buffer.size} at {player.config.prefetch_ms} ms prefetch"
        )
    finally:
        await group_call.leave()


async def test_failed_joins_release_call_capacity(monkeypatch):
    async def join(call, *args, **kwargs):
        if call.chat_id == -1001:
            raise GroupCallNotFound("offline simulated absent call")

    monkeypatch.setattr(GroupCall, "join", join)
    factory = GroupCallFactory(bare_client(), config=CallConfig(max_concurrent_calls=1))
    try:
        with pytest.raises(GroupCallNotFound):
            await factory.get_or_create(-1001)
        assert len(factory.calls) == 0, f"failed join left cached calls {list(factory.calls)}"
        await factory.get_or_create(-1002)
    finally:
        await factory.leave_all()


async def test_source_error_does_not_leave_join_running(monkeypatch, tmp_path):
    group_call = GroupCall(bare_client(), -1001)
    release = asyncio.Event()
    finished_joining = asyncio.Event()

    async def join(*args, **kwargs):
        await release.wait()
        group_call._joined.set()
        finished_joining.set()

    monkeypatch.setattr(group_call, "join", join)
    try:
        with pytest.raises(InvalidAudioSource):
            await group_call.play(tmp_path / "missing.wav")
        release.set()
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(finished_joining.wait(), timeout=0.1)
        assert not finished_joining.is_set(), "join completed after play raised InvalidAudioSource"
    finally:
        release.set()
        await group_call.leave()


async def test_repeat_start_preserves_call_registry():
    client = AyClient(bare_client())
    existing = None
    try:
        await client.start()
        existing = client._factory.create(-1001)
        await client.start()
        assert client.active_calls.get(-1001) is existing, "second start replaced the call registry"
    finally:
        await client.stop()
        if existing is not None:
            await existing.leave()


async def test_hydrogram_main_discovery_uses_hydrogram_types():
    import hydrogram

    raw = hydrogram.raw
    client = SimpleNamespace(
        resolve_peer=AsyncMock(
            return_value=raw.types.InputPeerChannel(
                channel_id=1,
                access_hash=2,
            )
        ),
        invoke=AsyncMock(
            return_value=SimpleNamespace(
                full_chat=SimpleNamespace(
                    call=raw.types.InputGroupCall(id=3, access_hash=4),
                )
            )
        ),
    )
    adapter = HydrogramAdapter(client)
    assert (await adapter.discover_call(-1001, enrich=False)).input_call.id == 3


async def test_telethon_routes_late_connection_updates():
    from telethon.tl import types

    class LocalClient:
        def add_event_handler(self, callback, event):
            self.callback = callback

        def remove_event_handler(self, callback, event):
            self.callback = None

    client = LocalClient()
    adapter = TelethonAdapter(client)
    receiver = AsyncMock()
    adapter.subscribe_updates(42, receiver)
    try:
        update = types.UpdateGroupCallConnection(params=types.DataJSON(data="{}"))
        await client.callback(update)
        assert receiver.await_count == 1, "the only active call missed a connection update"
    finally:
        adapter.unsubscribe_updates(42, receiver)


async def test_auto_pause_counts_listeners_across_delta_updates(monkeypatch):
    group_call = GroupCall(
        bare_client(),
        -1001,
        config=CallConfig(auto_pause_when_empty=True),
    )
    pause = AsyncMock()
    monkeypatch.setattr(GroupCall, "is_playing", property(lambda self: True))
    monkeypatch.setattr(group_call, "pause", pause)

    def listener(user_id, *, left=False):
        return SimpleNamespace(peer=SimpleNamespace(user_id=user_id), left=left)

    try:
        await group_call._maybe_auto_pause_when_empty([listener(2), listener(3)])
        await group_call._maybe_auto_pause_when_empty([listener(2, left=True)])
        pause.assert_not_awaited()
    finally:
        await group_call.leave()


async def test_extractor_fallback_config_applies_to_play(monkeypatch):
    from aytgcalls.media import extractors

    legacy_search = AsyncMock(
        return_value=AudioSource(
            uri="https://example.test/audio.mp3",
            kind=SourceKind.URL,
        )
    )
    monkeypatch.setattr(extractors, "search_aytube", legacy_search)
    group_call = GroupCall(
        bare_client(),
        -1001,
        config=CallConfig(extractor_fallbacks={"yt:": ("yt_dlp",)}),
    )
    monkeypatch.setattr(group_call.player, "_restart_from", AsyncMock())
    configured = AsyncMock(return_value=(None, None))
    monkeypatch.setattr(extractors, "_ytdlp_cli_extract", configured)
    try:
        with pytest.raises(ExtractorError, match="Configured backends: yt_dlp"):
            await group_call.player.play("yt:local audit query")
    finally:
        await group_call.leave()
    legacy_search.assert_not_awaited()
    configured.assert_awaited_once()


async def test_read_into_failure_preserves_frame_and_capacity():
    ring = PcmRingBuffer(capacity_ms=40, prefetch_ms=20, frame_bytes=4)
    await ring.write(b"abcd")
    with pytest.raises((ValueError, BufferError)):
        ring.read_into(bytearray(2))
    assert ring.size == 1
    assert ring.read_nowait() == b"abcd"
    assert ring.try_write(b"abcd") and ring.try_write(b"efgh")


async def test_simultaneous_requests_for_same_chat_share_join(monkeypatch):
    entered_connect = asyncio.Event()
    release_connect = asyncio.Event()
    assistant = bare_client()
    factory = GroupCallFactory(assistant)
    call = factory.create(-1001)

    async def connect(*args, **kwargs):
        entered_connect.set()
        await release_connect.wait()

    monkeypatch.setattr(call, "_connect", connect)
    monkeypatch.setattr(call, "_subscribe_updates", lambda: None)
    monkeypatch.setattr(call, "_unsubscribe_updates", lambda: None)
    monkeypatch.setattr(
        call._adapter,
        "discover_call",
        AsyncMock(return_value=SimpleNamespace(input_call=SimpleNamespace(id=1))),
    )
    monkeypatch.setattr(call._adapter, "leave_group_call", AsyncMock())

    first = asyncio.create_task(factory.get_or_create(-1001))
    await asyncio.wait_for(entered_connect.wait(), timeout=5)
    second = asyncio.create_task(factory.get_or_create(-1001))
    await asyncio.sleep(0)
    release_connect.set()
    try:
        results = await asyncio.gather(first, second, return_exceptions=True)
        assert results == [call, call], results
    finally:
        await factory.leave_all()
