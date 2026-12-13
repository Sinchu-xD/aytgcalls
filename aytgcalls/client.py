"""The unified :class:`AyClient` API: ``await client.play(chat_id, source)``, ``await client.pause(chat_id)``, etc.

:class:`AyClient` is the one class most bot authors need.  It owns a
:class:`~aytgcalls.call.factory.GroupCallFactory` internally and re-exposes every
per-chat control as ``await client.<action>(chat_id, ...)``.

Quick start::

    from aytgcalls import AyClient, AyCreds
    from aytgcalls.telegram import build_user_client

    client = AyClient(AyCreds.from_env())
    await client.start()

    # all controls take chat_id first
    await client.play(-1001234567890, "song.mp3")
    await client.pause(-1001234567890)
    await client.resume(-1001234567890)
    await client.seek(-1001234567890, 45)
    await client.skip(-1001234567890)
    await client.end(-1001234567890)

    await client.stop()
"""

from __future__ import annotations

import asyncio
import os
import time as _time
from collections.abc import Callable
from dataclasses import replace as dataclass_replace
from typing import Any

from .adapters import BaseClientAdapter, detect_adapter
from .call.factory import GroupCallFactory
from .call.group_call import (
    ErrorHandler,
    GroupCall,
    ParticipantHandler,
    QueueEmptyHandler,
    StreamEndHandler,
    TrackStartHandler,
)
from .config import CallConfig, TelegramCredentials
from .exceptions import NotJoined
from .logger import get_logger
from .media.extractors import BaseExtractor, ExtractorCallable, ExtractorRegistry
from .media.filters import AudioFilter
from .telegram.client import build_user_client
from .types import AudioSource, EngineStats, VideoQuality

__all__ = ["AyClient"]

logger = get_logger("client")


class AyClient:
    """One MTProto user session, many voice chats — the ``client.*()`` API.

    Supports **Kurigram**, **Pyrogram**, **Hydrogram**, **Telethon**, or
    :class:`~aytgcalls.TelegramCredentials` (spawns Kurigram automatically).
    """

    def __init__(
        self,
        client: Any = None,
        *,
        bot: Any = None,
        credentials: TelegramCredentials | None = None,
        config: CallConfig | None = None,
        max_concurrent_calls: int | None = None,
        max_queue_size: int | None = None,
        auto_pause_when_empty: bool | None = None,
    ) -> None:
        if isinstance(client, TelegramCredentials):
            credentials = client
            client = None
        base_cfg = config or CallConfig()
        overrides: dict[str, Any] = {}
        if max_concurrent_calls is not None:
            overrides["max_concurrent_calls"] = max_concurrent_calls
        if max_queue_size is not None:
            overrides["max_queue_size"] = max_queue_size
        if auto_pause_when_empty is not None:
            overrides["auto_pause_when_empty"] = auto_pause_when_empty
        if overrides:
            base_cfg = dataclass_replace(base_cfg, **overrides)

        self._client: Any = client
        self._bot = bot
        self._credentials = credentials or TelegramCredentials.from_env()
        self._config = base_cfg
        self._adapter: BaseClientAdapter | None = detect_adapter(client) if client is not None else None
        self._extractor_registry = ExtractorRegistry(
            fallback_chains=self._config.extractor_fallbacks
        )
        self._factory: GroupCallFactory | None = None
        self._lifecycle_lock = asyncio.Lock()

        self._track_start_handlers: list[TrackStartHandler] = []
        self._track_end_handlers: list[StreamEndHandler] = []
        self._queue_empty_handlers: list[QueueEmptyHandler] = []
        self._participant_handlers: list[ParticipantHandler] = []
        self._error_handlers: list[ErrorHandler] = []

    @property
    def adapter(self) -> BaseClientAdapter | None:
        """Detected MTProto client adapter (``None`` until ``start()`` if built from creds)."""
        return self._adapter

    def extractor(
        self, prefix: str, *, name: str | None = None
    ) -> Callable[[ExtractorCallable], ExtractorCallable]:
        """Decorator: register a custom media extractor for ``prefix`` (e.g. ``'spotify:'``)."""
        return self._extractor_registry.decorator(prefix, name=name)

    def register_extractor(
        self,
        prefix_or_extractor: str | BaseExtractor,
        fn: ExtractorCallable | None = None,
        *,
        name: str | None = None,
    ) -> None:
        """Register a pluggable :class:`BaseExtractor` instance or callback."""
        self._extractor_registry.register(prefix_or_extractor, fn, name=name)

    def on_track_start(self, handler: TrackStartHandler) -> TrackStartHandler:
        """Decorator: called with ``(call, track)`` when a track begins playing."""
        self._track_start_handlers.append(handler)
        if self._factory is not None:
            self._factory.on_track_start(handler)
        return handler

    def on_track_end(self, handler: StreamEndHandler) -> StreamEndHandler:
        """Decorator: called with ``(call, track, reason)`` when a track finishes."""
        self._track_end_handlers.append(handler)
        if self._factory is not None:
            self._factory.on_track_end(handler)
        return handler

    def on_queue_empty(self, handler: QueueEmptyHandler) -> QueueEmptyHandler:
        """Decorator: called with ``(call,)`` when a chat's queue runs empty."""
        self._queue_empty_handlers.append(handler)
        if self._factory is not None:
            self._factory.on_queue_empty(handler)
        return handler

    def on_participant_update(self, handler: ParticipantHandler) -> ParticipantHandler:
        """Decorator: called with ``(call, participants)`` when VC members change."""
        self._participant_handlers.append(handler)
        if self._factory is not None:
            self._factory.on_participant_update(handler)
        return handler

    def on_error(self, handler: ErrorHandler) -> ErrorHandler:
        """Decorator: called with ``(call, exc)`` on watchdog/stream failures."""
        self._error_handlers.append(handler)
        if self._factory is not None:
            self._factory.on_error(handler)
        return handler

    async def start(self) -> None:
        """Start the MTProto user session (no-op if an already connected client was passed)."""
        async with self._lifecycle_lock:
            if self._factory is None:
                await self._start()

    async def _start(self) -> None:
        if self._client is None:
            self._client = build_user_client(self._credentials)
        if self._adapter is None:
            self._adapter = detect_adapter(self._client)
        await self._adapter.ensure_started()
        factory = GroupCallFactory(
            self._adapter,
            bot=self._bot,
            config=self._config,
            extractor_registry=self._extractor_registry,
        )
        for h_start in self._track_start_handlers:
            factory.on_track_start(h_start)
        for h_end in self._track_end_handlers:
            factory.on_track_end(h_end)
        for h_empty in self._queue_empty_handlers:
            factory.on_queue_empty(h_empty)
        for h_part in self._participant_handlers:
            factory.on_participant_update(h_part)
        for h_err in self._error_handlers:
            factory.on_error(h_err)
        self._factory = factory
        logger.info(
            "AyClient started (adapter=%s, session=%s)",
            self._adapter.client_name,
            getattr(getattr(self._adapter.raw_client, "me", None), "id", "?"),
        )

    async def stop(self, chat_id: int | str | None = None) -> bool | None:
        """Shutdown.

        - ``await client.stop()`` — leave every call and stop the MTProto session.
        - ``await client.stop(chat_id)`` — stop playback and leave that chat.
        """
        if chat_id is None:
            async with self._lifecycle_lock:
                factory, self._factory = self._factory, None
                try:
                    if factory is not None:
                        await factory.leave_all()
                finally:
                    if self._adapter is not None:
                        await self._adapter.stop_client()
            return None
        return await self.end_call(chat_id)

    #: Alias for :meth:`stop` — both share the same overloaded signature.
    end = stop

    async def __aenter__(self) -> AyClient:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()

    async def run(self) -> None:
        """Start the client, wait until interrupted, and cleanly leave all calls."""
        from . import idle

        await self.start()
        try:
            await idle()
        finally:
            await self.stop()

    def _require_factory(self) -> GroupCallFactory:
        if self._factory is None:
            raise NotJoined("AyClient not started — call await client.start() first.")
        return self._factory

    def _call(self, chat_id: int | str) -> GroupCall:
        return self._require_factory()._require(chat_id)

    async def resolve_linked_chat(self, chat_id: int | str) -> int:
        """Resolve the linked channel (or discussion group) ID for ``chat_id``."""
        return await self._require_factory().resolve_linked_chat(chat_id)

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
    ) -> tuple[Any, bool]:
        """Play (or queue) ``source`` in ``chat_id`` (groups, supergroups, & channels).

        This is the single entry point most bot authors use.  It auto-joins, handles
        Telegram media resolution, and returns immediately.

        :param chat_id: target group / supergroup / channel.
        :param source: local path, song query, URL, Telegram message, or :class:`~aytgcalls.AudioSource`.
        :param force: if ``True``, jump the queue and start now.
        :param video: if ``True``, stream both audio and video together.
        :param video_quality: resolution/fps preset (``VideoQuality`` or ``"720p"``, ``"1080p"``, ...).
        :param join_as: optional peer to join as (``"channel"`` to stream as a Channel, ``@username``, or ``"self"``).
        :param auto_start: automatically start a VC / channel live stream if none is active.
        :param linked: if ``True``, resolve ``chat_id``'s linked channel and play there.
        :returns: ``(track, started_now)`` — ``started_now`` is ``False`` when queued.
        """
        return await self._require_factory().play(
            chat_id,
            source,
            force=force,
            video=video,
            video_quality=video_quality,
            join_as=join_as,
            auto_start=auto_start,
            linked=linked,
        )

    #: Alias for :meth:`play` — kept for backward compat with ``/add`` commands.
    add = play

    async def join(self, chat_id: int | str, **kwargs: Any) -> GroupCall:
        """Join ``chat_id`` without playing anything."""
        return await self._require_factory().get_or_create(chat_id, **kwargs)

    async def leave(self, chat_id: int | str) -> bool:
        """Leave the voice chat in ``chat_id``."""
        return await self._require_factory().leave(chat_id)

    async def leave_all(self) -> None:
        """Leave every active voice chat concurrently."""
        if self._factory is not None:
            await self._factory.leave_all()

    async def end_call(self, chat_id: int | str) -> bool:
        """Stop playback, clear the queue and fully tear down ``chat_id``."""
        return await self._require_factory().end(chat_id)

    async def stop_playback(self, chat_id: int | str) -> None:
        """Stop audio in ``chat_id`` but stay in the call."""
        await self._require_factory().stop_playback(chat_id)

    async def pause(self, chat_id: int | str) -> None:
        """Pause playback in ``chat_id`` (audio stays alive via silence)."""
        await self._require_factory().pause(chat_id)

    async def resume(self, chat_id: int | str) -> None:
        """Resume paused playback in ``chat_id``."""
        await self._require_factory().resume(chat_id)

    async def skip(self, chat_id: int | str) -> Any:
        """Skip the current track, advancing the queue."""
        return await self._require_factory().skip(chat_id)

    async def previous(self, chat_id: int | str) -> Any:
        """Go back to the previously played track."""
        return await self._require_factory().previous(chat_id)

    async def seek(self, chat_id: int | str, position: float) -> float:
        """Jump to ``position`` seconds. Returns the position we landed at."""
        return await self._require_factory().seek(chat_id, position)

    async def forward(self, chat_id: int | str, seconds: float = 10.0) -> float:
        """Skip forward by ``seconds`` (default 10). Returns new position."""
        return await self._require_factory().forward(chat_id, seconds)

    async def rewind(self, chat_id: int | str, seconds: float = 10.0) -> float:
        """Skip backward by ``seconds`` (default 10). Returns new position."""
        return await self._require_factory().rewind(chat_id, seconds)

    async def replay(self, chat_id: int | str) -> float:
        """Restart the current track from the beginning."""
        return await self._require_factory().replay(chat_id)

    async def remove(self, chat_id: int | str, index: int) -> Any:
        """Remove the track at ``index`` from the pending queue. Returns it or ``None``."""
        return await self._require_factory().remove(chat_id, index)

    async def move(self, chat_id: int | str, source_index: int, target_index: int) -> bool:
        """Reorder the pending queue by moving a track. Returns ``True`` on success."""
        return await self._require_factory().move(chat_id, source_index, target_index)

    async def shuffle(self, chat_id: int | str) -> None:
        """Shuffle the pending queue in ``chat_id``."""
        await self._require_factory().shuffle(chat_id)

    def get_queue(self, chat_id: int | str) -> list[AudioSource]:
        """Return the pending queue of upcoming tracks for ``chat_id``."""
        return self._require_factory().get_queue(chat_id)

    async def stats(self) -> EngineStats:
        """Return client-wide telemetry: active calls, queue lengths, and FFmpeg health."""
        if self._factory is None:
            return EngineStats(max_concurrent_calls=self._config.max_concurrent_calls)
        return await self._factory.stats()

    async def clear_queue(self, chat_id: int | str) -> int:
        """Drop all pending tracks. Returns how many were removed."""
        return await self._require_factory().clear_queue(chat_id)

    async def loop(self, chat_id: int | str, value: Any = None) -> Any:
        """Get or set the loop mode.

        :param value: ``"off"``, ``"track"``, ``"queue"``, an ``int`` (times), or ``None``
            to just read the current mode.
        :returns: the active :class:`~aytgcalls.LoopMode`.
        """
        return await self._require_factory().loop(chat_id, value)

    async def volume(self, chat_id: int | str, percent: float) -> None:
        """Set playback volume to ``percent`` (100 = unity)."""
        await self._require_factory().set_volume(chat_id, percent)

    async def mute(self, chat_id: int | str) -> None:
        """Server-side mute our participant in ``chat_id``."""
        await self._require_factory().mute(chat_id)

    async def unmute(self, chat_id: int | str) -> None:
        """Server-side unmute our participant in ``chat_id``."""
        await self._require_factory().unmute(chat_id)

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
        """Start streaming ``source`` as video (or cover image) in ``chat_id``."""
        await self._require_factory().play_video(
            chat_id,
            source,
            quality=quality,
            join_as=join_as,
            auto_start=auto_start,
            linked=linked,
        )

    async def pause_video(self, chat_id: int | str) -> None:
        """Pause outgoing video frames in ``chat_id``."""
        await self._require_factory().pause_video(chat_id)

    async def resume_video(self, chat_id: int | str) -> None:
        """Resume paused video stream in ``chat_id``."""
        await self._require_factory().resume_video(chat_id)

    async def stop_video(self, chat_id: int | str) -> None:
        """Stop video streaming (audio continues)."""
        await self._require_factory().stop_video(chat_id)

    def is_playing_video(self, chat_id: int | str) -> bool:
        """Whether video is currently active in ``chat_id``."""
        return self._require_factory().is_playing_video(chat_id)

    async def set_filter(
        self, chat_id: int | str, audio_filter: AudioFilter | str | None
    ) -> AudioFilter:
        """Apply a real-time NumPy DSP filter (``bass_boost``, ``8d``, ``karaoke``, ``none``)."""
        return await self._require_factory().set_filter(chat_id, audio_filter)

    def get_filter(self, chat_id: int | str) -> AudioFilter:
        """Active DSP filter for ``chat_id``."""
        return self._require_factory().audio_filter(chat_id)

    def get_call(self, chat_id: int | str) -> GroupCall | None:
        """The :class:`~aytgcalls.GroupCall` for ``chat_id``, or ``None``."""
        factory = self._factory
        return factory.get(chat_id) if factory is not None else None

    def now_playing(self, chat_id: int | str) -> Any:
        """Current track info for ``chat_id``, or ``None``."""
        factory = self._require_factory()
        return factory.now_playing(chat_id)

    def position(self, chat_id: int | str) -> float:
        """Playback position in seconds for ``chat_id`` (0 if not joined)."""
        return self._require_factory().position(chat_id)

    def time(self, chat_id: int | str) -> float:
        """Elapsed playback time in seconds for ``chat_id``."""
        return self._require_factory().time(chat_id)

    async def send_frame(self, chat_id: int | str, pcm: bytes) -> None:
        """Push raw 48 kHz stereo s16le PCM audio bytes into ``chat_id``."""
        await self._require_factory().send_frame(chat_id, pcm)

    @property
    def ping(self) -> float | None:
        """Average signaling latency in ms across active calls, or ``None``."""
        return self._factory.ping if self._factory is not None else None

    async def measure_ping(self, chat_id: int | str) -> float:
        """Measure signaling round-trip latency (ms) to Telegram's SFU for ``chat_id``."""
        return await self._require_factory().measure_ping(chat_id)

    _cpu_last: tuple[float, float] | None = None

    @staticmethod
    def cpu_usage() -> float:
        """Return process CPU time percentage over the Python interpreter's CPU counters."""
        times = os.times()
        elapsed = _time.monotonic()
        cur_cpu = times.user + times.system
        if AyClient._cpu_last is None:
            AyClient._cpu_last = (cur_cpu, elapsed)
            return 0.0
        prev_cpu, prev_wall = AyClient._cpu_last
        dt = max(1e-6, elapsed - prev_wall)
        AyClient._cpu_last = (cur_cpu, elapsed)
        cpus = os.cpu_count() or 1
        return round(min(100.0, max(0.0, ((cur_cpu - prev_cpu) / (dt * cpus)) * 100.0)), 2)

    @staticmethod
    def clear_cache() -> None:
        """Clear stream URL resolution & verified chat caches."""
        from .call.factory import GroupCallFactory

        GroupCallFactory.clear_cache()

    def duration(self, chat_id: int | str) -> float | None:
        """Track duration in seconds for ``chat_id``, or ``None``."""
        return self._require_factory().duration(chat_id)

    def get_volume(self, chat_id: int | str) -> float:
        """Current volume (0–200) for ``chat_id`` (100 if not joined)."""
        return self._require_factory().volume(chat_id)

    def playback_state(self, chat_id: int | str) -> Any:
        """Current :class:`~aytgcalls.PlaybackState` for ``chat_id``."""
        return self._require_factory().playback_state(chat_id)

    async def get_stats(self, chat_id: int | str) -> Any:
        """Live :class:`~aytgcalls.CallStats` for ``chat_id``, or ``None``."""
        return await self._require_factory().get_stats(chat_id)

    async def get_participants(self, chat_id: int | str, *, limit: int = 100) -> list[dict[str, Any]]:
        """List participants currently in the voice chat."""
        return await self._require_factory().get_participants(chat_id, limit=limit)

    async def set_title(self, chat_id: int | str, title: str) -> None:
        """Rename the voice chat / channel live stream (admin only)."""
        await self._require_factory().set_title(chat_id, title)

    async def raise_hand(self, chat_id: int | str, raised: bool = True) -> None:
        """Raise or lower our hand in ``chat_id``."""
        await self._require_factory().raise_hand(chat_id, raised)

    async def send_call_message(
        self,
        chat_id: int | str,
        text: str,
        *,
        send_as: Any = None,
        allow_paid_stars: int | None = None,
    ) -> Any:
        """Send a live chat message inside ``chat_id``'s VC / channel live stream."""
        return await self._require_factory().send_call_message(
            chat_id, text, send_as=send_as, allow_paid_stars=allow_paid_stars
        )

    async def export_invite(self, chat_id: int | str, *, can_self_unmute: bool = False) -> str:
        """Export an invite link for ``chat_id``'s voice chat / live stream."""
        return await self._require_factory().export_invite(
            chat_id, can_self_unmute=can_self_unmute
        )

    async def toggle_recording(
        self,
        chat_id: int | str,
        *,
        start: bool = True,
        video: bool = False,
        title: str | None = None,
    ) -> Any:
        """Start or stop server-side call recording in ``chat_id`` (admin only)."""
        return await self._require_factory().toggle_recording(
            chat_id, start=start, video=video, title=title
        )

    async def toggle_settings(
        self,
        chat_id: int | str,
        *,
        join_muted: bool | None = None,
        messages_enabled: bool | None = None,
        reset_invite_hash: bool | None = None,
    ) -> Any:
        """Toggle voice chat / live stream settings in ``chat_id``."""
        return await self._require_factory().toggle_settings(
            chat_id,
            join_muted=join_muted,
            messages_enabled=messages_enabled,
            reset_invite_hash=reset_invite_hash,
        )

    async def discard_call(self, chat_id: int | str) -> None:
        """End/discard the voice chat or channel live stream for everyone."""
        await self._require_factory().discard_call(chat_id)

    def is_connected(self, chat_id: int | str) -> bool:
        """Whether we are currently in the voice chat for ``chat_id``."""
        call = self.get_call(chat_id)
        return call.is_connected if call is not None else False

    @property
    def active_calls(self) -> dict[int | str, GroupCall]:
        """All currently joined calls."""
        return self._factory.calls if self._factory is not None else {}

    def __len__(self) -> int:
        return len(self.active_calls)

    def __repr__(self) -> str:
        n = len(self.active_calls)
        return f"<AyClient calls={n}>"
