"""Tests for multi-client adapters, zero-copy buffer, watchdog, lookahead, extractors, hooks & stats."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from aytgcalls import (
    AudioQuality,
    AudioSource,
    AyClient,
    AyTgCallsError,
    AytgcallsError,
    BaseClientAdapter,
    BaseExtractor,
    CallConfig,
    CallLimitError,
    DisconnectReason,
    EngineStats,
    ExtractorError,
    ExtractorRegistry,
    HydrogramAdapter,
    KurigramAdapter,
    PyrogramAdapter,
    QueueFullError,
    SourceKind,
    StreamEndReason,
    StreamTimeoutError,
    TelethonAdapter,
    detect_adapter,
)
from aytgcalls.media.buffer import PcmRingBuffer
from aytgcalls.media.metadata import MediaInfo
from aytgcalls.player.player import Player
from aytgcalls.player.queue import TrackQueue
from aytgcalls.telegram.discovery import DiscoveredCall
from aytgcalls.telegram.signaling import JoinResult
from aytgcalls.telegram.updates import CallUpdateEvent
from aytgcalls.transport.track import PcmStreamTrack
from aytgcalls.types import BYTES_PER_FRAME, PlaybackState


class _MockAdapter(BaseClientAdapter):
    """Pure mock MTProto adapter proving adapter isolation without Kurigram/Telethon."""

    client_name = "mock_adapter"

    def __init__(self, chat_id: int = -100999) -> None:
        super().__init__(self)
        self.me = type("Me", (), {"id": 4242, "is_bot": False, "username": "assistant"})()
        self.is_connected = True
        self.chat_id = chat_id
        self.left_calls = 0
        self.updates: list[Any] = []

    async def ensure_started(self) -> None:
        self.is_connected = True

    async def stop_client(self) -> None:
        self.is_connected = False

    async def ensure_user_session(self) -> Any:
        return self.me

    async def resolve_peer(self, chat_id: int | str) -> Any:
        return {"peer": chat_id}

    async def get_full_chat(self, chat_id: int | str) -> Any:
        return {"chat_id": chat_id}

    async def discover_call(
        self,
        chat_id: int | str,
        *,
        auto_start: bool = False,
        start_scheduled: bool = False,
        title: str | None = None,
        enrich: bool = True,
        force_refresh: bool = False,
    ) -> DiscoveredCall:
        return DiscoveredCall(
            input_call=type("Call", (), {"id": 9001, "access_hash": 77})(),
            chat_id=chat_id,
            peer={"peer": chat_id},
        )

    async def join_group_call(self, call: Any, **kwargs: Any) -> JoinResult:
        raise AssertionError("join_group_call not reached in mocked transport tests")

    async def leave_group_call(self, call: Any, source: int) -> Any:
        self.left_calls += 1
        return True

    async def edit_group_call_participant(self, call: Any, **kwargs: Any) -> Any:
        return True

    async def check_group_call(self, call: Any, sources: list[int]) -> list[int]:
        return list(sources)

    async def get_participants(self, call: Any, *, limit: int = 100) -> list[dict[str, Any]]:
        return [{"user_id": 4242, "peer_id": 4242, "peer_type": "user", "muted": False}]

    async def get_join_as_peers(self, peer: Any) -> Any:
        return []

    async def resolve_join_as_peer(self, target_peer: Any, join_as: Any) -> Any:
        return target_peer

    async def resolve_linked_chat(self, chat_id: int | str, *, bot: Any = None) -> int:
        return -100888

    async def ensure_assistant_in_chat(
        self, chat_id: int | str, *, bot: Any = None, force_check: bool = False
    ) -> bool:
        return True

    async def set_title(self, call: Any, title: str) -> Any:
        return True

    async def send_call_message(self, call: Any, text: str, **kwargs: Any) -> Any:
        return True

    async def export_invite(self, call: Any, *, can_self_unmute: bool = False) -> str:
        return "https://t.me/+mock"

    async def toggle_recording(self, call: Any, **kwargs: Any) -> Any:
        return True

    async def toggle_settings(self, call: Any, **kwargs: Any) -> Any:
        return True

    async def discard_group_call(self, call: Any) -> Any:
        return True

    def subscribe_updates(self, call_id: int | None, handler: Any) -> None:
        self.updates.append(handler)

    def unsubscribe_updates(self, call_id: int | None, handler: Any) -> None:
        if handler in self.updates:
            self.updates.remove(handler)

    def invalidate_cache(self, chat_id: int | str | None = None) -> None:
        return None


def test_adapter_autodetection_for_all_frameworks() -> None:
    TelegramClient = type("TelegramClient", (), {"__module__": "telethon.client.telegramclient"})
    HydroClient = type("Client", (), {"__module__": "hydrogram.client"})
    PyroClient = type("Client", (), {"__module__": "pyrogram.client"})
    KuriClient = type("Client", (), {"__module__": "kurigram.client"})

    assert isinstance(detect_adapter(TelegramClient()), TelethonAdapter)
    assert isinstance(detect_adapter(HydroClient()), HydrogramAdapter)
    assert isinstance(detect_adapter(KuriClient()), KurigramAdapter)
    pyro_detected = detect_adapter(PyroClient())
    assert isinstance(pyro_detected, (KurigramAdapter, PyrogramAdapter))

    mock = _MockAdapter()
    assert detect_adapter(mock) is mock


def test_exception_aliases_and_audio_quality_properties() -> None:
    assert AyTgCallsError is AytgcallsError
    assert AudioQuality.LOW.bitrate == 48_000
    assert AudioQuality.HIGH.sample_rate == 48_000
    assert AudioQuality.STUDIO.channels == 2
    cfg = CallConfig(audio_quality=AudioQuality.LOW)
    assert cfg.opus_bitrate == 48_000


async def test_zero_copy_ring_buffer_read_into() -> None:
    buf = PcmRingBuffer(capacity_ms=200, prefetch_ms=20)
    src = b"\x2a" * BYTES_PER_FRAME
    dest = bytearray(BYTES_PER_FRAME)

    await buf.write(src)
    n = buf.read_into(dest)
    assert n == BYTES_PER_FRAME
    assert bytes(dest) == src
    assert buf.read_into(dest) is None


async def test_zero_copy_pcm_stream_track_scratch() -> None:
    payload = b"\x11" * BYTES_PER_FRAME
    called = False

    async def provider_into(dest: bytearray) -> int | None:
        nonlocal called
        if called:
            return None
        called = True
        dest[: len(payload)] = payload
        return len(payload)

    track = PcmStreamTrack()
    track.set_zero_copy_provider(provider_into)
    frame = await track.recv()
    assert bytes(frame.planes[0]) == payload
    assert track.stats.frames_encoded == 1
    track.stop()


async def test_queue_limits_and_full_controls(tone_wav: Path) -> None:
    q = TrackQueue(max_size=2)
    await q.add(tone_wav)
    await q.add(tone_wav)
    with pytest.raises(QueueFullError):
        await q.add(tone_wav)
    assert len(q.get_queue()) == 2
    await q.shuffle()
    await q.move(0, 1)
    removed = await q.remove(0)
    assert removed is not None
    assert len(q.get_queue()) == 1


async def test_custom_extractor_decorator_and_failure_error(tmp_path: Path) -> None:
    local_audio = tmp_path / "dummy.wav"
    local_audio.write_bytes(b"RIFF" + b"\x00" * 64)

    reg = ExtractorRegistry()

    @reg.decorator("spotify:")
    async def resolve_spotify(query: str) -> AudioSource:
        return AudioSource(uri=str(local_audio), kind=SourceKind.FILE, title=query)

    resolved = await reg.resolve_query("spotify:track123")
    assert resolved is not None
    assert resolved.uri == str(local_audio)

    class _LocalPrefixExtractor(BaseExtractor):
        name = "local_prefix"
        prefixes = ("local:",)

        async def extract(
            self,
            source: str,
            *,
            audio_only: bool = True,
            cache_ttl: float = 900.0,
        ) -> AudioSource | None:
            return AudioSource(uri=str(local_audio), kind=SourceKind.FILE, title=source)

    reg.register(_LocalPrefixExtractor())
    resolved_cls = await reg.resolve_query("local:test")
    assert resolved_cls is not None
    assert resolved_cls.title == "local:test"

    @reg.decorator("broken:")
    def fail_broken(_query: str) -> None:
        return None

    with pytest.raises(ExtractorError):
        await reg.resolve_query("broken:bad")


async def test_stall_watchdog_skips_hung_track_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch, tone_wav: Path
) -> None:
    import aytgcalls.player.player as player_mod

    stopped_hung = False

    class _HungDecoder:
        is_running = True

        def __init__(self) -> None:
            self._process = type("Sub", (), {"pid": 99999})()

        async def start(self) -> None:
            return None

        async def read(self, _n: int) -> bytes:
            await asyncio.sleep(5.0)
            return b""

        async def stop(self) -> None:
            nonlocal stopped_hung
            stopped_hung = True
            self.is_running = False

    good_source = AudioSource(uri=str(tone_wav), kind=SourceKind.FILE, title="Good Track")
    hung_source = AudioSource(uri="https://cdn.example/hung.mp3", kind=SourceKind.URL, title="Hung Track")

    real_start = Player._start_decoder

    async def fake_start_decoder(self: Player, src: AudioSource) -> Any:
        if src.title == "Hung Track":
            return _HungDecoder()
        return await real_start(self, src)

    monkeypatch.setattr(player_mod.Player, "_start_decoder", fake_start_decoder)

    errors: list[BaseException] = []
    ended: list[tuple[str, StreamEndReason]] = []
    started: list[str] = []
    empty_fired = asyncio.Event()

    cfg = CallConfig(buffer_ms=200, prefetch_ms=40, stall_timeout=0.12)
    track = PcmStreamTrack()
    player = Player(
        track,
        config=cfg,
        on_track_start=lambda s: started.append(s.display_name),
        on_stream_end=lambda s, r: ended.append((s.display_name, r)),
        on_queue_empty=empty_fired.set,
        on_error=lambda e: errors.append(e),
    )

    try:
        await player.play(hung_source)
        await player.play(good_source, replace=False)

        # Drain track output asynchronously so buffer advances cleanly to Good Track & IDLE
        for _ in range(120):
            await player._provide_frame()  # noqa: SLF001
            await asyncio.sleep(0.015)
            if empty_fired.is_set():
                break

        assert stopped_hung is True
        assert any(isinstance(e, StreamTimeoutError) for e in errors)
        assert ("Hung Track", StreamEndReason.ERROR) in ended
        assert "Good Track" in started
        assert player.process_health()["running"] is False
    finally:
        await player.close()
        track.stop()


async def test_lookahead_prefetch_triggers_before_track_end(
    monkeypatch: pytest.MonkeyPatch, tone_wav: Path
) -> None:
    track = PcmStreamTrack()
    cfg = CallConfig(buffer_ms=200, prefetch_ms=40, lookahead_seconds=18.0, prefetch_next=True)
    player = Player(track, config=cfg)

    prefetched: list[str] = []
    monkeypatch.setattr(
        player,
        "prefetch_source",
        lambda src: prefetched.append(getattr(src, "display_name", str(src))),
    )

    s1 = AudioSource(uri=str(tone_wav), kind=SourceKind.FILE, title="Current")
    s2 = AudioSource(uri="https://example.com/next.mp3", kind=SourceKind.URL, title="NextTrack")
    player._info[s1.id] = MediaInfo(duration=20.0)  # noqa: SLF001
    await player.queue.set_current(s1)
    await player.queue.add(s2)

    player._maybe_lookahead_prefetch(s1, decoded_seconds=1.0)  # noqa: SLF001
    assert prefetched == []

    # Cross into 18s lookahead window (20.0 - 5.0 = 15.0 <= 18.0)
    player._maybe_lookahead_prefetch(s1, decoded_seconds=5.0)  # noqa: SLF001
    assert prefetched == ["NextTrack"]
    await player.close()
    track.stop()


async def test_ayclient_external_adapter_hooks_limits_stats_and_empty_autopause(
    tone_wav: Path,
) -> None:
    adapter = _MockAdapter()
    client = AyClient(
        adapter,
        max_concurrent_calls=1,
        max_queue_size=2,
        auto_pause_when_empty=True,
    )

    hooks_log: list[str] = []

    @client.extractor("custom:")
    async def resolve_custom(q: str) -> AudioSource:
        return AudioSource(uri=str(tone_wav), kind=SourceKind.FILE, title=q)

    @client.on_track_start
    def _on_start(_call: Any, src: AudioSource) -> None:
        hooks_log.append(f"start:{src.display_name}")

    @client.on_track_end
    def _on_end(_call: Any, _src: AudioSource, reason: StreamEndReason) -> None:
        hooks_log.append(f"end:{reason.value}")

    @client.on_queue_empty
    def _on_empty(_call: Any) -> None:
        hooks_log.append("empty")

    @client.on_participant_update
    def _on_parts(_call: Any, parts: list[Any]) -> None:
        hooks_log.append(f"parts:{len(parts)}")

    await client.start()
    assert client.adapter is adapter

    factory = client._require_factory()  # noqa: SLF001
    call1 = factory.create(-1001)
    call1._joined.set()  # noqa: SLF001

    with pytest.raises(CallLimitError):
        factory.create(-1002)

    resolved = await call1.player._resolve_source("custom:demo")  # noqa: SLF001
    assert resolved.title == "custom:demo"

    await call1.player.play(resolved)
    await call1.player.play(tone_wav, replace=False)
    assert len(client.get_queue(-1001)) == 1

    # Simulate remote participant leaving so room becomes empty -> auto_pause_when_empty pauses
    left_peer = type("Peer", (), {"user_id": 999999})()
    left_part = type("Participant", (), {"peer": left_peer, "left": True, "muted": False})()
    await call1._on_update(CallUpdateEvent("participants", 9001, None, participants=[left_part]))  # noqa: SLF001
    assert call1.playback_state is PlaybackState.PAUSED

    # Rejoin -> auto-resumes
    join_part = type("Participant", (), {"peer": left_peer, "left": False, "muted": False})()
    await call1._on_update(CallUpdateEvent("participants", 9001, None, participants=[join_part]))  # noqa: SLF001
    assert call1.playback_state is PlaybackState.PLAYING

    st = await client.stats()
    assert isinstance(st, EngineStats)
    assert st.active_calls == 1
    assert st.max_concurrent_calls == 1
    assert st.queues["-1001"] == 1
    assert len(st.ffmpeg_processes) == 1

    dc_reasons: list[DisconnectReason] = []
    call1.on_disconnect(lambda _c, r: dc_reasons.append(r))

    # Discard update cleans call cleanly
    await call1._on_update(CallUpdateEvent("discarded", 9001, None))  # noqa: SLF001
    assert dc_reasons == [DisconnectReason.CALL_ENDED]
    assert not call1.is_connected
    assert call1._chat_id not in factory.calls  # noqa: SLF001

    await client.stop()
    assert not adapter.is_connected
