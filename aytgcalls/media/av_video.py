"""In-process PyAV video & image decoder yielding ready-to-send yuv420p VideoFrames.

Eliminates the ``FFmpegVideoProcess`` subprocess spawn AND the redundant Annex-B H.264
re-encode/decode round-trip by feeding scaled ``av.VideoFrame`` objects straight into
:class:`~aytgcalls.transport.video.H264StreamTrack`.

Also supports static images (PNG/JPEG/WebP/BMP) as continuous video frames for
music-bot cover art or visual radio streams.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import os
import threading
from typing import Any

import av

from ..exceptions import FFmpegError, MediaSourceError
from ..logger import get_logger
from ..types import AudioSource, SourceKind, VideoQuality

logger = get_logger("media.av_video")

__all__ = ["PyAVVideoDecoder", "IMAGE_EXTENSIONS"]

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"})


class PyAVVideoDecoder:
    """In-process video/image decoder producing ``yuv420p`` :class:`av.VideoFrame` objects."""

    def __init__(
        self,
        source: AudioSource,
        *,
        quality: VideoQuality = VideoQuality.HD_720p,
        queue_frames: int = 16,
        timeout: float = 15.0,
        http_headers: dict[str, str] | None = None,
    ) -> None:
        self.source = source
        self.quality = quality
        self._max_frames = max(4, queue_frames)
        self._timeout = timeout
        self._http_headers = http_headers

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._ready_async: asyncio.Event | None = None
        self._cond = threading.Condition()
        self._queue: collections.deque[Any] = collections.deque()
        self._async_waiter: asyncio.Event | None = None

        self._started = False
        self._eof = False
        self._error: BaseException | None = None
        self._is_image = self._detect_image(source)
        self._detected_fps: int = quality.fps or 30
        self._detected_width: int = quality.width or 1280
        self._detected_height: int = quality.height or 720

    @staticmethod
    def _detect_image(source: AudioSource) -> bool:
        ext = os.path.splitext(source.uri.split("?", 1)[0])[1].lower()
        return ext in IMAGE_EXTENSIONS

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
    def fps(self) -> int:
        return self._detected_fps

    @property
    def width(self) -> int:
        return self._detected_width

    @property
    def height(self) -> int:
        return self._detected_height

    @property
    def stderr_text(self) -> str:
        return str(self._error) if self._error is not None else ""

    async def start(self) -> None:
        if self._started:
            raise FFmpegError("PyAVVideoDecoder.start() called twice")
        self._started = True
        self._loop = asyncio.get_running_loop()
        self._ready_async = asyncio.Event()
        self._async_waiter = asyncio.Event()
        self._thread = threading.Thread(
            target=self._worker,
            name=f"ay-vid-{self.source.id}",
            daemon=True,
        )
        self._thread.start()
        await self._ready_async.wait()
        if self._error is not None:
            err = self._error
            await self.stop()
            if isinstance(err, MediaSourceError):
                raise err
            raise FFmpegError(f"PyAV video could not open {self.source.display_name!r}: {err}") from err

    def _signal_ready(self) -> None:
        if self._loop is not None and not self._loop.is_closed() and self._ready_async is not None:
            with contextlib.suppress(RuntimeError):
                self._loop.call_soon_threadsafe(self._ready_async.set)

    def _signal_async(self) -> None:
        waiter = self._async_waiter
        if waiter is not None and not waiter.is_set():
            waiter.set()

    def _push_frame(self, frame: Any) -> None:
        with self._cond:
            while len(self._queue) >= self._max_frames and not self._stop_event.is_set():
                self._cond.wait(timeout=0.05)
            if self._stop_event.is_set():
                return
            was_empty = not self._queue
            self._queue.append(frame)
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
                options["headers"] = "".join(
                    f"{k}: {v}\r\n" for k, v in self._http_headers.items()
                )
        return options

    def _target_dimensions(self, src_w: int, src_h: int) -> tuple[int, int]:
        if self.quality is VideoQuality.SOURCE or (self.quality.width <= 0 or self.quality.height <= 0):
            w = min(src_w or 1280, 1920)
            h = min(src_h or 720, 1080)
        else:
            w, h = self.quality.width, self.quality.height
            if src_w and src_h:
                ratio = src_w / float(src_h)
                w = min(src_w, w)
                h = int(w / ratio)
                if h > self.quality.height:
                    h = self.quality.height
                    w = int(h * ratio)
        # H.264 / yuv420p requires even width and height.
        return max(2, w - (w % 2)), max(2, h - (h % 2))

    def _worker(self) -> None:
        container: Any = None
        try:
            options = self._open_options()
            container = av.open(
                self.source.uri,
                options=options or None,
                timeout=self._timeout if self.source.kind is SourceKind.URL else None,
            )
            video_streams = container.streams.video
            if not video_streams:
                raise MediaSourceError(f"No video stream found in {self.source.display_name!r}")
            stream = video_streams[0]
            stream.thread_type = "AUTO"

            src_w = int(getattr(stream.codec_context, "width", 0) or 0)
            src_h = int(getattr(stream.codec_context, "height", 0) or 0)
            target_w, target_h = self._target_dimensions(src_w, src_h)
            self._detected_width = target_w
            self._detected_height = target_h

            avg_rate = getattr(stream, "average_rate", None)
            if self.quality.fps > 0:
                self._detected_fps = self.quality.fps
            elif avg_rate and float(avg_rate) > 0:
                self._detected_fps = max(1, min(60, int(round(float(avg_rate)))))
            else:
                self._detected_fps = 30

            seek_target = (
                self.source.start_at
                if self.source.start_at > 0 and not self.source.byte_offset and not self._is_image
                else 0.0
            )
            if seek_target > 0:
                try:
                    container.seek(int(seek_target * av.time_base), any_frame=False, backward=True)
                except Exception as exc:
                    logger.debug("PyAV video seek failed (%s), decoding from start", exc)

            self._signal_ready()

            still_frame: Any = None
            for packet in container.demux(stream):
                if self._stop_event.is_set():
                    break
                for frame in packet.decode():
                    if self._stop_event.is_set():
                        break
                    if (
                        seek_target > 0
                        and frame.pts is not None
                        and frame.time_base is not None
                        and float(frame.pts * frame.time_base) < seek_target - 0.05
                    ):
                        continue
                    reformatted = frame.reformat(
                        width=target_w,
                        height=target_h,
                        format="yuv420p",
                    )
                    reformatted.pts = None
                    if self._is_image:
                        still_frame = reformatted
                        break
                    self._push_frame(reformatted)
                if self._is_image and still_frame is not None:
                    break

            # If source is an image (cover art / banner), emit the formatted frame continuously.
            if self._is_image and still_frame is not None:
                while not self._stop_event.is_set():
                    self._push_frame(still_frame)
        except Exception as exc:
            self._error = exc
            self._signal_ready()
        finally:
            if container is not None:
                with contextlib.suppress(Exception):
                    container.close()
            with self._cond:
                self._queue.append(None)
                if self._loop is not None and not self._loop.is_closed():
                    with contextlib.suppress(RuntimeError):
                        self._loop.call_soon_threadsafe(self._signal_async)

    async def read_frame(self) -> Any:
        """Return the next ``yuv420p`` :class:`av.VideoFrame`, or ``None`` at EOF."""
        if self._eof:
            return None
        while True:
            item: Any = _MISSING
            with self._cond:
                if self._queue:
                    item = self._queue.popleft()
                    if len(self._queue) < self._max_frames:
                        self._cond.notify_all()
                elif self._async_waiter is not None:
                    self._async_waiter.clear()

            if item is _MISSING:
                if self._async_waiter is None:
                    return None
                await self._async_waiter.wait()
                continue

            if item is None:
                self._eof = True
                if self._error is not None:
                    raise FFmpegError(
                        f"PyAV video decode failed for {self.source.display_name!r}: {self._error}"
                    ) from self._error
                return None
            return item

    async def stop(self) -> None:
        self._stop_event.set()
        with self._cond:
            self._cond.notify_all()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            await asyncio.to_thread(thread.join, 2.0)
        self._eof = True

    async def __aenter__(self) -> PyAVVideoDecoder:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()


_MISSING = object()
