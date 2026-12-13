"""Tests for v0.7.0 performance features: PyAVDecoder, ResolutionCache, cert reuse, telemetry."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

from aytgcalls import AudioFilter, AudioQuality, CallConfig, VideoQuality, install_fast_loop
from aytgcalls.exceptions import MediaSourceError
from aytgcalls.media.av_decoder import PyAVDecoder
from aytgcalls.media.av_video import PyAVVideoDecoder
from aytgcalls.media.cache import ResolutionCache
from aytgcalls.media.filters import AudioFilterProcessor
from aytgcalls.media.http import create_shared_http_session
from aytgcalls.player.player import Player
from aytgcalls.transport.track import PcmStreamTrack
from aytgcalls.transport.video import H264StreamTrack
from aytgcalls.transport.webrtc import TelegramTransport, get_cached_certificate
from aytgcalls.types import BYTES_PER_FRAME, AudioSource, SourceKind


async def test_pyav_decoder_decodes_wav_and_mp3(tone_wav: Path, short_mp3: Path) -> None:
    for path in (tone_wav, short_mp3):
        decoder = PyAVDecoder(AudioSource.from_any(str(path)))
        async with decoder:
            first = await decoder.read(BYTES_PER_FRAME)
            assert len(first) == BYTES_PER_FRAME
            total = len(first)
            while True:
                chunk = await decoder.read(BYTES_PER_FRAME)
                if not chunk:
                    break
                total += len(chunk)
        assert total > BYTES_PER_FRAME
        assert decoder.at_eof
        assert not decoder.is_running

    # PyAVDecoder output length matches FFmpegProcess on MP3 (no plane padding leaks)
    from aytgcalls.media.ffmpeg import FFmpegProcess

    av_bytes = 0
    async with PyAVDecoder(AudioSource.from_any(str(short_mp3))) as dec:
        while chunk := await dec.read(BYTES_PER_FRAME):
            av_bytes += len(chunk)
    ff_bytes = 0
    async with FFmpegProcess(AudioSource.from_any(str(short_mp3))) as proc:
        while chunk := await proc.read(BYTES_PER_FRAME):
            ff_bytes += len(chunk)
    assert av_bytes == ff_bytes


async def test_pyav_decoder_seek_and_rejects_junk(tone_wav: Path, tmp_path: Path) -> None:
    src = AudioSource(uri=str(tone_wav), kind=SourceKind.FILE, start_at=0.4)
    async with PyAVDecoder(src) as decoder:
        total = 0
        while chunk := await decoder.read(BYTES_PER_FRAME):
            total += len(chunk)
    # 0.6s remaining of 1.0s wav -> roughly 115 KB (far less than 192 KB)
    assert 80_000 <= total <= 145_000

    junk = tmp_path / "junk.mp3"
    junk.write_bytes(b"\xff\x00\xab\xcd" * 512)
    with pytest.raises((MediaSourceError, Exception)):
        async with PyAVDecoder(AudioSource.from_any(str(junk))):
            pass


def test_resolution_cache_ttl_lru_and_distinct_ids() -> None:
    cache = ResolutionCache(maxsize=2, default_ttl=60.0)
    s1 = AudioSource(uri="https://cdn.example/1.mp3", kind=SourceKind.URL, title="One")
    s2 = AudioSource(uri="https://cdn.example/2.mp3", kind=SourceKind.URL, title="Two")
    s3 = AudioSource(uri="https://cdn.example/3.mp3", kind=SourceKind.URL, title="Three")

    cache.put("k1", s1)
    cache.put("k2", s2)
    got1a = cache.get("k1")
    got1b = cache.get("k1")
    assert got1a is not None and got1b is not None
    assert got1a.uri == s1.uri
    assert got1a.id != got1b.id  # independent IDs per playback

    # k1 was touched so k2 is evicted when k3 is inserted
    cache.put("k3", s3)
    assert cache.get("k2") is None
    assert cache.get("k1") is not None

    # Expired TTL returns None
    cache.put("short", s1, ttl=0.01)
    time.sleep(0.02)
    assert cache.get("short") is None


async def test_dtls_certificate_reuse_and_opt_out() -> None:
    cert_a = get_cached_certificate()
    cert_b = get_cached_certificate()
    assert cert_a is cert_b

    t1 = TelegramTransport(PcmStreamTrack(), reuse_certificate=True)
    t2 = TelegramTransport(PcmStreamTrack(), reuse_certificate=False)
    try:
        await t1.prepare()
        await t2.prepare()
        assert t1._certificate is cert_a  # noqa: SLF001
        assert t2._certificate is not cert_a  # noqa: SLF001
    finally:
        await t1.close()
        await t2.close()


async def test_player_records_first_audio_ms_and_fallback(tone_wav: Path) -> None:
    # 1) Default PyAV fast path
    track = PcmStreamTrack()
    player = Player(track, config=CallConfig(buffer_ms=200, prefetch_ms=40))
    await player.play(str(tone_wav))
    assert await player._buffer.wait_primed(timeout=5)  # noqa: SLF001
    assert isinstance(player._process, PyAVDecoder)  # noqa: SLF001
    assert track.stats.first_audio_ms is not None
    assert track.stats.first_audio_ms >= 0.0
    await player.close()

    # 2) Explicit FFmpeg fallback
    track2 = PcmStreamTrack()
    player2 = Player(
        track2,
        config=CallConfig(buffer_ms=200, prefetch_ms=40, in_process_decoder=False),
    )
    await player2.play(str(tone_wav))
    assert await player2._buffer.wait_primed(timeout=5)  # noqa: SLF001
    from aytgcalls.media.ffmpeg import FFmpegProcess

    assert isinstance(player2._process, FFmpegProcess)  # noqa: SLF001
    await player2.close()


async def test_shared_http_session_creation_and_cleanup() -> None:
    session = create_shared_http_session()
    assert not session.closed
    await session.close()
    assert session.closed


def test_install_fast_loop_returns_bool() -> None:
    assert isinstance(install_fast_loop(), bool)


def test_quality_and_filter_presets() -> None:
    assert AudioQuality.from_any("studio") is AudioQuality.STUDIO
    assert AudioQuality.from_any(96_000) is AudioQuality.HIGH
    assert VideoQuality.from_any("1080p") is VideoQuality.FHD_1080p
    assert VideoQuality.from_any("480") is VideoQuality.SD_480p
    assert VideoQuality.from_any("source") is VideoQuality.SOURCE
    assert AudioFilter.from_any("bass") is AudioFilter.BASS_BOOST
    assert AudioFilter.from_any("8d") is AudioFilter.EIGHT_D


def test_audio_filter_processor_runs_all_presets(pcm_frame: bytes) -> None:
    proc = AudioFilterProcessor()
    assert proc.process(pcm_frame) is pcm_frame
    for preset in (
        AudioFilter.BASS_BOOST,
        AudioFilter.TREBLE_BOOST,
        AudioFilter.EIGHT_D,
        AudioFilter.KARAOKE,
        AudioFilter.SOFT,
        AudioFilter.NIGHTCORE,
    ):
        proc.set_filter(preset)
        out = proc.process(pcm_frame)
        assert isinstance(out, bytes)
        assert len(out) == BYTES_PER_FRAME
    proc.set_filter(AudioFilter.NONE)
    assert proc.process(pcm_frame) is pcm_frame


@pytest.fixture
def sample_mp4(tmp_path: Path) -> Path:
    mp4 = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", str(mp4), "-loglevel", "error",
        ],
        check=True,
    )
    return mp4


@pytest.fixture
def sample_png(tmp_path: Path) -> Path:
    png = tmp_path / "cover.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=1",
            "-frames:v", "1", str(png), "-loglevel", "error",
        ],
        check=True,
    )
    return png


async def test_pyav_video_decoder_and_image_stream(sample_mp4: Path, sample_png: Path) -> None:
    # Video decode + scaling preset
    async with PyAVVideoDecoder(
        AudioSource.from_any(str(sample_mp4)), quality=VideoQuality.SD_480p
    ) as vdec:
        frame = await vdec.read_frame()
        assert frame is not None
        assert frame.format.name == "yuv420p"
        assert frame.width <= 854 and frame.height <= 480

    # Player video integration + pause/resume
    vtrack = H264StreamTrack()
    player = Player(PcmStreamTrack(), video_track=vtrack, config=CallConfig(buffer_ms=200, prefetch_ms=40))
    await player.play(str(sample_mp4))
    await player.play_video(str(sample_mp4), quality=VideoQuality.LOW_360p)
    assert player.is_playing_video
    assert isinstance(player._video_process, PyAVVideoDecoder)  # noqa: SLF001

    live_frame = await vtrack.recv()
    assert live_frame.width <= 640

    await player.pause_video()
    assert player.is_video_paused
    paused_frame = await vtrack.recv()
    assert paused_frame.format.name == "yuv420p"
    await player.resume_video()
    assert not player.is_video_paused
    await player.close()

    # Static cover image looping
    async with PyAVVideoDecoder(
        AudioSource.from_any(str(sample_png)), quality=VideoQuality.LOW_360p
    ) as idec:
        f1 = await idec.read_frame()
        f2 = await idec.read_frame()
        assert f1 is not None and f2 is not None
        assert f1.width == 320 and f1.height == 240


async def test_channel_discovery_auto_start_and_layer234_signaling() -> None:
    pyrogram = pytest.importorskip("pyrogram")
    raw = pyrogram.raw

    from aytgcalls.telegram.discovery import discover_group_call, resolve_join_as_peer
    from aytgcalls.telegram.signaling import GroupCallSignaling

    channel_peer = raw.types.InputPeerChannel(channel_id=100999, access_hash=555)
    created_call = raw.types.InputGroupCall(id=777, access_hash=888)

    class _FakeChannelClient:
        def __init__(self) -> None:
            self.requests: list[object] = []

        async def resolve_peer(self, peer_id: object) -> object:
            return channel_peer

        async def invoke(self, req: object) -> object:
            self.requests.append(req)
            if isinstance(req, raw.functions.channels.GetFullChannel):
                return raw.types.messages.ChatFull(
                    full_chat=raw.types.ChannelFull(
                        id=100999,
                        about="",
                        read_inbox_max_id=0,
                        read_outbox_max_id=0,
                        unread_count=0,
                        chat_photo=raw.types.PhotoEmpty(id=0),
                        notify_settings=raw.types.PeerNotifySettings(),
                        bot_info=[],
                        pts=0,
                        call=None,
                    ),
                    chats=[],
                    users=[],
                )
            if isinstance(req, raw.functions.phone.CreateGroupCall):
                return raw.types.Updates(
                    updates=[
                        raw.types.UpdateGroupCall(
                            peer=raw.types.PeerChannel(channel_id=100999),
                            call=raw.types.GroupCall(
                                id=777,
                                access_hash=888,
                                participants_count=1,
                                unmuted_video_limit=0,
                                version=1,
                            ),
                        )
                    ],
                    users=[],
                    chats=[],
                    date=0,
                    seq=0,
                )
            if isinstance(req, raw.functions.phone.GetGroupCall):
                return raw.types.phone.GroupCall(
                    call=raw.types.GroupCall(
                        id=777, access_hash=888, participants_count=2, unmuted_video_limit=0, version=1
                    ),
                    participants=[
                        raw.types.GroupCallParticipant(
                            peer=raw.types.PeerChannel(channel_id=100999),
                            date=0,
                            source=1234,
                            muted=False,
                        )
                    ],
                    participants_next_offset="",
                    chats=[],
                    users=[],
                )
            if isinstance(req, raw.functions.phone.ExportGroupCallInvite):
                return raw.types.phone.ExportedGroupCallInvite(link="https://t.me/+testinvite")
            return raw.types.Updates(updates=[], users=[], chats=[], date=0, seq=0)

    fake = _FakeChannelClient()
    discovered = await discover_group_call(fake, "@mychannel", auto_start=True, title="Live")  # type: ignore[arg-type]
    assert discovered.is_channel is True
    assert discovered.input_call.id == 777

    resolved_peer = await resolve_join_as_peer(fake, channel_peer, "channel")  # type: ignore[arg-type]
    assert resolved_peer is channel_peer

    sig = GroupCallSignaling(fake)  # type: ignore[arg-type]
    participants = await sig.get_participants(created_call)
    assert len(participants) == 1
    assert participants[0]["peer_type"] == "channel"
    assert participants[0]["peer_id"] == 100999

    invite = await sig.export_invite(created_call)
    assert invite == "https://t.me/+testinvite"

    await sig.send_message(created_call, "Hello Channel!")
    await sig.toggle_recording(created_call, start=True, video=True, title="Rec")
    await sig.toggle_settings(created_call, join_muted=False, messages_enabled=True)
    await sig.edit_participant(created_call, video_stopped=False, video_paused=False)
    await sig.discard(created_call)

    sent_types = [type(r).__name__ for r in fake.requests]
    assert "CreateGroupCall" in sent_types
    assert "SendGroupCallMessage" in sent_types
    assert "ToggleGroupCallRecord" in sent_types
    assert "ToggleGroupCallSettings" in sent_types
    assert "EditGroupCallParticipant" in sent_types
    assert "DiscardGroupCall" in sent_types


async def test_player_resolves_saavn_and_yt_error_clarity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    async def fake_saavn(source: str, *, cache_ttl: float | None = None) -> AudioSource:
        return AudioSource(
            uri="https://cdn.example/kesariya.mp3",
            kind=SourceKind.URL,
            title="Kesariya",
        )

    async def fake_yt_fail(*args: object, **kwargs: object) -> None:
        return None

    from aytgcalls.media import extractors

    monkeypatch.setattr(extractors, "resolve_saavn", fake_saavn)
    monkeypatch.setattr(extractors.YouTubeExtractor, "_resolve_backend", fake_yt_fail)

    player = Player(PcmStreamTrack(), config=CallConfig(buffer_ms=200, prefetch_ms=40))
    resolved = await player._resolve_source("saavn:Kesariya")  # noqa: SLF001
    assert resolved.title == "Kesariya"
    assert resolved.uri == "https://cdn.example/kesariya.mp3"

    with pytest.raises(MediaSourceError, match="Could not resolve YouTube query"):
        await player._resolve_source("yt:SomeMissingQuery")  # noqa: SLF001

    # Plain song name queries AND queued AudioSource("saavn:...") resolve cleanly.
    plain_resolved = await player._resolve_source("Kesariya")  # noqa: SLF001
    assert plain_resolved.title == "Kesariya"
    assert plain_resolved.uri == "https://cdn.example/kesariya.mp3"
    queued_saavn = await player._resolve_source(AudioSource.from_any("saavn:Kesariya"))  # noqa: SLF001
    assert queued_saavn.uri == "https://cdn.example/kesariya.mp3"

    # Explicit file paths still raise InvalidAudioSource instead of searching online.
    from aytgcalls.exceptions import InvalidAudioSource

    with pytest.raises(InvalidAudioSource):
        await player._resolve_source("/nope/missing.mp3")  # noqa: SLF001
    await player.close()


async def test_resolve_linked_chat_and_factory_linked(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from pyrogram import raw

    from aytgcalls import AyFac, GroupCallNotFound, resolve_linked_chat

    class FakeClient:
        def __init__(self, linked_chat_id: int | None) -> None:
            self.linked_chat_id = linked_chat_id

        async def resolve_peer(self, chat_id: int | str) -> raw.types.InputPeerChannel:
            return raw.types.InputPeerChannel(channel_id=1001, access_hash=555)

        async def invoke(self, request: object) -> object:
            return SimpleNamespace(
                full_chat=SimpleNamespace(linked_chat_id=self.linked_chat_id)
            )

    resolved_id = await resolve_linked_chat(FakeClient(222333444), -1001001)  # type: ignore[arg-type]
    assert resolved_id == -1000222333444

    with pytest.raises(GroupCallNotFound, match="no linked channel"):
        await resolve_linked_chat(FakeClient(None), -1001001)  # type: ignore[arg-type]

    # Factory.play(..., linked=True) targets the resolved linked channel and defaults auto_start=True.
    fac = AyFac(FakeClient(987654321))  # type: ignore[arg-type]
    captured: dict[str, object] = {}

    class FakeCall:
        async def play(self, source: object, **kwargs: object) -> tuple[AudioSource, bool]:
            captured["source"] = source
            captured.update(kwargs)
            return AudioSource(uri="https://cdn.example/a.mp3", kind=SourceKind.URL, title="A"), True

    monkeypatch.setattr(fac, "create", lambda cid: FakeCall())  # type: ignore[arg-type, return-value]
    track, started = await fac.play(-1001001, "Kesariya", linked=True)
    assert started is True
    assert track.title == "A"
    assert captured["chat_id"] == -1000987654321
    assert captured["auto_start"] is True


async def test_telegram_downloader_accepts_ogg_and_octet_stream_media(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from aytgcalls.media.telegram import TelegramDownloader

    sample = tmp_path / "song.mp3"
    sample.write_bytes(b"ID3" + b"\x00" * 64)

    class FakeClient:
        async def download_media(self, media: object, *, file_name: str, in_memory: bool = False) -> str:
            return str(sample)

    downloader = TelegramDownloader(FakeClient(), directory=str(tmp_path))  # type: ignore[arg-type]
    doc_msg = SimpleNamespace(
        document=SimpleNamespace(
            file_id="doc123",
            mime_type="application/octet-stream",
            file_name="track.mp3",
        )
    )
    track = await downloader.resolve(doc_msg)
    assert track.uri == str(sample)
    assert track.title == "track.mp3"


async def test_ensure_assistant_in_chat_and_auto_join_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from aytgcalls import AyFac, NotInGroup, ensure_assistant_in_chat

    class UserNotParticipant(Exception):
        pass

    class InviteRequestSent(Exception):
        pass

    class FakeAssistant:
        def __init__(self) -> None:
            self.me = SimpleNamespace(id=777, is_bot=False)
            self.joined_targets: list[str] = []
            self.member_status: str | None = None

        async def get_chat_member(self, chat_id: int | str, user_id: int | str) -> object:
            if self.member_status is None:
                raise UserNotParticipant("USER_NOT_PARTICIPANT")
            return SimpleNamespace(status=self.member_status)

        async def join_chat(self, target: str) -> None:
            self.joined_targets.append(target)
            self.member_status = "member"

    class FakeBot:
        def __init__(self) -> None:
            self.exported: list[int | str] = []
            self.approved: list[tuple[int | str, int]] = []
            self.unbanned: list[tuple[int | str, int]] = []

        async def get_chat(self, chat_id: int | str) -> object:
            return SimpleNamespace(id=chat_id, username=None, invite_link=None)

        async def export_chat_invite_link(self, chat_id: int | str) -> str:
            self.exported.append(chat_id)
            return "https://t.me/+secretInvite"

        async def approve_chat_join_request(self, chat_id: int | str, user_id: int) -> None:
            self.approved.append((chat_id, user_id))

        async def unban_chat_member(self, chat_id: int | str, user_id: int) -> None:
            self.unbanned.append((chat_id, user_id))

    assistant = FakeAssistant()
    bot = FakeBot()

    # Private chat: assistant missing -> bot exports invite link -> assistant joins.
    joined = await ensure_assistant_in_chat(assistant, -100555, bot=bot)  # type: ignore[arg-type]
    assert joined is True
    assert assistant.joined_targets == ["https://t.me/+secretInvite"]
    assert bot.exported == [-100555]

    # Cached verified state skips redundant checks.
    assert await ensure_assistant_in_chat(assistant, -100555, bot=bot) is False  # type: ignore[arg-type]

    # Public @username chat works even without bot.
    pub_assistant = FakeAssistant()
    assert await ensure_assistant_in_chat(pub_assistant, "@publicchannel") is True  # type: ignore[arg-type]
    assert pub_assistant.joined_targets == ["@publicchannel"]

    # InviteRequestSent auto-approves via bot, and banned assistant gets unbanned by bot.
    req_assistant = FakeAssistant()
    req_bot = FakeBot()

    async def req_join(target: str) -> None:
        if not req_bot.approved:
            raise InviteRequestSent("INVITE_REQUEST_SENT")

    req_assistant.join_chat = req_join  # type: ignore[method-assign]
    req_assistant.member_status = "banned"
    assert (
        await ensure_assistant_in_chat(req_assistant, -100888, bot=req_bot)  # type: ignore[arg-type]
        is True
    )
    assert req_bot.unbanned == [(-100888, 777)]
    assert req_bot.approved == [(-100888, 777)]

    # AyFac propagates bot into GroupCall, and NotInGroup retries after auto-join.
    fac = AyFac(FakeAssistant(), bot=FakeBot())  # type: ignore[arg-type]
    call = fac.create(-100999)
    assert call._bot is fac.bot  # noqa: SLF001

    # Banned without bot raises NotInGroup.
    banned_only = FakeAssistant()
    banned_only.member_status = "banned"
    with pytest.raises(NotInGroup, match="banned"):
        await ensure_assistant_in_chat(banned_only, -100777)  # type: ignore[arg-type]


async def test_audit_fixes_nalu_cache_sdp_stale_left_and_raw_pcm(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from types import SimpleNamespace

    import aytgcalls.player.player as player_mod
    from aytgcalls import (
        AyClient,
        AyFac,
        CallConfig,
        GroupCall,
        clear_cache,
    )
    from aytgcalls.media.cache import ResolutionCache
    from aytgcalls.media.video_ffmpeg import FFmpegVideoProcess
    from aytgcalls.telegram.updates import CallUpdateEvent
    from aytgcalls.transport.sdp import (
        Fingerprint,
        JoinResponse,
        TransportDescription,
        join_response_to_sdp,
        parse_join_response,
    )
    from aytgcalls.types import BYTES_PER_FRAME

    # 1. FFmpegVideoProcess.read_nalu() preserves remaining buffer across calls & flushes EOF.
    sample_vid = AudioSource(uri="fake.mp4", kind=SourceKind.FILE, title="fake")
    vproc = FFmpegVideoProcess(sample_vid)
    payload = b"\x00\x00\x00\x01NAL1_DATA\x00\x00\x01NAL2_DATA\x00\x00\x00\x01NAL3_END"

    class FakeStdout:
        def __init__(self, data: bytes) -> None:
            self._chunks = [data, b""]

        async def read(self, n: int) -> bytes:
            return self._chunks.pop(0) if self._chunks else b""

    class FakeProcess:
        stdout = FakeStdout(payload)
        returncode = 0

        async def wait(self) -> int:
            return 0

    vproc._process = FakeProcess()  # type: ignore[assignment]  # noqa: SLF001
    n1 = await vproc.read_nalu()
    n2 = await vproc.read_nalu()
    n3 = await vproc.read_nalu()
    n4 = await vproc.read_nalu()
    assert n1 == b"\x00\x00\x00\x01NAL1_DATA"
    assert n2 == b"\x00\x00\x01NAL2_DATA"
    assert n3 == b"\x00\x00\x00\x01NAL3_END"
    assert n4 is None

    # 2. ResolutionCache supports explicit ttl even when default_ttl == 0, and clear_cache works.
    rc = ResolutionCache(default_ttl=0.0)
    rc.put("k", AudioSource(uri="https://cdn.example/x.mp3", kind=SourceKind.URL), ttl=60.0)
    assert rc.get("k") is not None
    clear_cache()

    # 3. Multi-stream SDP emits single a=group:BUNDLE 0 1, and H264 PT is parsed dynamically.
    sdp = join_response_to_sdp(
        JoinResponse(
            transport=TransportDescription(
                ufrag="u", pwd="p", fingerprints=(Fingerprint("sha-256", "AA:BB", "passive"),)
            )
        ),
        video_ssrc=123456,
    )
    assert "a=group:BUNDLE 0 1" in sdp
    assert sdp.count("a=group:BUNDLE") == 1
    parsed_sfu = parse_join_response(
        {
            "transport": {
                "ufrag": "u",
                "pwd": "p",
                "fingerprints": [{"hash": "sha-256", "fingerprint": "AA:BB", "setup": "passive"}],
            },
            "video": {
                "payload-types": [
                    {"id": 100, "name": "VP8", "parameters": []},
                    {"id": 102, "name": "VP9", "parameters": []},
                    {"id": 104, "name": "H264", "parameters": []},
                ]
            },
        }
    )
    assert parsed_sfu.h264.id == 104

    # 4. Stale self-left SSRC is ignored while matching self SSRC leaves; on_participant_update fires.
    fake_user = SimpleNamespace(me=SimpleNamespace(id=42, is_bot=False))
    call = GroupCall(fake_user, -1001)  # type: ignore[arg-type]
    call._transport = SimpleNamespace(ssrc=9999)  # type: ignore[assignment]  # noqa: SLF001
    left_calls: list[object] = []

    async def fake_leave(*, reason: object = None) -> None:
        left_calls.append(reason)

    call.leave = fake_leave  # type: ignore[method-assign]
    seen_parts: list[list[object]] = []

    @call.on_participant_update
    def _on_part(_c: GroupCall, parts: list[object]) -> None:
        seen_parts.append(parts)

    # Stale old SSRC=1111 != current SSRC=9999 -> must NOT trigger leave.
    stale_part = SimpleNamespace(peer=SimpleNamespace(user_id=42), left=True, source=1111)
    await call._on_update(CallUpdateEvent("participants", 1, None, participants=[stale_part]))  # noqa: SLF001
    assert left_calls == []
    assert len(seen_parts) == 1

    # Matching current SSRC=9999 -> triggers leave.
    live_part = SimpleNamespace(peer=SimpleNamespace(user_id=42), left=True, source=9999)
    await call._on_update(CallUpdateEvent("participants", 1, None, participants=[live_part]))  # noqa: SLF001
    assert len(left_calls) == 1

    # 5. Queued plain song queries resolve in Player._reader_loop() too.
    async def fake_saavn(source: str, *, cache_ttl: float | None = None) -> AudioSource:
        return AudioSource(uri="https://cdn.example/q.mp3", kind=SourceKind.URL, title="Q")

    async def fake_yt_none(*args: object, **kwargs: object) -> None:
        return None

    from aytgcalls.media import extractors

    monkeypatch.setattr(extractors, "resolve_saavn", fake_saavn)
    monkeypatch.setattr(extractors.YouTubeExtractor, "_resolve_backend", fake_yt_none)
    # _is_plain_song_query is triggered for queued track entries as well
    queued_src = AudioSource.from_any("Kesariya")
    assert queued_src.kind is SourceKind.FILE
    resolved_q = await player_mod.Player._resolve_source(
        Player(PcmStreamTrack(), config=CallConfig(buffer_ms=160, prefetch_ms=20)), queued_src.uri
    )
    assert resolved_q.uri == "https://cdn.example/q.mp3"

    # 6. RAW_PCM push via Player.send_frame() produces playable PCM frames.
    import asyncio

    pcm_track = PcmStreamTrack()
    player = Player(pcm_track, config=CallConfig(buffer_ms=160, prefetch_ms=20))
    frame_bytes = b"\x11\x22" * (BYTES_PER_FRAME // 2)
    await player.send_frame(frame_bytes)
    await player.finish_raw_pcm()
    await asyncio.sleep(0.05)
    got = await pcm_track._provider()  # type: ignore[misc]  # noqa: SLF001
    assert got == frame_bytes
    await player.close()

    # 7. AyClient exposes ergonomics and accepts positional AyCreds.
    assert isinstance(AyClient.cpu_usage(), float)
    AyFac.clear_cache()
    from aytgcalls import AyCreds

    creds_client = AyClient(AyCreds(api_id=123, api_hash="abc", session_string="xyz"))
    assert creds_client._client is None  # noqa: SLF001
    assert creds_client._credentials.api_id == 123  # noqa: SLF001

    # 8. Queued resolution failure in _reader_loop emits StreamEndReason.ERROR and advances cleanly.
    async def fake_saavn_none(source: str, *, cache_ttl: float | None = None) -> None:
        return None

    monkeypatch.setattr(extractors, "resolve_saavn", fake_saavn_none)
    events: list[tuple[str, object]] = []
    q_track = PcmStreamTrack()
    q_player = Player(
        q_track,
        config=CallConfig(buffer_ms=160, prefetch_ms=20),
        on_stream_end=lambda src, reason: events.append((src.uri, reason)),
    )
    await q_player.queue.add(AudioSource.from_any("UnknownMissingSongXYZ"))
    await q_player.play()
    await asyncio.sleep(0.15)
    assert any(uri == "UnknownMissingSongXYZ" for uri, _ in events)
    await q_player.close()
