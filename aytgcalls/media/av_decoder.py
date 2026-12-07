"""In-process PyAV audio decoder: any media -> raw PCM s16le 48 kHz stereo frames.

Eliminates subprocess fork/exec and pipe IPC overhead for local files and standard
URLs while exposing the exact same async interface as :class:`FFmpegProcess`.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import threading
from typing import Any

import av

from ..exceptions import FFmpegError, MediaSourceError
from ..logger import get_logger
from ..types import BYTES_PER_FRAME, CHANNELS, SAMPLE_RATE, AudioSource, SourceKind

logger = get_logger("media.av_decoder")

__all__ = ["PyAVDecoder"]

_LAYOUT = "stereo" if CHANNELS == 2 else "mono"
_SENTINEL = b""


class PyAVDecoder:
    """In-process FFmpeg/libav decoder backed by PyAV, matching :class:`FFmpegProcess`."""

    def __init__(
        self,
        source: AudioSource,
        *,
        chunk_size: int = BYTES_PER_FRAME,
        queue_frames: int = 48,
        timeout: float = 15.0,
        http_headers: dict[str, str] | None = None,
    ) -> None:
        self.source = source
        self.chunk_size = chunk_size
        self._max_frames = max(8, queue_frames)
        self._timeout = timeout
        self._http_headers = http_headers

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._ready_async: asyncio.Event | None = None
        self._cond = threading.Condition()
        self._queue: collections.deque[bytes] = collections.deque()
        self._async_waiter: asyncio.Event | None = None

        self._started = False
        self._eof = False
        self._error: BaseException | None = None
        self._remainder = bytearray()

    @property
    def is_running(self) -> bool:
        return (
            self._started
            and self._thread is not None
            and self._thread.is_alive()
            and not self._eof
        )

    @property
    def at_eof(self) -> bool:
        return self._eof

    @property
    def stderr_text(self) -> str:
        return str(self._error) if self._error is not None else ""

    async def start(self) -> None:
        """Open the media container in a worker thread and verify an audio stream exists."""
        if self._started:
            raise FFmpegError("PyAVDecoder.start() called twice")
        self._started = True
        self._loop = asyncio.get_running_loop()
        self._ready_async = asyncio.Event()
        self._async_waiter = asyncio.Event()
        self._thread = threading.Thread(
            target=self._worker,
            name=f"ay-av-{self.source.id}",
            daemon=True,
        )
        self._thread.start()
        await self._ready_async.wait()
        if self._error is not None:
            err = self._error
            await self.stop()
            if isinstance(err, MediaSourceError):
                raise err
            raise FFmpegError(f"PyAV could not open {self.source.display_name!r}: {err}") from err

    def _signal_ready(self) -> None:
        if self._loop is not None and not self._loop.is_closed() and self._ready_async is not None:
            with contextlib.suppress(RuntimeError):
                self._loop.call_soon_threadsafe(self._ready_async.set)

    def _signal_async(self) -> None:
        waiter = self._async_waiter
        if waiter is not None and not waiter.is_set():
            waiter.set()

    def _push_chunk(self, data: bytes) -> None:
        with self._cond:
            while len(self._queue) >= self._max_frames and not self._stop_event.is_set():
                self._cond.wait(timeout=0.05)
            if self._stop_event.is_set():
                return
            was_empty = not self._queue
            self._queue.append(data)
            if was_empty and self._loop is not None and not self._loop.is_closed():
                with contextlib.suppress(RuntimeError):
                    self._loop.call_soon_threadsafe(self._signal_async)

    def _open_options(self) -> dict[str, str]:
        options: dict[str, str] = {}
        if self.source.kind is SourceKind.URL:
            options["reconnect"] = "1"
            options["reconnect_streamed"] = "1"
            options["reconnect_delay_max"] = "5"
            options["rw_timeout"] = str(int(self._timeout * 1_000_000))
            if self._http_headers:
                header_lines = "".join(f"{k}: {v}\r\n" for k, v in self._http_headers.items())
                options["headers"] = header_lines
        return options

    def _worker(self) -> None:
        container: Any = None
        try:
            options = self._open_options()
            container = av.open(
                self.source.uri,
                options=options or None,
                timeout=self._timeout if self.source.kind is SourceKind.URL else None,
            )
            audio_streams = container.streams.audio
            if not audio_streams:
                raise MediaSourceError(f"No audio stream found in {self.source.display_name!r}")
            stream = audio_streams[0]
            stream.thread_type = "AUTO"

            resampler = av.AudioResampler(
                format="s16",
                layout=_LAYOUT,
                rate=SAMPLE_RATE,
            )

            seek_target = self.source.start_at if self.source.start_at > 0 and not self.source.byte_offset else 0.0
            if seek_target > 0:
                try:
                    container.seek(int(seek_target * av.time_base), any_frame=False, backward=True)
                except Exception as exc:
                    logger.debug("PyAV seek failed (%s), decoding from start", exc)

            self._signal_ready()

            pending = bytearray()
            chunk_size = self.chunk_size
            mv_pos = 0

            for packet in container.demux(stream):
                if self._stop_event.is_set():
                    break
                for frame in packet.decode():
                    if self._stop_event.is_set():
                        break
                    if seek_target > 0 and frame.pts is not None and frame.time_base is not None:
                        frame_end = float(frame.pts * frame.time_base) + (
                            frame.samples / float(frame.sample_rate or SAMPLE_RATE)
                        )
                        if frame_end <= seek_target:
                            continue
                    for out_frame in resampler.resample(frame):
                        valid_bytes = out_frame.samples * CHANNELS * 2
                        raw = memoryview(out_frame.planes[0])[:valid_bytes]
                        if not valid_bytes:
                            continue
                        pending.extend(raw)
                        while len(pending) - mv_pos >= chunk_size:
                            self._push_chunk(bytes(pending[mv_pos : mv_pos + chunk_size]))
                            mv_pos += chunk_size
                        if mv_pos > 65536:
                            del pending[:mv_pos]
                            mv_pos = 0

            if not self._stop_event.is_set():
                # Flush resampler & trailing partial frame
                for out_frame in resampler.resample(None):
                    valid_bytes = out_frame.samples * CHANNELS * 2
                    if valid_bytes:
                        pending.extend(memoryview(out_frame.planes[0])[:valid_bytes])
                while len(pending) - mv_pos >= chunk_size:
                    self._push_chunk(bytes(pending[mv_pos : mv_pos + chunk_size]))
                    mv_pos += chunk_size
                if len(pending) > mv_pos:
                    self._push_chunk(bytes(pending[mv_pos:]))
        except Exception as exc:
            self._error = exc
            self._signal_ready()
        finally:
            if container is not None:
                try:
                    container.close()
                except Exception:
                    pass
            with self._cond:
                self._queue.append(_SENTINEL)
                if self._loop is not None and not self._loop.is_closed():
                    with contextlib.suppress(RuntimeError):
                        self._loop.call_soon_threadsafe(self._signal_async)

    async def read(self, size: int | None = None) -> bytes:
        """Read up to ``size`` (default ``chunk_size``) bytes of PCM; empty bytes at EOF."""
        if self._eof:
            return b""
        want = size or self.chunk_size

        # Fast path: serve from remainder if a caller asked for a non-standard size.
        while len(self._remainder) < want:
            item: bytes | None = None
            with self._cond:
                if self._queue:
                    item = self._queue.popleft()
                    if len(self._queue) < self._max_frames:
                        self._cond.notify_all()
                elif self._async_waiter is not None:
                    self._async_waiter.clear()

            if item is None:
                if self._async_waiter is None:
                    break
                await self._async_waiter.wait()
                continue

            if item == _SENTINEL:
                self._eof = True
                if self._error is not None and not self._remainder:
                    raise FFmpegError(
                        f"PyAV decode failed for {self.source.display_name!r}: {self._error}"
                    ) from self._error
                break

            if not self._remainder and len(item) == want:
                return item
            self._remainder.extend(item)

        if not self._remainder:
            return b""
        out = bytes(self._remainder[:want])
        del self._remainder[:want]
        return out

    async def stop(self) -> None:
        """Stop decoding and join the background worker thread."""
        self._stop_event.set()
        with self._cond:
            self._cond.notify_all()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            await asyncio.to_thread(thread.join, 2.0)
        self._eof = True

    async def __aenter__(self) -> PyAVDecoder:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()
