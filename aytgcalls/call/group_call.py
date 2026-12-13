"""The public :class:`GroupCall` API.

Ties the four layers together::

    discovery (Kurigram)  ->  signaling (phone.*)  ->  transport (aiortc)  ->  player (FFmpeg)

Everything is async, nothing blocks the Kurigram update loop, and every task/process is
cancelled and awaited on :meth:`GroupCall.leave`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace as dataclass_replace
from typing import Any

from ..adapters import BaseClientAdapter, detect_adapter
from ..config import CallConfig
from ..exceptions import (
    AlreadyJoined,
    AytgcallsError,
    NotInGroup,
    NotJoined,
    TelegramCallError,
    TransportError,
)
from ..logger import dump_signaling, get_logger
from ..media.extractors import ExtractorRegistry
from ..media.filters import AudioFilter
from ..media.telegram import TelegramDownloader, is_telegram_media
from ..media.volume import telegram_volume
from ..player.player import Player
from ..player.queue import TrackQueue
from ..telegram.discovery import (
    DiscoveredCall,
    invalidate_discovered_call,
    invalidate_verified_chat,
)
from ..telegram.updates import CallUpdateEvent
from ..transport.sdp import parse_join_response
from ..transport.track import PcmStreamTrack
from ..transport.video import H264StreamTrack
from ..transport.webrtc import TelegramTransport
from ..types import (
    AudioSource,
    CallStats,
    DisconnectReason,
    LoopMode,
    PlaybackState,
    StreamEndReason,
    TrackInfo,
    VideoQuality,
)
from .reconnect import BackoffPolicy, ReconnectManager

logger = get_logger("call")

__all__ = ["GroupCall", "AyCall"]

StreamEndHandler = Callable[["GroupCall", AudioSource, StreamEndReason], Awaitable[None] | None]
TrackStartHandler = Callable[["GroupCall", AudioSource], Awaitable[None] | None]
QueueEmptyHandler = Callable[["GroupCall"], Awaitable[None] | None]
ErrorHandler = Callable[["GroupCall", BaseException], Awaitable[None] | None]
DisconnectHandler = Callable[["GroupCall", DisconnectReason], Awaitable[None] | None]
ParticipantHandler = Callable[["GroupCall", list[Any]], Awaitable[None] | None]


class GroupCall:
    """Publish audio into one Telegram group voice chat.

    ``client`` may be a user session from **Kurigram**, **Pyrogram**, **Hydrogram**,
    **Telethon**, or a :class:`~aytgcalls.adapters.BaseClientAdapter`. Passing a bot
    session raises ``BotClientNotAllowed`` at join time.
    """

    def __init__(
        self,
        client: Any,
        chat_id: int | str | None = None,
        *,
        bot: Any = None,
        config: CallConfig | None = None,
        queue: TrackQueue | None = None,
        extractor_registry: ExtractorRegistry | None = None,
    ) -> None:
        self._adapter: BaseClientAdapter = detect_adapter(client)
        self.client = self._adapter.raw_client
        self._bot = bot
        self.config = config or CallConfig()
        self.stats = CallStats()

        self._track = PcmStreamTrack(stats=self.stats)
        self._video_track = H264StreamTrack(stats=self.stats)
        self.player = Player(
            self._track,
            video_track=self._video_track,
            config=self.config,
            queue=queue or TrackQueue(max_size=self.config.max_queue_size),
            on_stream_end=self._handle_stream_end,
            on_track_start=self._handle_track_start,
            on_queue_empty=self._handle_queue_empty,
            on_error=self._handle_error,
            extractor_registry=extractor_registry,
        )

        self._transport: TelegramTransport | None = None
        self._discovered: DiscoveredCall | None = None
        self._chat_id: int | str | None = chat_id
        self._downloader = TelegramDownloader(
            self.client, bot=bot, directory=self.config.download_dir,
        )
        self._auto_leave_task: asyncio.Task[None] | None = None
        self._join_as: Any = None
        self._invite_hash: str | None = None
        self._joined = asyncio.Event()
        self._leaving = False
        self._closed = False
        self._lock = asyncio.Lock()

        self._keepalive_task: asyncio.Task[None] | None = None
        self._auto_paused_empty = False
        self._listeners: set[tuple[str, int]] = set()
        self._self_id: int | None = None
        self._reconnect = ReconnectManager(
            self._reconnect_once,
            policy=BackoffPolicy(
                initial_delay=self.config.reconnect_initial_delay,
                max_delay=self.config.reconnect_max_delay,
                max_attempts=self.config.reconnect_max_attempts,
                jitter=self.config.reconnect_jitter,
            ),
            on_give_up=lambda _exc: self.leave(reason=DisconnectReason.TRANSPORT_FAILED),
        )

        self._stream_end_handlers: list[StreamEndHandler] = []
        self._track_start_handlers: list[TrackStartHandler] = []
        self._queue_empty_handlers: list[QueueEmptyHandler] = []
        self._error_handlers: list[ErrorHandler] = []
        self._disconnect_handlers: list[DisconnectHandler] = []
        self._participant_handlers: list[ParticipantHandler] = []
        self._ping_ms: float | None = None

        # Auto-leave when the queue runs dry, cancelled the moment playback resumes.
        self.player.state.on_change(self._on_player_state)

    @property
    def adapter(self) -> BaseClientAdapter:
        """The MTProto client adapter driving this call."""
        return self._adapter

    def get_queue(self) -> list[AudioSource]:
        """Return upcoming queued tracks in order."""
        return self.queue.get_queue()

    @property
    def queue(self) -> TrackQueue:
        return self.player.queue

    @property
    def is_connected(self) -> bool:
        return self._joined.is_set()

    @property
    def is_reconnecting(self) -> bool:
        """Whether the call is waiting for or attempting a transport reconnect."""
        return self._reconnect.is_running

    @property
    def chat_id(self) -> int | str | None:
        return self._chat_id

    @property
    def ssrc(self) -> int | None:
        return self._transport.ssrc if self._transport else None

    @property
    def video_ssrc(self) -> int | None:
        return self._transport.video_ssrc if self._transport else None

    @property
    def playback_state(self) -> PlaybackState:
        return self.player.playback_state

    def __repr__(self) -> str:
        return (
            f"<GroupCall chat={self._chat_id} connected={self.is_connected} "
            f"state={self.playback_state.value}>"
        )

    def on_stream_end(self, handler: StreamEndHandler) -> StreamEndHandler:
        """Decorator: called with ``(call, source, reason)`` when a track finishes."""
        self._stream_end_handlers.append(handler)
        return handler

    #: Alias matching high-level naming.
    on_track_end = on_stream_end

    def on_track_start(self, handler: TrackStartHandler) -> TrackStartHandler:
        """Decorator: called with ``(call, source)`` when playback starts a track."""
        self._track_start_handlers.append(handler)
        return handler

    def on_queue_empty(self, handler: QueueEmptyHandler) -> QueueEmptyHandler:
        """Decorator: called with ``(call,)`` when the queue drains to idle."""
        self._queue_empty_handlers.append(handler)
        return handler

    def on_error(self, handler: ErrorHandler) -> ErrorHandler:
        """Decorator: called with ``(call, exc)`` on stream/watchdog failures."""
        self._error_handlers.append(handler)
        return handler

    def on_disconnect(self, handler: DisconnectHandler) -> DisconnectHandler:
        """Decorator: called with ``(call, reason)`` when the call ends."""
        self._disconnect_handlers.append(handler)
        return handler

    def on_participant_update(self, handler: ParticipantHandler) -> ParticipantHandler:
        """Decorator: called with ``(call, participants)`` when VC participants change."""
        self._participant_handlers.append(handler)
        return handler

    def _handle_track_start(self, source: AudioSource) -> None:
        for handler in self._track_start_handlers:
            try:
                result = handler(self, source)
                if asyncio.iscoroutine(result):
                    asyncio.ensure_future(result)
            except Exception:
                logger.exception("on_track_start handler failed")

    def _handle_queue_empty(self) -> None:
        for handler in self._queue_empty_handlers:
            try:
                result = handler(self)
                if asyncio.iscoroutine(result):
                    asyncio.ensure_future(result)
            except Exception:
                logger.exception("on_queue_empty handler failed")

    def _handle_error(self, exc: BaseException) -> None:
        for handler in self._error_handlers:
            try:
                result = handler(self, exc)
                if asyncio.iscoroutine(result):
                    asyncio.ensure_future(result)
            except Exception:
                logger.exception("on_error handler failed")

    def _handle_stream_end(self, source: AudioSource, reason: StreamEndReason) -> None:
        # A looping track is about to play again, so keep its download around.
        repeating = self.queue.current is not None and self.queue.current.id == source.id
        if not repeating and self._downloader.owns(source):
            self._downloader.release(source)
        for handler in self._stream_end_handlers:
            try:
                result = handler(self, source, reason)
                if asyncio.iscoroutine(result):
                    asyncio.ensure_future(result)
            except Exception:
                logger.exception("on_stream_end handler failed")

    async def _fire_disconnect(self, reason: DisconnectReason) -> None:
        logger.info("Disconnected: %s", reason.value)
        for handler in self._disconnect_handlers:
            try:
                result = handler(self, reason)
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                logger.exception("on_disconnect handler failed")

    async def join(
        self,
        chat_id: int | str,
        *,
        join_as: Any = None,
        invite_hash: str | None = None,
        auto_start: bool | None = None,
        start_scheduled: bool | None = None,
        title: str | None = None,
    ) -> None:
        """Join the active voice chat or channel live stream in ``chat_id``.

        :param join_as: ``None`` / ``"self"``, ``"channel"`` (join as the channel itself),
            an ``@username`` / numeric peer ID, or a raw ``InputPeer``.
        :param auto_start: override :attr:`CallConfig.auto_start` to create a call if none exists.
        :param start_scheduled: override :attr:`CallConfig.start_scheduled`.
        :raises BotClientNotAllowed: the client is a bot session.
        :raises GroupCallNotFound: no voice chat is running in that chat.
        """
        t0 = time.perf_counter()
        await self._reconnect.wait()
        async with self._lock:
            if self._closed or self._leaving:
                raise NotJoined("This call has closed. Create a new GroupCall to join again.")
            if self._joined.is_set():
                raise AlreadyJoined(f"Already joined the voice chat in {self._chat_id!r}")
            me = await self._adapter.ensure_user_session()
            self._self_id = getattr(me, "id", None)
            self._chat_id = chat_id
            effective_join_as = join_as if join_as is not None else self.config.default_join_as
            self._invite_hash = invite_hash

            transport = TelegramTransport(
                self._track,
                ice_servers=self.config.ice_servers,
                connect_timeout=self.config.connect_timeout,
                opus_bitrate=self.config.opus_bitrate,
                stats=self.stats,
                video_track=self._video_track,
                reuse_certificate=self.config.reuse_dtls_certificate,
            )
            self._transport = transport
            prepare_task = asyncio.create_task(transport.prepare())
            effective_auto_start = (
                self.config.auto_start if auto_start is None else auto_start
            )
            effective_start_scheduled = (
                self.config.start_scheduled if start_scheduled is None else start_scheduled
            )
            try:
                async def _discover_and_connect(*, force_refresh: bool = False) -> None:
                    active_transport = self._transport
                    active_prepare = prepare_task if not prepare_task.done() or active_transport is transport else None
                    if active_transport is None:
                        active_transport = TelegramTransport(
                            self._track,
                            ice_servers=self.config.ice_servers,
                            connect_timeout=self.config.connect_timeout,
                            opus_bitrate=self.config.opus_bitrate,
                            stats=self.stats,
                            video_track=self._video_track,
                            reuse_certificate=self.config.reuse_dtls_certificate,
                        )
                        self._transport = active_transport
                    if active_prepare is None:
                        active_prepare = asyncio.create_task(active_transport.prepare())
                    self._discovered, active_payload = await asyncio.gather(
                        self._adapter.discover_call(
                            chat_id,
                            auto_start=effective_auto_start,
                            start_scheduled=effective_start_scheduled,
                            title=title,
                            enrich=effective_start_scheduled,
                            force_refresh=force_refresh,
                        ),
                        active_prepare,
                    )
                    assert self._discovered is not None
                    self._join_as = (
                        await self._adapter.resolve_join_as_peer(
                            self._discovered.peer, effective_join_as
                        )
                        if effective_join_as is not None
                        else None
                    )
                    await self._connect(active_transport, active_payload)

                try:
                    await _discover_and_connect()
                except (NotInGroup, TelegramCallError) as exc:
                    err_text = str(exc).upper()
                    if isinstance(exc, TelegramCallError) and any(
                        token in err_text
                        for token in ("GROUPCALL_INVALID", "GROUPCALL_JOIN_MISSING", "MIGRATE")
                    ):
                        invalidate_discovered_call(self.client, chat_id)
                        self._adapter.invalidate_cache(chat_id)
                        await _discover_and_connect(force_refresh=True)
                    elif self.config.auto_join_chat and (
                        isinstance(exc, NotInGroup)
                        or any(
                            token in err_text
                            for token in (
                                "USER_NOT_PARTICIPANT",
                                "CHANNEL_PRIVATE",
                                "GROUPCALL_FORBIDDEN",
                            )
                        )
                    ):
                        invalidate_verified_chat(self.client, chat_id)
                        invalidate_discovered_call(self.client, chat_id)
                        self._adapter.invalidate_cache(chat_id)
                        if not await self._adapter.ensure_assistant_in_chat(
                            chat_id, bot=self._bot, force_check=True
                        ):
                            raise
                        await _discover_and_connect(force_refresh=True)
                    else:
                        raise
            except BaseException:
                self._joined.clear()
                self._discovered = None
                self._adapter.invalidate_cache(chat_id)
                if not prepare_task.done():
                    prepare_task.cancel()
                    with contextlib.suppress(BaseException):
                        await prepare_task
                active, self._transport = self._transport, None
                if active is not None and active is not transport:
                    await active.close()
                await transport.close()
                raise
            self._start_keepalive()
            self._subscribe_updates()
            self._joined.set()
            self.stats.join_ms = round((time.perf_counter() - t0) * 1000, 2)
        logger.info("Joined voice chat in %s (ssrc=%s, %.1f ms)", chat_id, self.ssrc, self.stats.join_ms)

    async def _connect(
        self,
        transport: TelegramTransport | None = None,
        payload: Any = None,
    ) -> None:
        """Prepare the transport, run ``phone.joinGroupCall``, and bring up media."""
        assert self._discovered is not None
        if transport is None:
            transport = TelegramTransport(
                self._track,
                ice_servers=self.config.ice_servers,
                connect_timeout=self.config.connect_timeout,
                opus_bitrate=self.config.opus_bitrate,
                stats=self.stats,
                video_track=self._video_track,
                reuse_certificate=self.config.reuse_dtls_certificate,
            )
            self._transport = transport
        try:
            if payload is None:
                payload = await transport.prepare()
            dump_signaling(logger, "join payload", payload.to_json())
            result = await self._adapter.join_group_call(
                self._discovered.input_call,
                params_json=payload.to_data_json(),
                join_as=self._join_as,
                muted=self.config.join_muted,
                video_stopped=True,
                invite_hash=self._invite_hash,
            )
            response = parse_join_response(result.params)
            if response.is_stream:
                raise TransportError(
                    "This voice chat is an RTMP/stream broadcast; audio cannot be published "
                    "over WebRTC. See PROTOCOL.md §7."
                )
            await transport.connect(response)
            self._listeners.clear()
        except BaseException:
            self._transport = None
            await transport.close()
            raise

    async def leave(self, *, reason: DisconnectReason = DisconnectReason.REQUESTED) -> None:
        """Stop playback, tell Telegram we left, and release every resource."""
        if self._leaving or self._closed:
            return
        self._leaving = True
        try:
            self._cancel_auto_leave()
            await self._reconnect.cancel()
            await self._stop_keepalive()
            async with self._lock:
                await self._stop_keepalive()
                self._unsubscribe_updates()
                with contextlib.suppress(Exception):
                    await self.player.stop()
                await self.player.close()

                transport, self._transport = self._transport, None
                source = transport.ssrc if transport is not None else None
                if transport is not None:
                    await transport.close()
                self._track.stop()
                if self._video_track is not None:
                    self._video_track.stop()

                if self._discovered is not None and source is not None and self._joined.is_set():
                    try:
                        await self._adapter.leave_group_call(self._discovered.input_call, source)
                    except TelegramCallError as exc:
                        logger.warning("phone.leaveGroupCall failed (ignoring): %s", exc)
                self._joined.clear()
                self._downloader.cleanup()
                if self._chat_id is not None:
                    invalidate_discovered_call(self.client, self._chat_id)
                    self._adapter.invalidate_cache(self._chat_id)
                self._closed = True
        finally:
            self._leaving = False
        await self._fire_disconnect(reason)

    def _require_joined(self) -> None:
        if not self._joined.is_set():
            raise NotJoined("Not joined to a voice chat; call await call.join(chat_id) first.")

    async def play(
        self,
        source: Any,
        *,
        chat_id: int | str | None = None,
        force: bool = False,
        video: bool = False,
        video_quality: VideoQuality | str = VideoQuality.HD_720p,
        join_as: Any = None,
        auto_start: bool | None = None,
    ) -> tuple[AudioSource, bool]:
        """Play anything (groups, supergroups, & channels), handling everything else on its own.

        This is the only entry point you need:

        * **auto-joins** the voice chat / channel live stream if we are not in it yet;
        * **auto-queues** when something is already playing (no separate ``add``);
        * accepts a local path, an ``http(s)`` URL, **or a Telegram voice note / audio /
          document / video message**, which is downloaded through the same session;
        * set ``video=True`` to stream audio + video together in one call;
        * pass ``join_as="channel"`` (or a channel username/ID) to stream as a Channel;
        * the queue advances by itself, and the call **auto-leaves** when it runs dry.

        :param source: path, URL, Kurigram ``Message``, media object, or ``AudioSource``.
        :param chat_id: needed only if it was not given to the constructor.
        :param force: jump the queue and start this track immediately.
        :param video: also stream video from ``source`` when playback starts now.
        :param video_quality: resolution/fps preset (``VideoQuality`` or ``"720p"``, ``"1080p"``, ...).
        :param join_as: optional peer to join as (e.g. ``"channel"``, ``@channel``, ``"self"``).
        :param auto_start: create the voice chat / live stream automatically if none is active.
        :returns: ``(track, started_now)`` — ``started_now`` is ``False`` when it queued.
        """
        # A Telegram message/voice/audio has to be fetched before FFmpeg can see it.
        downloaded = None
        if is_telegram_media(source):
            downloaded = source = await self._downloader.resolve(source)

        video_source = source
        try:
            if (
                not self._joined.is_set()
                and source is not None
                and (chat_id is not None or self._chat_id is not None)
                and self.config.auto_join
            ):
                source = await self.player._resolve_source(source)
                if video:
                    video_source = await self.player._resolve_video_source(video_source)
            await self._ensure_joined(chat_id, join_as=join_as, auto_start=auto_start)
        except BaseException:
            if downloaded is not None:
                self._downloader.release(downloaded)
            raise
        self._cancel_auto_leave()

        if self.player.state.is_active and not force:
            track = await self.player.queue.add(source)
            self.player.prefetch_source(source)
            logger.info("Queued %s (position %d)", track.display_name, len(self.queue))
            return track, False
        if video:
            try:
                results = await asyncio.gather(
                    self.player.play(source),
                    self.player.play_video(video_source, quality=video_quality),
                    return_exceptions=True,
                )
                audio_result, video_result = results
                if isinstance(audio_result, BaseException):
                    raise audio_result
                if isinstance(video_result, BaseException):
                    raise video_result
            except BaseException:
                with contextlib.suppress(Exception):
                    await self.player.stop(clear_queue=False)
                raise
            await self._sync_video_state(stopped=False, paused=False)
            return audio_result, True
        return await self.player.play(source), True

    async def add(
        self,
        source: Any,
        *,
        chat_id: int | str | None = None,
        force: bool = False,
        video: bool = False,
        video_quality: VideoQuality | str = VideoQuality.HD_720p,
    ) -> tuple[AudioSource, bool]:
        """Alias for :meth:`play` — kept so ``/add`` style commands keep working."""
        return await self.play(
            source, chat_id=chat_id, force=force, video=video, video_quality=video_quality
        )

    async def _sync_video_state(
        self, *, stopped: bool | None = None, paused: bool | None = None
    ) -> None:
        """Best-effort signaling of video state via ``phone.EditGroupCallParticipant``."""
        if not self._joined.is_set() or self._discovered is None:
            return
        with contextlib.suppress(TelegramCallError, Exception):
            await self._adapter.edit_group_call_participant(
                self._discovered.input_call,
                participant=self._join_as,
                video_stopped=stopped,
                video_paused=paused,
            )

    async def play_video(
        self,
        source: Any,
        *,
        chat_id: int | str | None = None,
        quality: VideoQuality | str = VideoQuality.HD_720p,
        join_as: Any = None,
        auto_start: bool | None = None,
    ) -> None:
        """Start streaming a video (or cover image) into the group/channel call.

        :param source: path, URL, or YouTube query/URL to a video or image.
        :param chat_id: needed only if it was not given to the constructor.
        :param quality: ``VideoQuality`` preset or string (``"360p"``, ``"480p"``, ``"720p"``, ``"1080p"``, ``"source"``).
        :param join_as: optional peer to join as (e.g. ``"channel"``, ``@channel``, ``"self"``).
        :param auto_start: create the voice chat / live stream automatically if none is active.
        """
        if self._video_track is None:
            raise NotJoined("No video track — construct GroupCall with a video-capable config.")
        if is_telegram_media(source):
            source = await self._downloader.resolve(source)
        if not self._joined.is_set():
            source = await self.player._resolve_video_source(source)
        await self._ensure_joined(chat_id, join_as=join_as, auto_start=auto_start)
        await self.player.play_video(source, quality=quality)
        await self._sync_video_state(stopped=False, paused=False)

    async def pause_video(self) -> None:
        """Pause outgoing video frames (emits black frames so presentation SSRC stays alive)."""
        self._require_joined()
        await self.player.pause_video()
        await self._sync_video_state(paused=True)

    async def resume_video(self) -> None:
        """Resume paused video stream."""
        self._require_joined()
        await self.player.resume_video()
        await self._sync_video_state(paused=False, stopped=False)

    async def stop_video(self) -> None:
        """Stop streaming video (the audio track continues uninterrupted)."""
        await self.player.stop_video()
        await self._sync_video_state(stopped=True)

    @property
    def is_playing_video(self) -> bool:
        return self.player.is_playing_video

    async def send_frame(self, pcm: bytes) -> None:
        """Push raw PCM bytes (48 kHz stereo s16le) into a live stream (``RAW_PCM``)."""
        await self._ensure_joined()
        self._cancel_auto_leave()
        await self.player.send_frame(pcm)

    async def set_filter(self, audio_filter: AudioFilter | str | None) -> AudioFilter:
        """Apply a real-time NumPy DSP filter (``bass_boost``, ``8d``, ``karaoke``, ``none``)."""
        return await self.player.set_filter(audio_filter)

    @property
    def audio_filter(self) -> AudioFilter:
        return self.player.audio_filter

    async def _ensure_joined(
        self,
        chat_id: int | str | None = None,
        *,
        join_as: Any = None,
        auto_start: bool | None = None,
    ) -> None:
        """Join the voice chat if needed, using the chat id we were given."""
        if chat_id is not None and chat_id != self._chat_id and self._joined.is_set():
            raise AlreadyJoined(
                f"Already joined {self._chat_id!r}; use a separate AyCall (or AyFac) "
                f"for {chat_id!r}."
            )
        if self._joined.is_set():
            return
        target = chat_id if chat_id is not None else self._chat_id
        if target is None:
            raise NotJoined(
                "No chat id known. Either construct AyCall(client, chat_id) or call "
                "play(source, chat_id=...)."
            )
        if not self.config.auto_join:
            raise NotJoined("auto_join is disabled; call await join(chat_id) first.")
        logger.info("Auto-joining the voice chat in %s", target)
        try:
            await self.join(target, join_as=join_as, auto_start=auto_start)
        except AlreadyJoined:
            if not self.is_connected or self._chat_id != target:
                raise

    async def pause(self) -> None:
        self._require_joined()
        await self.player.pause()

    async def resume(self) -> None:
        self._require_joined()
        await self.player.resume()

    async def stop(self) -> None:
        """Stop everything: clear the queue, stop playback and leave the voice chat.

        Same as :meth:`end`. Use :meth:`stop_playback` to stop the audio but stay in the
        call.
        """
        await self.end()

    async def stop_playback(self, *, clear_queue: bool = True) -> None:
        """Stop the audio but stay in the voice chat."""
        self._require_joined()
        await self.player.stop(clear_queue=clear_queue)

    async def skip(self) -> AudioSource | None:
        self._require_joined()
        return await self.player.skip()

    async def previous(self) -> AudioSource | None:
        """Go back to the previously played track."""
        self._require_joined()
        return await self.player.previous()

    async def seek(self, position: float) -> float:
        """Jump to an absolute position, in seconds. Returns where we landed."""
        self._require_joined()
        return await self.player.seek(position)

    async def forward(self, seconds: float = 10.0) -> float:
        """Skip forward by ``seconds`` (default 10)."""
        self._require_joined()
        return await self.player.forward(seconds)

    async def rewind(self, seconds: float = 10.0) -> float:
        """Skip backward by ``seconds`` (default 10), clamped at the start."""
        self._require_joined()
        return await self.player.rewind(seconds)

    async def replay(self) -> float:
        """Restart the current track from the beginning."""
        self._require_joined()
        return await self.player.replay()

    async def shuffle(self) -> None:
        """Shuffle the pending queue."""
        await self.queue.shuffle()

    async def clear_queue(self) -> int:
        """Drop every pending track; the current one keeps playing."""
        return await self.queue.clear()

    async def remove(self, index: int) -> AudioSource | None:
        """Remove the track at ``index`` from the pending queue and return it.

        :returns: the removed :class:`AudioSource`, or ``None`` if the index was out of range.
        """
        try:
            return await self.queue.remove(index)
        except IndexError:
            return None

    async def move(self, source_index: int, target_index: int) -> bool:
        """Move the track at ``source_index`` to ``target_index`` in the pending queue.

        :returns: ``True`` if the move succeeded.
        """
        try:
            await self.queue.move(source_index, target_index)
            return True
        except IndexError:
            return False

    async def loop(self, value: Any = None) -> LoopMode:
        """One call for every repeat behaviour.

        ============================  ==========================================
        ``await call.loop(3)``        repeat the current track 3 more times
        ``await call.loop("track")``  repeat the current track forever
        ``await call.loop("queue")``  loop the whole queue
        ``await call.loop("shuffle")``shuffle now, then keep looping the queue
        ``await call.loop("off")``    stop looping
        ``await call.loop()``         just read the current mode
        ============================  ==========================================
        """
        if value is None:
            return self.queue.loop

        if isinstance(value, str) and value.strip().lower() in {"shuffle", "random", "mix"}:
            await self.queue.shuffle()
            self.queue.loop = LoopMode.QUEUE
            self.queue.auto_shuffle = True
            self.queue.loop_times = 0
            logger.info("Shuffled the queue and enabled queue loop")
            return self.queue.loop

        mode = LoopMode.from_any(value)
        self.queue.auto_shuffle = False
        if mode is LoopMode.TIMES:
            times = int(value) if not isinstance(value, LoopMode) else 1
            self.queue.loop_times = max(1, times)
            self.queue.loop = mode
            logger.info("Looping the current track %d more time(s)", self.queue.loop_times)
            return mode
        self.queue.loop_times = 0
        self.queue.loop = mode
        logger.info("Loop mode: %s", mode.value)
        return mode

    def __setattr__(self, name: str, value: Any) -> None:
        """Make ``call.loop = "queue"`` behave like ``call.set_loop("queue")``.

        ``loop`` is a method, so a plain assignment would silently replace it with a
        string and break every later call. Intercepting it keeps both styles working.
        """
        if name == "loop" and not callable(value):
            self.set_loop(value)
            return
        super().__setattr__(name, value)

    def set_loop(self, mode: Any) -> LoopMode:
        """Synchronous loop setter for simple modes (no shuffle)."""
        self.queue.loop = LoopMode.from_any(mode)
        if self.queue.loop is LoopMode.TIMES:
            self.queue.loop_times = max(1, int(mode))
        return self.queue.loop

    @property
    def position(self) -> float:
        """Seconds of the current track already sent."""
        return self.player.position

    @property
    def duration(self) -> float | None:
        """Length of the current track, or ``None`` for live streams."""
        return self.player.duration

    @property
    def volume(self) -> float:
        return self.player.volume

    @property
    def is_playing(self) -> bool:
        return self.player.is_playing

    @property
    def is_paused(self) -> bool:
        return self.player.is_paused

    @property
    def now_playing(self) -> TrackInfo:
        """One object with title, state, position, duration, loop mode and queue length."""
        return self.player.now_playing

    async def set_volume(self, percent: float, *, server_side: bool = False) -> None:
        """Set volume in percent (100 = unity).

        Local PCM gain always applies. ``server_side=True`` additionally asks Telegram to
        scale this participant for everyone via ``phone.editGroupCallParticipant``.
        """
        await self.player.set_volume(percent)
        if server_side:
            self._require_joined()
            assert self._discovered is not None
            await self._adapter.edit_group_call_participant(
                self._discovered.input_call,
                participant=self._join_as,
                volume=telegram_volume(percent),
            )

    async def mute(self, muted: bool = True) -> None:
        """Server-side mute/unmute of our own participant."""
        self._require_joined()
        assert self._discovered is not None
        await self._adapter.edit_group_call_participant(
            self._discovered.input_call, participant=self._join_as, muted=muted
        )

    async def unmute(self) -> None:
        """Server-side unmute of our own participant.

        Note that an admin-imposed mute with ``can_self_unmute=False`` cannot be undone
        from here — only an admin can lift it.
        """
        await self.mute(False)

    async def end(self) -> None:
        """Stop playback, clear the queue and leave the voice chat.

        The one-call teardown: equivalent to ``await stop()`` followed by ``await leave()``,
        but safe to call even when nothing is playing.
        """
        if self._joined.is_set():
            with contextlib.suppress(AytgcallsError):
                await self.player.stop()
        await self.leave()

    @property
    def loop_mode(self) -> LoopMode:
        """The active :class:`LoopMode` (set it with :meth:`loop`)."""
        return self.queue.loop

    def _on_player_state(self, previous: PlaybackState, current: PlaybackState) -> None:
        """Arm or disarm auto-leave as playback starts and stops.

        The player only reaches ``IDLE`` when the queue is exhausted, which is exactly the
        moment a music bot should get out of the call.
        """
        if current is PlaybackState.PLAYING:
            self._cancel_auto_leave()
        elif current is PlaybackState.IDLE and self.config.auto_leave:
            self._schedule_auto_leave()

    def _schedule_auto_leave(self) -> None:
        self._cancel_auto_leave()
        if self._leaving or not self._joined.is_set():
            return
        self._auto_leave_task = asyncio.ensure_future(self._auto_leave_after_delay())

    def _cancel_auto_leave(self) -> None:
        task, self._auto_leave_task = self._auto_leave_task, None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()

    async def _auto_leave_after_delay(self) -> None:
        """Leave once the queue has been empty for ``auto_leave_delay`` seconds."""
        try:
            await asyncio.sleep(self.config.auto_leave_delay)
            if self._leaving or not self._joined.is_set():
                return
            if self.player.state.is_active:
                return  # something started playing during the grace period
            if len(self.queue) or self.queue.current is not None:
                return  # a track was queued while we waited
            logger.info("Queue finished — leaving the voice chat automatically")
            await self.leave(reason=DisconnectReason.QUEUE_FINISHED)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Auto-leave failed")

    def _start_keepalive(self) -> None:
        if self._keepalive_task is None or self._keepalive_task.done():
            self._keepalive_task = asyncio.ensure_future(self._keepalive_loop())

    async def _stop_keepalive(self) -> None:
        task, self._keepalive_task = self._keepalive_task, None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _keepalive_loop(self) -> None:
        """``phone.CheckGroupCall`` on a timer; an empty result means the SFU dropped us."""
        interval = self.config.keepalive_interval
        misses = 0
        try:
            while True:
                await asyncio.sleep(interval)
                transport, discovered = self._transport, self._discovered
                if transport is None or discovered is None:
                    continue
                if transport.ice_state in {"closed", "failed"} or transport.dtls_state in {
                    "closed",
                    "failed",
                }:
                    logger.warning("WebRTC transport disconnected")
                    await self._handle_drop(DisconnectReason.TRANSPORT_FAILED)
                    return
                try:
                    t_ping = time.perf_counter()
                    alive = await self._adapter.check_group_call(
                        discovered.input_call, [transport.ssrc]
                    )
                    self._ping_ms = round((time.perf_counter() - t_ping) * 1000.0, 2)
                except TelegramCallError as exc:
                    err_up = str(exc).upper()
                    if any(t in err_up for t in ("GROUPCALL_FORBIDDEN", "GROUPCALL_INVALID", "MIGRATE")):
                        logger.warning("Terminal call error during keepalive (%s); resetting call state", exc)
                        reason = DisconnectReason.KICKED if "FORBIDDEN" in err_up else DisconnectReason.CALL_ENDED
                        await self.leave(reason=reason)
                        return
                    logger.warning("Keepalive failed: %s", exc)
                    misses += 1
                else:
                    misses = 0 if transport.ssrc in alive else misses + 1
                await transport.refresh_stats()
                if misses >= 2:
                    logger.error("SFU no longer knows our source; reconnecting")
                    await self._handle_drop(DisconnectReason.SFU_TIMEOUT)
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Keepalive loop crashed")
            raise

    def _subscribe_updates(self) -> None:
        if self._discovered is None:
            return
        self._adapter.subscribe_updates(getattr(self._discovered.input_call, "id", None), self._on_update)

    def _unsubscribe_updates(self) -> None:
        if self._discovered is not None:
            self._adapter.unsubscribe_updates(
                getattr(self._discovered.input_call, "id", None), self._on_update
            )

    async def _on_update(self, event: CallUpdateEvent) -> None:
        if event.kind == "discarded":
            logger.info("Voice chat was ended by an admin")
            await self.leave(reason=DisconnectReason.CALL_ENDED)
        elif event.kind == "connection":
            with contextlib.suppress(Exception):
                extra = parse_join_response(event.extra["params"])
                if self._transport is not None and extra.transport.candidates:
                    logger.debug("Applying %d late ICE candidates", len(extra.transport.candidates))
                    await self._transport.add_remote_candidates(extra)
        elif event.kind == "participants":
            await self._check_self_participant(event)
            participants = event.extra.get("participants", [])
            if self.config.auto_pause_when_empty and participants:
                await self._maybe_auto_pause_when_empty(participants)
            for handler in self._participant_handlers:
                try:
                    result = handler(self, participants)
                    if asyncio.iscoroutine(result):
                        asyncio.ensure_future(result)
                except Exception:
                    logger.exception("on_participant_update handler failed")

    async def _maybe_auto_pause_when_empty(self, participants: list[Any]) -> None:
        """Optionally pause playback if all other participants left, and resume on rejoin."""
        listener_left = False
        for p in participants:
            peer = getattr(p, "peer", None)
            if self._is_self_peer(peer):
                continue
            key = self._peer_key(peer)
            if key is None:
                continue
            if getattr(p, "left", False):
                listener_left = True
                self._listeners.discard(key)
            else:
                self._listeners.add(key)
        if self._listeners and self._auto_paused_empty and self.is_paused:
            logger.info("Participant joined — auto-resuming playback")
            await self.resume()
            self._auto_paused_empty = False
        elif listener_left and not self._listeners and self.is_playing:
            # Participant updates are deltas. Verify an empty set against Telegram
            # when we have a call, since some listeners may predate our subscription.
            if self._discovered is not None:
                try:
                    snapshot = await self.get_participants(limit=100)
                except (TelegramCallError, NotJoined):
                    return
                own_keys = {
                    ("user", self._self_id),
                    self._peer_key(self._join_as),
                }
                if any(
                    (p.get("peer_type", "user"), p.get("peer_id", p.get("user_id")))
                    not in own_keys for p in snapshot
                ) or self._listeners or not self.is_playing:
                    return
            logger.info("No active listeners in call — auto-pausing playback")
            await self.pause()
            self._auto_paused_empty = True

    @staticmethod
    def _peer_key(peer: Any) -> tuple[str, int] | None:
        for kind in ("user", "channel", "chat"):
            if (peer_id := getattr(peer, f"{kind}_id", None)) is not None:
                return kind, int(peer_id)
        return None

    def _is_self_peer(self, peer: Any) -> bool:
        me_id = self._self_id or getattr(getattr(self.client, "me", None), "id", None)
        if peer is None:
            return False
        if me_id is not None and getattr(peer, "user_id", None) == me_id:
            return True
        join_as_channel = getattr(self._join_as, "channel_id", None)
        if join_as_channel is not None and getattr(peer, "channel_id", None) == join_as_channel:
            return True
        return False

    async def _check_self_participant(self, event: CallUpdateEvent) -> None:
        current_ssrc = self.ssrc
        for participant in event.extra.get("participants", []):
            if not self._is_self_peer(getattr(participant, "peer", None)):
                continue
            part_source = getattr(participant, "source", None)
            if (
                getattr(participant, "left", False)
                and (not part_source or current_ssrc is None or int(part_source) == int(current_ssrc))
            ):
                logger.warning("We were removed from the voice chat")
                await self.leave(reason=DisconnectReason.KICKED)
                return
            if getattr(participant, "muted", False) and not getattr(
                participant, "can_self_unmute", True
            ):
                logger.warning(
                    "Server-side muted with can_self_unmute=False: an admin must unmute this "
                    "account, otherwise nobody will hear the audio."
                )

    async def _handle_drop(self, reason: DisconnectReason) -> None:
        """The media path died. Reconnect if configured, otherwise leave."""
        if not self.config.auto_reconnect:
            await self.leave(reason=reason)
            return
        async with self._lock:
            if self._leaving or self._closed or self.is_reconnecting:
                return
            if self._keepalive_task is asyncio.current_task():
                self._keepalive_task = None
            self._joined.clear()
            self._unsubscribe_updates()
            transport, self._transport = self._transport, None
            self._reconnect.start()
            if transport is not None:
                await transport.close()
            if self._leaving:
                return
        await self._fire_disconnect(reason)

    async def _reconnect_once(self) -> None:
        """One reconnect attempt: rediscover (the call id may have changed) and rejoin."""
        async with self._lock:
            if self._chat_id is None:
                raise AytgcallsError("Cannot reconnect: no chat id recorded")
            self._discovered = await self._adapter.discover_call(
                self._chat_id,
                auto_start=self.config.auto_start,
                start_scheduled=self.config.start_scheduled,
                force_refresh=True,
            )
            await self._connect()
            self._joined.set()
            self._subscribe_updates()
            self._start_keepalive()
            if self.is_playing_video:
                await self._sync_video_state(
                    stopped=False, paused=self._video_track.is_paused
                )
        logger.info("Rejoined voice chat in %s", self._chat_id)
        if self.player.playback_state in (PlaybackState.PLAYING, PlaybackState.PAUSED):
            logger.info("Playback continues on the new transport")

    @property
    def ping_ms(self) -> float | None:
        """Latest measured signaling round-trip latency in milliseconds."""
        return self._ping_ms

    async def measure_ping(self) -> float:
        """Measure round-trip latency to Telegram's SFU signaling via ``phone.CheckGroupCall``."""
        self._require_joined()
        assert self._discovered is not None and self._transport is not None
        t0 = time.perf_counter()
        await self._adapter.check_group_call(self._discovered.input_call, [self._transport.ssrc])
        self._ping_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return self._ping_ms

    async def get_stats(self) -> CallStats:
        """Refresh and return a point-in-time snapshot of transport statistics."""
        if self._transport is not None:
            await self._transport.refresh_stats()
        return dataclass_replace(self.stats)

    async def get_participants(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Return a list of participants in the voice chat.

        Each dict has ``user_id``, ``muted``, ``can_self_unmute``, ``is_speaking``,
        ``raise_hand`` and ``volume``.
        """
        self._require_joined()
        assert self._discovered is not None
        return await self._adapter.get_participants(
            self._discovered.input_call, limit=limit
        )

    async def set_title(self, title: str) -> None:
        """Rename the voice chat / channel live stream (requires admin rights)."""
        self._require_joined()
        assert self._discovered is not None
        await self._adapter.set_title(self._discovered.input_call, title)

    async def raise_hand(self, raised: bool = True) -> None:
        """Raise or lower our hand in the voice chat."""
        self._require_joined()
        assert self._discovered is not None
        await self._adapter.edit_group_call_participant(
            self._discovered.input_call, participant=self._join_as, raise_hand=raised
        )

    async def send_call_message(
        self, text: str, *, send_as: Any = None, allow_paid_stars: int | None = None
    ) -> Any:
        """Send a live chat message inside the group call / channel live stream (Layer 234)."""
        self._require_joined()
        assert self._discovered is not None
        peer = (
            await self._adapter.resolve_join_as_peer(self._discovered.peer, send_as)
            if send_as is not None
            else self._join_as
        )
        return await self._adapter.send_call_message(
            self._discovered.input_call,
            text,
            send_as=peer,
            allow_paid_stars=allow_paid_stars,
        )

    async def export_invite(self, *, can_self_unmute: bool = False) -> str:
        """Export an invite link for the active voice chat or channel live stream."""
        self._require_joined()
        assert self._discovered is not None
        return await self._adapter.export_invite(
            self._discovered.input_call, can_self_unmute=can_self_unmute
        )

    async def toggle_recording(
        self, *, start: bool = True, video: bool = False, title: str | None = None
    ) -> Any:
        """Start or stop Telegram server-side recording (admin only)."""
        self._require_joined()
        assert self._discovered is not None
        return await self._adapter.toggle_recording(
            self._discovered.input_call, start=start, video=video, title=title
        )

    async def toggle_settings(
        self,
        *,
        join_muted: bool | None = None,
        messages_enabled: bool | None = None,
        reset_invite_hash: bool | None = None,
    ) -> Any:
        """Toggle voice chat / live stream settings (join_muted, live chat messages)."""
        self._require_joined()
        assert self._discovered is not None
        return await self._adapter.toggle_settings(
            self._discovered.input_call,
            join_muted=join_muted,
            messages_enabled=messages_enabled,
            reset_invite_hash=reset_invite_hash,
        )

    async def discard_call(self) -> None:
        """Terminate/discard the voice chat or channel live stream for everyone (admin only)."""
        self._require_joined()
        assert self._discovered is not None
        input_call = self._discovered.input_call
        await self._adapter.discard_group_call(input_call)
        await self.leave(reason=DisconnectReason.CALL_ENDED)

    async def get_join_as_peers(self) -> list[Any]:
        """Return peers (user or channels) this account can join as in this chat."""
        self._require_joined()
        assert self._discovered is not None
        res = await self._adapter.get_join_as_peers(self._discovered.peer)
        return list(getattr(res, "peers", []) or [])

    def debug_snapshot(self) -> str:
        """A JSON blob for bug reports. Contains no secrets."""
        return json.dumps(
            {
                "chat_id": str(self._chat_id),
                "joined": self.is_connected,
                "ssrc": self.ssrc,
                "playback_state": self.playback_state.value,
                "current": self.player.current.display_name if self.player.current else None,
                "position": round(self.player.position, 2),
                "duration": self.player.duration,
                "queued": len(self.queue),
                "loop": self.queue.loop.value,
                "volume": self.player.volume,
                "buffered_ms": self.player.buffered_ms,
                "stats": self.stats.as_dict(),
            },
            indent=2,
        )

    async def __aenter__(self) -> GroupCall:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.leave()


#: Branded alias — this is the name the README uses.
AyCall = GroupCall
