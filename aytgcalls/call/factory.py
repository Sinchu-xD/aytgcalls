"""Multi-chat manager.

One Kurigram user session can be in several voice chats at once (Telegram allows it; each
call gets its own ICE/DTLS/RTP transport and its own FFmpeg pipeline, so the practical
ceiling is CPU and bandwidth, not the protocol).

:class:`AyFac` is the one-liner front end for a bot: ``await fac.play(chat_id, source)``
creates the call, joins, queues or starts playback, and lets it auto-leave when the queue
runs out. Every per-call control is mirrored here with a ``chat_id`` first argument.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

from ..adapters import BaseClientAdapter, detect_adapter
from ..config import CallConfig
from ..exceptions import AlreadyJoined, CallLimitError, NotJoined
from ..logger import get_logger
from ..media.cache import get_resolution_cache
from ..media.extractors import BaseExtractor, ExtractorCallable, ExtractorRegistry
from ..media.filters import AudioFilter
from ..media.yt_fast import close_fast_yt_resources
from ..telegram.discovery import clear_verified_chats
from ..transport.webrtc import get_cached_certificate
from ..types import (
    AudioSource,
    CallStats,
    DisconnectReason,
    EngineStats,
    LoopMode,
    PlaybackState,
    TrackInfo,
    VideoQuality,
)
from .group_call import (
    ErrorHandler,
    GroupCall,
    ParticipantHandler,
    QueueEmptyHandler,
    StreamEndHandler,
    TrackStartHandler,
)

logger = get_logger("call.factory")

__all__ = ["GroupCallFactory", "AyFac"]


class GroupCallFactory:
    """Creates and tracks one :class:`GroupCall` per chat."""

    def __init__(
        self,
        client: Any,
        *,
        bot: Any = None,
        config: CallConfig | None = None,
        extractor_registry: ExtractorRegistry | None = None,
    ) -> None:
        self._adapter: BaseClientAdapter = detect_adapter(client)
        self.client = self._adapter.raw_client
        self.bot = bot
        self.config = config or CallConfig()
        self.extractor_registry = extractor_registry or ExtractorRegistry(
            fallback_chains=self.config.extractor_fallbacks
        )
        self._calls: dict[int | str, GroupCall] = {}
        self._pending: dict[GroupCall, int] = {}
        self._started_at = time.monotonic()

        self._track_start_handlers: list[TrackStartHandler] = []
        self._track_end_handlers: list[StreamEndHandler] = []
        self._queue_empty_handlers: list[QueueEmptyHandler] = []
        self._participant_handlers: list[ParticipantHandler] = []
        self._error_handlers: list[ErrorHandler] = []

        if self.config.reuse_dtls_certificate:
            get_cached_certificate()

    @property
    def adapter(self) -> BaseClientAdapter:
        """The MTProto client adapter driving this factory."""
        return self._adapter

    def extractor(
        self, prefix: str, *, name: str | None = None
    ) -> Callable[[ExtractorCallable], ExtractorCallable]:
        """Decorator: register a custom media extractor for ``prefix``."""
        return self.extractor_registry.decorator(prefix, name=name)

    def register_extractor(
        self,
        prefix_or_extractor: str | BaseExtractor,
        fn: ExtractorCallable | None = None,
        *,
        name: str | None = None,
    ) -> None:
        self.extractor_registry.register(prefix_or_extractor, fn, name=name)

    def on_track_start(self, handler: TrackStartHandler) -> TrackStartHandler:
        self._track_start_handlers.append(handler)
        for call in self._calls.values():
            call.on_track_start(handler)
        return handler

    def on_track_end(self, handler: StreamEndHandler) -> StreamEndHandler:
        self._track_end_handlers.append(handler)
        for call in self._calls.values():
            call.on_stream_end(handler)
        return handler

    def on_queue_empty(self, handler: QueueEmptyHandler) -> QueueEmptyHandler:
        self._queue_empty_handlers.append(handler)
        for call in self._calls.values():
            call.on_queue_empty(handler)
        return handler

    def on_participant_update(self, handler: ParticipantHandler) -> ParticipantHandler:
        self._participant_handlers.append(handler)
        for call in self._calls.values():
            call.on_participant_update(handler)
        return handler

    def on_error(self, handler: ErrorHandler) -> ErrorHandler:
        self._error_handlers.append(handler)
        for call in self._calls.values():
            call.on_error(handler)
        return handler

    @property
    def calls(self) -> dict[int | str, GroupCall]:
        return dict(self._calls)

    def get(self, chat_id: int | str) -> GroupCall | None:
        """The call for ``chat_id``, or ``None`` if we are not in that chat."""
        return self._calls.get(chat_id)

    def __len__(self) -> int:
        return len(self._calls)

    def __contains__(self, chat_id: object) -> bool:
        return chat_id in self._calls

    def __getitem__(self, chat_id: int | str) -> GroupCall:
        call = self._calls.get(chat_id)
        if call is None:
            raise KeyError(f"Not in a voice chat in {chat_id!r}")
        return call

    def _require(self, chat_id: int | str) -> GroupCall:
        call = self._calls.get(chat_id)
        if call is None or not call.is_connected:
            raise NotJoined(f"Not in a voice chat in {chat_id!r}")
        return call

    def create(self, chat_id: int | str, *, config: CallConfig | None = None) -> GroupCall:
        """Return or create the call object for ``chat_id`` without joining it."""
        if (existing := self._calls.get(chat_id)) is not None:
            return existing
        if self.config.max_concurrent_calls > 0 and len(self._calls) >= self.config.max_concurrent_calls:
            raise CallLimitError(
                f"Concurrent call limit reached ({self.config.max_concurrent_calls} active calls)."
            )
        call = GroupCall(
            self._adapter,
            chat_id,
            bot=self.bot,
            config=config or self.config,
            extractor_registry=self.extractor_registry,
        )
        for h_start in self._track_start_handlers:
            call.on_track_start(h_start)
        for h_end in self._track_end_handlers:
            call.on_stream_end(h_end)
        for h_empty in self._queue_empty_handlers:
            call.on_queue_empty(h_empty)
        for h_part in self._participant_handlers:
            call.on_participant_update(h_part)
        for h_err in self._error_handlers:
            call.on_error(h_err)

        @call.on_disconnect
        async def _drop(closed: GroupCall, reason: DisconnectReason) -> None:
            if closed.is_reconnecting:
                return
            if self._calls.get(chat_id) is closed:
                self._calls.pop(chat_id, None)
                logger.debug(
                    "Removed %s from the factory (%s)",
                    chat_id,
                    getattr(reason, "value", reason),
                )

        self._calls[chat_id] = call
        return call

    @contextlib.asynccontextmanager
    async def _using_call(self, chat_id: int | str) -> AsyncIterator[GroupCall]:
        call = self._calls.get(chat_id) or self.create(chat_id)
        self._pending[call] = self._pending.get(call, 0) + 1
        failed = False
        try:
            yield call
        except BaseException:
            failed = True
            raise
        finally:
            remaining = self._pending[call] - 1
            if remaining:
                self._pending[call] = remaining
            else:
                del self._pending[call]
                if (
                    failed and not call.is_connected and not call.is_reconnecting
                    and self._calls.get(chat_id) is call
                ):
                    self._calls.pop(chat_id)
                    with contextlib.suppress(Exception):
                        await call.leave()

    async def get_or_create(self, chat_id: int | str, **join_kwargs: Any) -> GroupCall:
        """Return the joined call for ``chat_id``, joining it if necessary."""
        async with self._using_call(chat_id) as call:
            if not call.is_connected:
                try:
                    await call.join(chat_id, **join_kwargs)
                except AlreadyJoined:
                    if not call.is_connected or call.chat_id != chat_id:
                        raise
            return call

    async def resolve_linked_chat(self, chat_id: int | str) -> int:
        """Resolve the linked channel (or discussion group) ID for ``chat_id``."""
        return await self._adapter.resolve_linked_chat(chat_id, bot=self.bot)

    async def play(
        self,
        chat_id: int | str,
        source: Any,
        *,
        force: bool = False,
        video: bool = False,
        video_quality: VideoQuality | str = VideoQuality.HD_720p,
        join_as: Any = None,
        auto_start: bool | None = None,
        linked: bool = False,
    ) -> tuple[AudioSource, bool]:
        """Play (or queue) ``source`` in ``chat_id`` (group, supergroup, or channel).

        Accepts a path, an ``http(s)`` URL, a song query, or a Telegram voice/audio/video
        message. Pass ``linked=True`` (e.g. for ``/chplay``) to resolve ``chat_id``'s
        linked channel and play there.

        :returns: ``(track, started_now)`` — ``started_now`` is ``False`` when it queued.
        """
        if linked:
            chat_id = await self.resolve_linked_chat(chat_id)
            if auto_start is None:
                auto_start = True
        async with self._using_call(chat_id) as call:
            return await call.play(
                source,
                chat_id=chat_id,
                force=force,
                video=video,
                video_quality=video_quality,
                join_as=join_as,
                auto_start=auto_start,
            )

    async def pause(self, chat_id: int | str) -> None:
        await self._require(chat_id).pause()

    async def resume(self, chat_id: int | str) -> None:
        await self._require(chat_id).resume()

    async def skip(self, chat_id: int | str) -> AudioSource | None:
        return await self._require(chat_id).skip()

    async def previous(self, chat_id: int | str) -> AudioSource | None:
        return await self._require(chat_id).previous()

    async def seek(self, chat_id: int | str, position: float) -> float:
        return await self._require(chat_id).seek(position)

    async def forward(self, chat_id: int | str, seconds: float = 10.0) -> float:
        return await self._require(chat_id).forward(seconds)

    async def rewind(self, chat_id: int | str, seconds: float = 10.0) -> float:
        return await self._require(chat_id).rewind(seconds)

    async def replay(self, chat_id: int | str) -> float:
        return await self._require(chat_id).replay()

    async def loop(self, chat_id: int | str, value: Any = None) -> LoopMode:
        return await self._require(chat_id).loop(value)

    async def set_volume(self, chat_id: int | str, percent: float) -> None:
        """Set playback volume for ``chat_id``."""
        call = self._calls.get(chat_id)
        if call is not None:
            await call.set_volume(percent)

    async def mute(self, chat_id: int | str) -> None:
        await self._require(chat_id).mute()

    async def unmute(self, chat_id: int | str) -> None:
        await self._require(chat_id).unmute()

    def now_playing(self, chat_id: int | str) -> TrackInfo | None:
        """Current :class:`TrackInfo` for ``chat_id``, or ``None`` if not in that chat."""
        call = self._calls.get(chat_id)
        return call.now_playing if call is not None else None

    def position(self, chat_id: int | str) -> float:
        """Playback position in seconds for ``chat_id`` (0 if not joined)."""
        call = self._calls.get(chat_id)
        return call.position if call is not None and call.is_connected else 0.0

    def time(self, chat_id: int | str) -> float:
        """Alias for :meth:`position` (seconds elapsed for ``chat_id``)."""
        return self.position(chat_id)

    async def send_frame(self, chat_id: int | str, pcm: bytes) -> None:
        """Push raw 48 kHz stereo s16le PCM bytes into ``chat_id``."""
        call = await self.get_or_create(chat_id)
        await call.send_frame(pcm)

    @property
    def ping(self) -> float | None:
        """Average measured signaling latency (ms) across active calls, or ``None``."""
        values = [c.ping_ms for c in self._calls.values() if c.ping_ms is not None]
        return round(sum(values) / len(values), 2) if values else None

    async def measure_ping(self, chat_id: int | str) -> float:
        """Measure signaling round-trip latency (ms) to Telegram's SFU for ``chat_id``."""
        return await self._require(chat_id).measure_ping()

    @staticmethod
    def clear_cache() -> None:
        """Clear resolved stream URLs and verified chat membership caches."""
        get_resolution_cache().clear()
        clear_verified_chats()

    def duration(self, chat_id: int | str) -> float | None:
        """Track duration in seconds for ``chat_id``, or ``None``."""
        call = self._calls.get(chat_id)
        return call.duration if call is not None and call.is_connected else None

    def volume(self, chat_id: int | str) -> float:
        """Current volume (0–200) for ``chat_id`` (100 if not joined)."""
        call = self._calls.get(chat_id)
        return call.volume if call is not None and call.is_connected else 100.0

    def playback_state(self, chat_id: int | str) -> PlaybackState:
        """Current :class:`~aytgcalls.PlaybackState` for ``chat_id``."""
        call = self._calls.get(chat_id)
        return call.playback_state if call is not None and call.is_connected else PlaybackState.IDLE

    async def get_stats(self, chat_id: int | str) -> CallStats | None:
        """Live :class:`~aytgcalls.CallStats` for ``chat_id``, or ``None``."""
        call = self._calls.get(chat_id)
        return await call.get_stats() if call is not None and call.is_connected else None

    async def get_participants(self, chat_id: int | str, *, limit: int = 100) -> list[dict[str, Any]]:
        """Participants currently in the voice chat for ``chat_id``."""
        return await self._require(chat_id).get_participants(limit=limit)

    async def set_title(self, chat_id: int | str, title: str) -> None:
        """Rename the voice chat / channel live stream for ``chat_id``."""
        await self._require(chat_id).set_title(title)

    async def raise_hand(self, chat_id: int | str, raised: bool = True) -> None:
        """Raise or lower hand in ``chat_id``."""
        await self._require(chat_id).raise_hand(raised)

    async def send_call_message(
        self,
        chat_id: int | str,
        text: str,
        *,
        send_as: Any = None,
        allow_paid_stars: int | None = None,
    ) -> Any:
        """Send a live chat message inside ``chat_id``'s VC / channel live stream."""
        return await self._require(chat_id).send_call_message(
            text, send_as=send_as, allow_paid_stars=allow_paid_stars
        )

    async def export_invite(self, chat_id: int | str, *, can_self_unmute: bool = False) -> str:
        """Export an invite link for ``chat_id``'s call."""
        return await self._require(chat_id).export_invite(can_self_unmute=can_self_unmute)

    async def toggle_recording(
        self,
        chat_id: int | str,
        *,
        start: bool = True,
        video: bool = False,
        title: str | None = None,
    ) -> Any:
        """Start or stop Telegram server-side recording in ``chat_id``."""
        return await self._require(chat_id).toggle_recording(
            start=start, video=video, title=title
        )

    async def toggle_settings(
        self,
        chat_id: int | str,
        *,
        join_muted: bool | None = None,
        messages_enabled: bool | None = None,
        reset_invite_hash: bool | None = None,
    ) -> Any:
        """Toggle VC / channel live stream settings in ``chat_id``."""
        return await self._require(chat_id).toggle_settings(
            join_muted=join_muted,
            messages_enabled=messages_enabled,
            reset_invite_hash=reset_invite_hash,
        )

    async def discard_call(self, chat_id: int | str) -> None:
        """End/discard the voice chat or channel live stream for everyone in ``chat_id``."""
        call = self._calls.pop(chat_id, None)
        if call is not None:
            await call.discard_call()

    async def stop(self, chat_id: int | str) -> bool:
        """Stop playback and leave that chat. ``False`` if we were not there."""
        return await self.leave(chat_id)

    async def leave(self, chat_id: int | str) -> bool:
        """Leave one call. Returns ``False`` if there was nothing to leave."""
        call = self._calls.pop(chat_id, None)
        if call is None:
            return False
        await call.leave()
        return True

    async def leave_all(self) -> None:
        """Leave every call concurrently; used on shutdown."""
        calls = list(self._calls.values())
        self._calls.clear()
        if calls:
            await asyncio.gather(*(call.leave() for call in calls), return_exceptions=True)
        await close_fast_yt_resources()
        logger.info("Left %d call(s)", len(calls))

    async def play_video(
        self,
        chat_id: int | str,
        source: Any,
        *,
        quality: VideoQuality | str = VideoQuality.HD_720p,
        join_as: Any = None,
        auto_start: bool | None = None,
        linked: bool = False,
    ) -> None:
        """Start streaming video in ``chat_id`` (joining first if needed)."""
        if linked:
            chat_id = await self.resolve_linked_chat(chat_id)
            if auto_start is None:
                auto_start = True
        async with self._using_call(chat_id) as call:
            await call.play_video(
                source, chat_id=chat_id, quality=quality, join_as=join_as, auto_start=auto_start
            )

    async def pause_video(self, chat_id: int | str) -> None:
        """Pause outgoing video frames in ``chat_id``."""
        await self._require(chat_id).pause_video()

    async def resume_video(self, chat_id: int | str) -> None:
        """Resume paused video in ``chat_id``."""
        await self._require(chat_id).resume_video()

    async def stop_video(self, chat_id: int | str) -> None:
        """Stop video in ``chat_id`` (audio continues)."""
        await self._require(chat_id).stop_video()

    def is_playing_video(self, chat_id: int | str) -> bool:
        """Whether video is currently streaming in ``chat_id``."""
        call = self._calls.get(chat_id)
        return call.is_playing_video if call is not None and call.is_connected else False

    async def set_filter(
        self, chat_id: int | str, audio_filter: AudioFilter | str | None
    ) -> AudioFilter:
        """Apply a real-time DSP filter in ``chat_id``."""
        return await self._require(chat_id).set_filter(audio_filter)

    def audio_filter(self, chat_id: int | str) -> AudioFilter:
        """Active DSP filter for ``chat_id``."""
        call = self._calls.get(chat_id)
        return call.audio_filter if call is not None else AudioFilter.NONE

    async def stop_playback(self, chat_id: int | str) -> None:
        """Stop audio in ``chat_id`` but stay in the call."""
        await self._require(chat_id).stop_playback()

    async def remove(self, chat_id: int | str, index: int) -> AudioSource | None:
        """Remove track at ``index`` from ``chat_id``'s queue."""
        call = self._calls.get(chat_id)
        return await call.remove(index) if call is not None else None

    async def move(self, chat_id: int | str, source_index: int, target_index: int) -> bool:
        """Reorder the queue for ``chat_id``."""
        call = self._calls.get(chat_id)
        return await call.move(source_index, target_index) if call is not None else False

    async def shuffle(self, chat_id: int | str) -> None:
        """Shuffle the pending queue in ``chat_id``."""
        await self._require(chat_id).shuffle()

    def get_queue(self, chat_id: int | str) -> list[AudioSource]:
        """Return upcoming queued tracks for ``chat_id``."""
        call = self._calls.get(chat_id)
        return call.get_queue() if call is not None else []

    async def stats(self) -> EngineStats:
        """Return global factory telemetry across all active calls, queues, and decoders."""
        queues: dict[str, int] = {}
        procs: list[dict[str, Any]] = []
        for cid, call in list(self._calls.items()):
            queues[str(cid)] = len(call.queue)
            health = call.player.process_health()
            health["chat_id"] = str(cid)
            procs.append(health)
        return EngineStats(
            active_calls=len(self._calls),
            max_concurrent_calls=self.config.max_concurrent_calls,
            queues=queues,
            ffmpeg_processes=procs,
            uptime_seconds=round(time.monotonic() - self._started_at, 2),
        )

    async def clear_queue(self, chat_id: int | str) -> int:
        """Drop all pending tracks for ``chat_id``. Returns how many were removed."""
        call = self._calls.get(chat_id)
        return await call.clear_queue() if call is not None else 0

    async def end(self, chat_id: int | str) -> bool:
        """Stop playback, clear queue and fully tear down ``chat_id``."""
        call = self._calls.pop(chat_id, None)
        if call is None:
            return False
        with contextlib.suppress(Exception):
            await call.end()
        return True

    async def __aenter__(self) -> GroupCallFactory:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.leave_all()


#: Branded alias — this is the name the README uses.
AyFac = GroupCallFactory
