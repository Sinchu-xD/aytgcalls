"""The audio player: FFmpeg -> ring buffer -> gain -> track -> Opus/RTP.

Task layout (one asyncio task each, all cancelled and awaited on stop):

* **reader** — owns the FFmpeg subprocess, writes 20 ms PCM frames into the ring buffer,
  and swaps to the next queue item the moment the current one hits EOF (which is what
  makes transitions near-gapless: the frame stream feeding the sender never stops).
* **pacer/encoder/sender** — provided by :class:`~aytgcalls.transport.track.PcmStreamTrack`
  (20 ms wall clock) and aiortc's ``RTCRtpSender`` (Opus + RTP + SRTP). The player never
  touches the event loop's timing itself.
* **metadata probes** — one short-lived task per source, for duration/seekability.

Because the reader runs ahead of the sender by up to ``buffer_ms``, "the track being
decoded" and "the track you can hear" are not always the same. The player tracks both: a
FIFO of sources being decoded, and frame-exact end markers that tell us when playback
actually crosses from one source to the next. That is what makes :attr:`position` and
:meth:`seek` correct rather than approximate.

``play()`` returns as soon as the source is validated and the reader task is running; it
never blocks the Kurigram update loop.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import os
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace as dataclass_replace
from typing import Any

from ..config import CallConfig
from ..exceptions import (
    AytgcallsError,
    ExtractorError,
    FFmpegError,
    InvalidAudioSource,
    MediaSourceError,
    NotPlaying,
    StreamTimeoutError,
)
from ..logger import get_logger
from ..media.av_decoder import PyAVDecoder
from ..media.av_video import PyAVVideoDecoder
from ..media.buffer import PcmRingBuffer
from ..media.extractors import ExtractorRegistry
from ..media.ffmpeg import FFmpegProcess
from ..media.filters import AudioFilter, AudioFilterProcessor
from ..media.http import create_shared_http_session
from ..media.metadata import MediaInfo, probe_media_info
from ..media.source import SUPPORTED_HINT_EXTENSIONS, validate_source
from ..media.video_ffmpeg import FFmpegVideoProcess
from ..media.volume import apply_gain, percent_to_gain
from ..transport.track import PcmStreamTrack
from ..transport.video import H264StreamTrack

if sys.version_info >= (3, 11):
    from asyncio import timeout as async_timeout
else:
    from async_timeout import timeout as async_timeout
from ..types import (
    BYTES_PER_FRAME,
    FRAME_MS,
    AudioSource,
    PlaybackState,
    SourceKind,
    StreamEndReason,
    TrackInfo,
    VideoQuality,
)
from .queue import TrackQueue
from .state import StateMachine

logger = get_logger("player")

__all__ = ["Player", "AyPlayer"]

StreamEndCallback = Callable[[AudioSource, StreamEndReason], Awaitable[None] | None]
TrackStartCallback = Callable[[AudioSource], Awaitable[None] | None]
QueueEmptyCallback = Callable[[], Awaitable[None] | None]
ErrorCallback = Callable[[BaseException], Awaitable[None] | None]

_FRAME_SECONDS = FRAME_MS / 1000.0
_PYAV_HTTPS_SUPPORTED: bool = False


class Player:
    """Drives audio from a queue of sources into a :class:`PcmStreamTrack`.

    Optionally manages a parallel video track: pass ``video_track`` and call
    :meth:`play_video` to start streaming H.264 alongside the audio.
    """

    def __init__(
        self,
        track: PcmStreamTrack,
        *,
        config: CallConfig | None = None,
        queue: TrackQueue | None = None,
        on_stream_end: StreamEndCallback | None = None,
        on_track_start: TrackStartCallback | None = None,
        on_queue_empty: QueueEmptyCallback | None = None,
        on_error: ErrorCallback | None = None,
        extractor_registry: ExtractorRegistry | None = None,
        video_track: H264StreamTrack | None = None,
    ) -> None:
        self.config = config or CallConfig()
        self.track = track
        self.queue = queue or TrackQueue(max_size=self.config.max_queue_size)
        self.state = StateMachine()
        self.on_stream_end = on_stream_end
        self.on_track_start = on_track_start
        self.on_queue_empty = on_queue_empty
        self.on_error = on_error
        self.extractor_registry = extractor_registry or ExtractorRegistry(
            fallback_chains=self.config.extractor_fallbacks
        )
        self._video_track = video_track

        self._buffer = PcmRingBuffer(
            capacity_ms=self.config.buffer_ms,
            prefetch_ms=self.config.prefetch_ms,
        )
        self._gain = percent_to_gain(self.config.volume)
        self._volume = float(self.config.volume)
        self._reader_task: asyncio.Task[None] | None = None
        self._process: FFmpegProcess | PyAVDecoder | None = None
        self._skip_event = asyncio.Event()
        self._resume_event = asyncio.Event()
        self._resume_event.set()
        self._lock = asyncio.Lock()

        #: ``buffer.frames_read`` value at which the source at the head finishes.
        self._end_markers: list[tuple[int, AudioSource]] = []
        #: Sources handed to FFmpeg, oldest first. The head is what you can hear.
        self._decoding: collections.deque[AudioSource] = collections.deque()
        self._frames_played = 0
        self._position_offset = 0.0
        self._info: dict[str, MediaInfo] = {}
        self._info_tasks: dict[str, asyncio.Task[MediaInfo]] = {}
        self._prefetch_tasks: set[asyncio.Task[Any]] = set()
        self._prefetched_ids: set[str] = set()
        self._http_session: Any = None
        self._closed = False
        self._stalled = False

        # Video pipeline state
        self._video_process: FFmpegVideoProcess | PyAVVideoDecoder | None = None
        self._video_reader_task: asyncio.Task[None] | None = None
        self._video_source: AudioSource | None = None
        self._video_quality: VideoQuality = VideoQuality.HD_720p
        self._filter = AudioFilterProcessor()
        self._raw_pcm_queue: asyncio.Queue[bytes | None] | None = None
        self._raw_pcm_buf = bytearray()

        self.track.set_provider(self._provide_frame)
        if hasattr(self.track, "set_zero_copy_provider"):
            self.track.set_zero_copy_provider(self._provide_frame_into)

    @property
    def playback_state(self) -> PlaybackState:
        return self.state.state

    @property
    def current(self) -> AudioSource | None:
        """The track you can hear right now (not the one being decoded ahead)."""
        return self._decoding[0] if self._decoding else self.queue.current

    @property
    def volume(self) -> float:
        return self._volume

    @property
    def buffered_ms(self) -> int:
        return self._buffer.buffered_ms

    @property
    def is_playing(self) -> bool:
        return self.state.state is PlaybackState.PLAYING

    @property
    def is_paused(self) -> bool:
        return self.state.state is PlaybackState.PAUSED

    @property
    def position(self) -> float:
        """Seconds of the current track that have actually been sent."""
        return self._position_offset + self._frames_played * _FRAME_SECONDS

    @property
    def duration(self) -> float | None:
        """Length of the current track in seconds, or ``None`` if unknown/live."""
        return self.media_info.duration

    @property
    def media_info(self) -> MediaInfo:
        source = self.current
        if source is None:
            return MediaInfo()
        return self._info.get(source.id, MediaInfo())

    @property
    def now_playing(self) -> TrackInfo:
        """Everything a ``/now`` command needs, in one object."""
        info = self.media_info
        return TrackInfo(
            source=self.current,
            state=self.state.state,
            position=self.position,
            duration=info.duration,
            volume=self._volume,
            loop=self.queue.loop,
            queued=len(self.queue),
            is_live=info.is_live,
        )

    async def _provide_frame(self) -> bytes | None:
        if self._closed or self.state.state is not PlaybackState.PLAYING:
            return None
        if not self._buffer.is_primed:
            return None
        frame = self._buffer.read_nowait()
        if frame is None:
            return None
        self._frames_played += 1
        self._check_end_markers()
        if self._filter.active is not AudioFilter.NONE:
            frame = self._filter.process(frame)
        if self._gain != 1.0:
            frame = apply_gain(frame, self._gain)
        return frame

    async def _provide_frame_into(self, dest: bytearray) -> int | None:
        """Zero-copy frame read directly into a pre-allocated track buffer."""
        if self._closed or self.state.state is not PlaybackState.PLAYING:
            return None
        if not self._buffer.is_primed:
            return None
        n = self._buffer.read_into(dest)
        if n is None:
            return None
        self._frames_played += 1
        self._check_end_markers()
        if self._filter.active is not AudioFilter.NONE or self._gain != 1.0:
            raw = bytes(dest[:n])
            if self._filter.active is not AudioFilter.NONE:
                raw = self._filter.process(raw)
            if self._gain != 1.0:
                raw = apply_gain(raw, self._gain)
            n = min(len(raw), len(dest))
            dest[:n] = raw[:n]
        return n

    def _check_end_markers(self) -> None:
        """Fire ``on_stream_end`` exactly when the last frame of a source has been sent."""
        while self._end_markers and self._buffer.frames_read >= self._end_markers[0][0]:
            _, source = self._end_markers.pop(0)
            if self._decoding and self._decoding[0].id == source.id:
                self._decoding.popleft()
            self._info.pop(source.id, None)
            self._prefetched_ids.discard(source.id)
            # Playback has crossed into whatever is next.
            self._frames_played = 0
            self._position_offset = self._decoding[0].start_at if self._decoding else 0.0
            self._emit_stream_end(source, StreamEndReason.COMPLETED)
            if self._decoding and self._decoding[0].id != source.id:
                self._emit_track_start(self._decoding[0])

    def _emit_track_start(self, source: AudioSource) -> None:
        if self.on_track_start is None:
            return
        result = self.on_track_start(source)
        if asyncio.iscoroutine(result):
            task = asyncio.ensure_future(result)
            task.add_done_callback(_log_task_exception)

    def _emit_queue_empty(self) -> None:
        if self.on_queue_empty is None:
            return
        result = self.on_queue_empty()
        if asyncio.iscoroutine(result):
            task = asyncio.ensure_future(result)
            task.add_done_callback(_log_task_exception)

    def _emit_error(self, exc: BaseException) -> None:
        if self.on_error is None:
            return
        result = self.on_error(exc)
        if asyncio.iscoroutine(result):
            task = asyncio.ensure_future(result)
            task.add_done_callback(_log_task_exception)

    def _emit_stream_end(self, source: AudioSource, reason: StreamEndReason) -> None:
        if self.on_stream_end is None:
            return
        result = self.on_stream_end(source, reason)
        if asyncio.iscoroutine(result):
            task = asyncio.ensure_future(result)
            task.add_done_callback(_log_task_exception)

    def process_health(self) -> dict[str, Any]:
        """Return health & diagnostic info for active audio/video decoders."""
        proc = self._process
        sub = getattr(proc, "_process", None) if proc is not None else None
        return {
            "decoder": type(proc).__name__ if proc is not None else None,
            "pid": getattr(sub, "pid", None),
            "running": bool(proc.is_running) if proc is not None else False,
            "stalled": self._stalled,
            "source": self.current.display_name if self.current else None,
            "buffered_ms": self.buffered_ms,
            "position": round(self.position, 2),
            "frames_read": self._buffer.frames_read,
            "video_running": self.is_playing_video,
        }

    async def _resolve_source(self, source: Any) -> AudioSource:
        """Resolve any raw query/URL/path (or queued AudioSource) into a playable :class:`AudioSource`."""
        ttl = self.config.url_cache_ttl
        query_text: str | None = (
            source.uri
            if isinstance(source, AudioSource) and source.kind is not SourceKind.RAW_PCM
            else (source if isinstance(source, str) else None)
        )
        if query_text is not None:
            resolved = await self.extractor_registry.resolve_query(query_text, cache_ttl=ttl)
            if resolved is not None:
                return resolved
            if _is_plain_song_query(query_text):
                for prefix in ("yt:", "saavn:"):
                    try:
                        resolved = await self.extractor_registry.resolve_query(
                            prefix + query_text, cache_ttl=ttl,
                        )
                    except ExtractorError:
                        continue
                    if resolved is not None:
                        return resolved
                raise ExtractorError(
                    f"Could not resolve song query {query_text!r} (no stream found on YouTube or JioSaavn)."
                )
        return validate_source(source)

    def prefetch_source(self, source: Any) -> None:
        """Pre-resolve a queued source (URL extraction + metadata) in the background."""
        if not self.config.prefetch_next or self._closed or source is None:
            return
        src_id = getattr(source, "id", None)
        if src_id is not None:
            if src_id in self._prefetched_ids:
                return
            self._prefetched_ids.add(src_id)

        async def _run() -> None:
            try:
                resolved = await self._resolve_source(source)
                self._probe_in_background(resolved)
            except Exception as exc:
                logger.debug("background prefetch ignored error: %s", exc)

        task = asyncio.ensure_future(_run())
        self._prefetch_tasks.add(task)
        task.add_done_callback(self._prefetch_tasks.discard)

    def _maybe_lookahead_prefetch(self, active_source: AudioSource, decoded_seconds: float) -> None:
        """Pre-fetch ``queue[0]`` cleanly ``lookahead_seconds`` before the active track ends."""
        if not self.config.prefetch_next or not self.queue.items:
            return
        upcoming = self.queue.items[0]
        if upcoming.id in self._prefetched_ids:
            return
        lookahead = self.config.lookahead_seconds
        info = self._info.get(active_source.id)
        if info is not None and info.duration is not None:
            remaining = max(0.0, info.duration - (active_source.start_at + decoded_seconds))
            if remaining <= lookahead:
                self.prefetch_source(upcoming)
        elif decoded_seconds >= min(5.0, max(1.0, lookahead * 0.25)):
            self.prefetch_source(upcoming)

    async def play(self, source: Any | None = None, *, replace: bool = True) -> AudioSource:
        """Start (or replace) playback.

        With ``replace=False`` the source is appended to the queue instead of interrupting
        whatever is playing.
        """
        async with self._lock:
            if self._closed:
                raise AytgcallsError("Player is closed")
            if source is not None:
                track = await self._resolve_source(source)
                if not replace and self.state.is_active:
                    await self.queue.add(track)
                    self._probe_in_background(track)
                    logger.info("Queued %s", track.display_name)
                    return track
                await self.queue.set_current(track)
            elif self.queue.current is None and not await self.queue.next():
                raise NotPlaying("Nothing to play: the queue is empty")

            current = self.queue.current
            assert current is not None

            # When replacing an active source, stop the old reader and drain the
            # buffer so stale audio from the previous track never leaks through.
            if self.state.is_active and source is not None:
                await self._stop_reader()
                self._reset_stream_state()

            await self._restart_from(current)
            logger.info("Playing %s", current.display_name)
            return current

    async def pause(self) -> None:
        """Pause: the track keeps emitting silence so the SFU keeps the source alive."""
        async with self._lock:
            self.state.transition(PlaybackState.PAUSED)
            self._resume_event.clear()
        logger.info("Paused at %.1fs", self.position)

    async def resume(self) -> None:
        async with self._lock:
            self.state.transition(PlaybackState.PLAYING)
            self._resume_event.set()
        logger.info("Resumed at %.1fs", self.position)

    async def skip(self) -> AudioSource | None:
        """Stop the current track and advance the queue. Returns the new track, if any."""
        async with self._lock:
            if not self.state.is_active:
                raise NotPlaying("Nothing is playing")
            finished = self.current
            self._skip_event.set()
            await self._stop_reader()
            self._reset_stream_state()
            if finished is not None:
                self._emit_stream_end(finished, StreamEndReason.SKIPPED)
            following = await self.queue.next()
            if following is None:
                self.state.transition(PlaybackState.IDLE)
                logger.info("Queue exhausted after skip")
                return None
            await self._restart_from(following)
            logger.info("Skipped to %s", following.display_name)
            return following

    async def previous(self) -> AudioSource | None:
        """Go back to the previously played track."""
        async with self._lock:
            earlier = await self.queue.previous()
            if earlier is None:
                raise NotPlaying("No previous track in the history")
            await self._stop_reader()
            self._reset_stream_state()
            await self._restart_from(earlier)
            logger.info("Went back to %s", earlier.display_name)
            return earlier

    async def stop(self, *, clear_queue: bool = True) -> None:
        """Stop playback, kill FFmpeg, drop buffered audio and video."""
        async with self._lock:
            finished = self.current
            await self._stop_reader()
            await self._stop_video()
            self._reset_stream_state()
            if clear_queue:
                await self.queue.reset()
            else:
                await self.queue.set_current(None)
            if self.state.state is not PlaybackState.STOPPED:
                self.state.transition(PlaybackState.STOPPED)
            if finished is not None:
                self._emit_stream_end(finished, StreamEndReason.STOPPED)
        logger.info("Stopped")

    async def set_volume(self, percent: float) -> None:
        """Set local PCM gain, 0..200 %. Takes effect on the next frame."""
        self._gain = percent_to_gain(percent)
        self._volume = float(percent)
        logger.info("Volume set to %.0f%%", percent)

    @property
    def audio_filter(self) -> AudioFilter:
        """Active real-time NumPy DSP filter preset."""
        return self._filter.active

    async def send_frame(self, pcm: bytes) -> None:
        """Push raw PCM bytes (48 kHz stereo s16le) into a live ``RAW_PCM`` stream."""
        if self._closed:
            raise AytgcallsError("Player is closed")
        if self._raw_pcm_queue is None:
            self._raw_pcm_queue = asyncio.Queue(
                maxsize=max(16, (self.config.buffer_ms // FRAME_MS) * 2)
            )
        if not self.state.is_active:
            await self.play(
                AudioSource(uri="raw://live", kind=SourceKind.RAW_PCM, title="Live PCM")
            )
        self._raw_pcm_buf.extend(pcm)
        while len(self._raw_pcm_buf) >= BYTES_PER_FRAME:
            frame = bytes(self._raw_pcm_buf[:BYTES_PER_FRAME])
            del self._raw_pcm_buf[:BYTES_PER_FRAME]
            await self._raw_pcm_queue.put(frame)

    async def finish_raw_pcm(self) -> None:
        """Flush any trailing raw PCM bytes and signal EOF for the live PCM stream."""
        if self._raw_pcm_queue is None:
            return
        if self._raw_pcm_buf:
            padded = bytes(self._raw_pcm_buf) + b"\x00" * (
                BYTES_PER_FRAME - len(self._raw_pcm_buf)
            )
            self._raw_pcm_buf.clear()
            await self._raw_pcm_queue.put(padded[:BYTES_PER_FRAME])
        await self._raw_pcm_queue.put(None)

    async def set_filter(self, audio_filter: AudioFilter | str | None) -> AudioFilter:
        """Set a real-time DSP preset (``bass_boost``, ``8d``, ``karaoke``, ``none``, ...)."""
        active = self._filter.set_filter(audio_filter)
        logger.info("Audio filter set to %s", active.value)
        return active

    async def seek(self, position: float) -> float:
        """Jump to ``position`` seconds in the current track.

        Local files seek with FFmpeg's ``-ss``. URLs that advertise ``Accept-Ranges`` seek
        by byte offset (estimated from duration and length — exact for CBR, within a frame
        or two for VBR). Live streams cannot be seeked and raise :class:`NotPlaying`.
        """
        async with self._lock:
            source = self.current
            if source is None or not self.state.is_active:
                raise NotPlaying("Nothing is playing, so there is nothing to seek")

            info = self._info.get(source.id, MediaInfo())

            # Start a background probe so subsequent seeks benefit. Never block playback.
            self._probe_in_background(source)

            # If we already know this is a live stream (no duration), refuse to seek.
            if info.duration is None and source.kind.value == "url":
                raise NotPlaying(
                    f"{source.display_name!r} is a live stream with no known duration; "
                    "seeking is not possible."
                )

            target = max(0.0, float(position))
            if info.duration is not None:
                # Leave a moment at the end so a seek does not land past EOF.
                target = min(target, max(0.0, info.duration - 0.5))

            byte_offset = info.byte_offset_for(target) or 0
            seeked = dataclass_replace(source, start_at=target, byte_offset=byte_offset)
            self._info[seeked.id] = info

            was_paused = self.state.state is PlaybackState.PAUSED
            await self._stop_reader()
            self._reset_stream_state()
            await self.queue.replace_current(seeked)
            await self._restart_from(seeked, keep_paused=was_paused)
            if self.is_playing_video and self._video_source is not None:
                v_seeked = dataclass_replace(self._video_source, start_at=target, byte_offset=0)
                await self._start_video_pipeline(v_seeked, quality=self._video_quality)
            logger.info(
                "Seeked %s to %.1fs (%s)",
                seeked.display_name,
                target,
                f"byte offset {byte_offset}" if byte_offset else "container seek",
            )
            return target

    async def forward(self, seconds: float = 10.0) -> float:
        """Jump forward, relative to the current position."""
        if seconds < 0:
            return await self.rewind(-seconds)
        return await self.seek(self.position + seconds)

    async def rewind(self, seconds: float = 10.0) -> float:
        """Jump backward, relative to the current position (clamped at the start)."""
        if seconds < 0:
            return await self.forward(-seconds)
        return await self.seek(max(0.0, self.position - seconds))

    async def replay(self) -> float:
        """Restart the current track from the beginning."""
        return await self.seek(0.0)

    async def close(self) -> None:
        """Release every resource. Idempotent."""
        if self._closed:
            return
        self._closed = True
        for ptask in list(self._prefetch_tasks):
            if not ptask.done():
                ptask.cancel()
        self._prefetch_tasks.clear()
        async with self._lock:
            await self._stop_reader()
            await self._stop_video()
            self._buffer.close()
            self.track.set_provider(None)
            session, self._http_session = self._http_session, None
            if session is not None and not session.closed:
                with contextlib.suppress(Exception):
                    await session.close()
        logger.debug("Player closed")

    @property
    def video_track(self) -> H264StreamTrack | None:
        return self._video_track

    @property
    def is_playing_video(self) -> bool:
        return self._video_process is not None and self._video_process.is_running

    @property
    def is_video_paused(self) -> bool:
        return self._video_track is not None and self._video_track.is_paused

    async def pause_video(self) -> None:
        """Pause video frames (emits black frames so the presentation SSRC stays alive)."""
        if self._video_track is not None:
            self._video_track.pause()

    async def resume_video(self) -> None:
        """Resume video frame emission."""
        if self._video_track is not None:
            self._video_track.resume()

    async def _resolve_video_source(self, source: Any, *, start_at: float = 0.0) -> AudioSource:
        ttl = self.config.url_cache_ttl
        query_text: str | None = (
            source.uri
            if isinstance(source, AudioSource) and source.kind is not SourceKind.RAW_PCM
            else (source if isinstance(source, str) else None)
        )
        if query_text is not None:
            track = await self.extractor_registry.resolve_query(
                query_text, audio_only=False, cache_ttl=ttl,
            )
            if track is None and _is_plain_song_query(query_text):
                track = await self.extractor_registry.resolve_query(
                    f"yt:{query_text}", audio_only=False, cache_ttl=ttl,
                )
            if track is not None:
                return dataclass_replace(track, start_at=start_at) if start_at > 0 else track
        track = validate_source(source)
        return dataclass_replace(track, start_at=start_at) if start_at > 0 else track

    async def _start_video_pipeline(
        self, track: AudioSource, *, quality: VideoQuality
    ) -> None:
        assert self._video_track is not None
        await self._stop_video()
        self._video_source = track
        self._video_quality = quality

        use_pyav = self.config.in_process_decoder and not (
            self.config.fetch_urls_with_python and track.kind is SourceKind.URL
        )
        if use_pyav:
            decoder = PyAVVideoDecoder(
                track,
                quality=quality,
                http_headers=self.config.http_headers,
            )
            try:
                await decoder.start()
                self._video_process = decoder
                self._video_track.set_fps(decoder.fps)
                self._video_track.resume()
                self._video_track.set_frame_provider(self._video_frame_provider)
                return
            except MediaSourceError:
                raise
            except Exception as exc:
                logger.debug("PyAV video fallback to ffmpeg for %s: %s", track.display_name, exc)

        binary = self.config.resolve_ffmpeg()
        process = FFmpegVideoProcess(
            track,
            binary=binary,
            fps=quality.fps or 30,
            scale=quality.scale_str,
            http_fetch=self.config.fetch_urls_with_python,
            http_headers=self.config.http_headers,
        )
        self._video_process = process
        await process.start()
        self._video_track.set_fps(quality.fps or 30)
        self._video_track.resume()
        self._video_track.set_provider(self._video_nalu_provider)

    async def play_video(
        self,
        source: Any,
        *,
        replace: bool = True,
        quality: VideoQuality | str = VideoQuality.HD_720p,
        start_at: float = 0.0,
    ) -> AudioSource:
        """Start (or replace) video playback (PyAV in-process with FFmpeg fallback).

        Accepts local videos, static cover images, HTTP URLs, and ``yt:`` / YouTube URLs.
        """
        if self._video_track is None:
            raise AytgcallsError("No video track — create Player with video_track=...")
        resolved_quality = VideoQuality.from_any(quality)
        async with self._lock:
            track = await self._resolve_video_source(source, start_at=start_at)
            if not replace and self.is_playing_video:
                raise AytgcallsError("Video already playing; pass replace=True to switch")
            await self._start_video_pipeline(track, quality=resolved_quality)
            logger.info("Playing video (%s): %s", resolved_quality.name, track.display_name)
            return track

    async def stop_video(self) -> None:
        """Stop video playback without touching the audio track."""
        async with self._lock:
            await self._stop_video()

    async def _stop_video(self) -> None:
        task, self._video_reader_task = self._video_reader_task, None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        process, self._video_process = self._video_process, None
        if process is not None:
            await process.stop()
        if self._video_track is not None:
            self._video_track.set_provider(None)
            self._video_track.set_frame_provider(None)
        self._video_source = None

    async def _video_nalu_provider(self) -> bytes | None:
        if isinstance(self._video_process, FFmpegVideoProcess):
            return await self._video_process.read_nalu()
        return None

    async def _video_frame_provider(self) -> Any:
        if isinstance(self._video_process, PyAVVideoDecoder):
            return await self._video_process.read_frame()
        return None

    async def _restart_from(self, source: AudioSource, *, keep_paused: bool = False) -> None:
        """(Re)start decoding at ``source``. Caller holds the lock."""
        self._decoding.clear()
        self._frames_played = 0
        self._position_offset = source.start_at
        if keep_paused:
            self._resume_event.clear()
            if self.state.state is not PlaybackState.PAUSED:
                self.state.transition(PlaybackState.PAUSED)
        else:
            self.state.transition(PlaybackState.PLAYING)
            self._resume_event.set()
        self._reader_task = asyncio.ensure_future(self._reader_loop())
        self._reader_task.add_done_callback(_log_task_exception)

    def _reset_stream_state(self) -> None:
        self._buffer.clear()
        self._end_markers.clear()
        self._decoding.clear()
        self._skip_event.clear()
        self._frames_played = 0
        self._raw_pcm_buf.clear()
        if self._raw_pcm_queue is not None:
            while not self._raw_pcm_queue.empty():
                with contextlib.suppress(asyncio.QueueEmpty):
                    self._raw_pcm_queue.get_nowait()

    async def _stop_reader(self) -> None:
        task, self._reader_task = self._reader_task, None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        process, self._process = self._process, None
        if process is not None:
            await process.stop()

    def _get_http_session(self) -> Any:
        if self._http_session is None or self._http_session.closed:
            self._http_session = create_shared_http_session()
        return self._http_session

    async def _ensure_info(self, source: AudioSource) -> MediaInfo:
        """Return metadata for ``source``, waiting for an in-flight probe if needed."""
        if source.id in self._info:
            return self._info[source.id]
        task = self._info_tasks.get(source.id)
        if task is None:
            session = self._get_http_session() if source.kind is SourceKind.URL else None
            task = asyncio.ensure_future(probe_media_info(source, session=session))
            self._info_tasks[source.id] = task
        try:
            info = await task
        except Exception as exc:  # probing must never break playback
            logger.debug("metadata probe failed: %s", exc)
            info = MediaInfo()
        finally:
            self._info_tasks.pop(source.id, None)
        self._info[source.id] = info
        return info

    def _probe_in_background(self, source: AudioSource) -> None:
        if source.id in self._info or source.id in self._info_tasks:
            return
        task = asyncio.ensure_future(self._ensure_info(source))
        task.add_done_callback(_log_task_exception)

    async def _reader_loop(self) -> None:
        """Decode the current track, then the next one, into the shared ring buffer."""
        try:
            while not self._closed:
                source = self.queue.current
                if source is None:
                    break
                try:
                    source = await self._resolve_source(source)
                    self._decoding.append(source)
                    self._probe_in_background(source)
                    if len(self._decoding) == 1:
                        self._emit_track_start(source)
                    await self._decode_source(source)
                except asyncio.CancelledError:
                    raise
                except (FFmpegError, InvalidAudioSource, MediaSourceError) as exc:
                    logger.error("Playback of %s failed: %s", source.display_name, exc)
                    self._emit_error(exc)
                    with contextlib.suppress(ValueError):
                        self._decoding.remove(source)
                    self._emit_stream_end(source, StreamEndReason.ERROR)
                if self._skip_event.is_set():
                    return  # skip() drives the transition itself
                following = await self.queue.next()
                if following is None:
                    await self._drain_and_idle()
                    return
                logger.info("Advancing to %s", following.display_name)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Reader loop crashed")
            raise

    def _can_use_pyav(self, source: AudioSource) -> bool:
        if not self.config.in_process_decoder:
            return False
        if source.ffmpeg_input_args:
            return False
        if self.config.fetch_urls_with_python and source.kind is SourceKind.URL:
            return False
        if source.kind is SourceKind.URL and source.uri.startswith("https://") and not _PYAV_HTTPS_SUPPORTED:
            return False
        return True

    async def _start_decoder(self, source: AudioSource) -> FFmpegProcess | PyAVDecoder:
        global _PYAV_HTTPS_SUPPORTED
        use_python_http = self.config.fetch_urls_with_python or (
            source.kind is SourceKind.URL
            and (
                "googlevideo.com" in source.uri
                or (source.uri.startswith("https://") and not _PYAV_HTTPS_SUPPORTED)
            )
        )
        if self._can_use_pyav(source) and not use_python_http:
            decoder = PyAVDecoder(
                source,
                chunk_size=BYTES_PER_FRAME,
                http_headers=self.config.http_headers,
            )
            try:
                await decoder.start()
                return decoder
            except MediaSourceError:
                raise
            except Exception as exc:
                logger.debug("PyAV decoder fallback to ffmpeg for %s: %s", source.display_name, exc)
                if source.kind is SourceKind.URL:
                    if source.uri.startswith("https://") and "Input/output error" in str(exc):
                        _PYAV_HTTPS_SUPPORTED = False
                    use_python_http = True

        binary = self.config.resolve_ffmpeg()
        process = FFmpegProcess(
            source,
            binary=binary,
            chunk_size=BYTES_PER_FRAME,
            http_fetch=use_python_http,
            http_headers=self.config.http_headers,
            http_session=self._get_http_session() if use_python_http else None,
        )
        await process.start()
        return process

    async def _decode_source(self, source: AudioSource, binary: str | None = None) -> None:
        t_start = time.perf_counter()
        if source.kind is SourceKind.RAW_PCM:
            if self._raw_pcm_queue is None:
                self._raw_pcm_queue = asyncio.Queue(
                    maxsize=max(16, (self.config.buffer_ms // FRAME_MS) * 2)
                )
            first_written = False
            while not self._closed:
                await self._resume_event.wait()
                chunk = await self._raw_pcm_queue.get()
                if chunk is None:
                    break
                if len(chunk) < BYTES_PER_FRAME:
                    chunk = chunk + b"\x00" * (BYTES_PER_FRAME - len(chunk))
                await self._buffer.write(chunk)
                if not first_written:
                    first_written = True
                    self.track.stats.first_audio_ms = round(
                        (time.perf_counter() - t_start) * 1000, 2
                    )
            self._end_markers.append((self._buffer.frames_written, source))
            return

        process = await self._start_decoder(source)
        self._process = process
        self._stalled = False
        first_written = False
        frames_decoded = 0
        stall_timeout = self.config.stall_timeout or None
        try:
            while True:
                await self._resume_event.wait()  # pause stops us consuming the pipe
                try:
                    async with async_timeout(stall_timeout):
                        chunk = await process.read(BYTES_PER_FRAME)
                except asyncio.TimeoutError as exc:
                    if stall_timeout is None:
                        raise
                    self._stalled = True
                    logger.warning(
                        "Stream stalled for >%.1fs on %s; skipping to next track",
                        stall_timeout,
                        source.display_name,
                    )
                    raise StreamTimeoutError(
                        f"Audio decoder stalled for >{stall_timeout:g}s on {source.display_name!r}"
                    ) from exc
                if not chunk:
                    break
                if len(chunk) < BYTES_PER_FRAME:
                    chunk = chunk + b"\x00" * (BYTES_PER_FRAME - len(chunk))
                await self._buffer.write(chunk)  # backpressure lives here
                frames_decoded += 1
                if frames_decoded % 25 == 0:
                    self._maybe_lookahead_prefetch(source, frames_decoded * _FRAME_SECONDS)
                if not first_written:
                    first_written = True
                    self.track.stats.first_audio_ms = round(
                        (time.perf_counter() - t_start) * 1000, 2
                    )
        finally:
            self._process = None
            await process.stop()
        # Everything written for this source; note the frame index where it ends.
        self._end_markers.append((self._buffer.frames_written, source))

    async def _drain_and_idle(self) -> None:
        """Wait for the buffered tail to actually play out, then go idle."""
        self._buffer.finish_prefetch()
        # Bounded: if the sender stopped pulling we must not hang here forever.
        timeout = (self._buffer.capacity_frames + 2) * _FRAME_SECONDS * 3
        while not await self._buffer.wait_drained(timeout=timeout):
            if self.state.state is not PlaybackState.PAUSED:
                break
            await self._resume_event.wait()
        self._check_end_markers()
        # Any marker still pending (buffer cleared under us) fires now.
        while self._end_markers:
            _, source = self._end_markers.pop(0)
            self._emit_stream_end(source, StreamEndReason.COMPLETED)
        self._buffer.clear()
        self._decoding.clear()
        if self.state.state is PlaybackState.PLAYING:
            self.state.transition(PlaybackState.IDLE)
        self._emit_queue_empty()
        logger.info("Queue exhausted; player idle")

    async def __aenter__(self) -> Player:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()


_PATH_EXTENSIONS = SUPPORTED_HINT_EXTENSIONS | frozenset(
    {".mp4", ".mkv", ".webm", ".mov", ".avi", ".jpg", ".jpeg", ".png", ".webp", ".pcm", ".raw"}
)


def _is_plain_song_query(source: str) -> bool:
    """Return True when ``source`` looks like a free-text song/video search query."""
    text = source.strip()
    if not text or "://" in text or os.path.exists(text):
        return False
    if text.startswith((".", "~")) or "/" in text or "\\" in text or "\x00" in text:
        return False
    if len(text) >= 2 and text[1] == ":" and text[0].isalpha():
        return False
    if os.path.splitext(text)[1].lower() in _PATH_EXTENSIONS:
        return False
    return True


def _log_task_exception(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("Background task failed: %r", exc, exc_info=exc)


#: Branded alias.
AyPlayer = Player
