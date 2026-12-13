"""Bounded zero-copy PCM jitter/prefetch ring buffer.

A writer task pushes fixed-size 20 ms stereo PCM frames into a pre-allocated
``bytearray`` slab; the RTP track pulls frames via ``memoryview`` slices (or
``bytes`` for legacy callers) without per-frame heap allocation churn.
"""

from __future__ import annotations

import asyncio
import collections

from ..logger import get_logger
from ..types import BYTES_PER_FRAME, FRAME_MS

logger = get_logger("media.buffer")

__all__ = ["PcmRingBuffer"]


class PcmRingBuffer:
    """Async FIFO circular ring buffer backed by a pre-allocated ``bytearray`` slab."""

    def __init__(
        self,
        *,
        capacity_ms: int = 400,
        prefetch_ms: int = 200,
        frame_bytes: int = BYTES_PER_FRAME,
        frame_ms: int = FRAME_MS,
    ) -> None:
        self._frame_bytes = frame_bytes
        self._frame_ms = frame_ms
        self._capacity = max(2, capacity_ms // frame_ms)
        self._prefetch = max(1, min(prefetch_ms // frame_ms, self._capacity))

        # Pre-allocated contiguous slab partitioned into zero-copy memoryview frame slots.
        self._slab = bytearray(self._capacity * self._frame_bytes)
        self._slab_mv = memoryview(self._slab)
        self._slots: list[memoryview] = [
            self._slab_mv[i * self._frame_bytes : (i + 1) * self._frame_bytes]
            for i in range(self._capacity)
        ]
        # FIFO of active slot indices, or -1 for an EOF sentinel.
        self._pending: collections.deque[int] = collections.deque()
        self._free: collections.deque[int] = collections.deque(range(self._capacity))
        self._lengths: list[int] = [0] * self._capacity

        self._primed = asyncio.Event()
        #: Set whenever the buffer holds nothing; lets the player await drain cleanly.
        self._drained = asyncio.Event()
        self._drained.set()
        self._has_item = asyncio.Event()
        self._has_space = asyncio.Event()
        self._has_space.set()

        self._eof = False
        self._eof_queued = False
        self._closed = False
        self.frames_written = 0
        self.frames_read = 0

    @property
    def capacity_frames(self) -> int:
        return self._capacity

    @property
    def prefetch_frames(self) -> int:
        return self._prefetch

    @property
    def size(self) -> int:
        return len(self._pending)

    @property
    def buffered_ms(self) -> int:
        return len(self._pending) * self._frame_ms

    @property
    def is_primed(self) -> bool:
        return self._primed.is_set()

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def at_eof(self) -> bool:
        """EOF sentinel pushed *and* consumed (nothing pending)."""
        return self._eof and not self._eof_queued and len(self._pending) == 0

    def _enqueue_frame(self, data: bytes | bytearray | memoryview) -> bool:
        if self._closed or not self._free:
            return False
        slot = self._free[0]
        n = min(len(data), self._frame_bytes)
        mv = self._slots[slot]
        if n > 0:
            mv[:n] = memoryview(data)[:n]
        self._free.popleft()
        self._lengths[slot] = n
        self._pending.append(slot)
        self.frames_written += 1
        self._drained.clear()
        self._has_item.set()
        if not self._free:
            self._has_space.clear()
        if not self._primed.is_set() and len(self._pending) >= self._prefetch:
            self._primed.set()
        return True

    async def write(self, frame: bytes | bytearray | memoryview) -> None:
        """Append one frame, awaiting ring capacity (writer backpressure)."""
        if self._closed:
            return
        while not self._free:
            if self._closed:
                return
            await self._has_space.wait()
        self._enqueue_frame(frame)

    def try_write(self, frame: bytes | bytearray | memoryview) -> bool:
        """Non-blocking write; returns ``False`` when the ring is full."""
        return self._enqueue_frame(frame)

    async def mark_eof(self) -> None:
        """Enqueue an EOF marker behind buffered frames."""
        self._eof = True
        self._eof_queued = True
        self._pending.append(-1)
        self._drained.clear()
        self._primed.set()
        self._has_item.set()

    def reset_eof(self) -> None:
        """Clear EOF state so the ring buffer can be reused for another source."""
        self._eof = False
        self._eof_queued = False

    async def wait_primed(self, timeout: float | None = None) -> bool:
        """Block until the prefetch threshold (or EOF) is reached."""
        if self._primed.is_set():
            return True
        try:
            await asyncio.wait_for(self._primed.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return False
        return True

    async def wait_drained(self, timeout: float | None = None) -> bool:
        """Block until every buffered frame has been consumed (or ``timeout``)."""
        if not self._pending:
            return True
        try:
            await asyncio.wait_for(self._drained.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return False
        return True

    def _pop_slot(self) -> tuple[int, int] | None:
        """Pop the oldest slot index + length, or ``(-1, 0)`` on EOF, or ``None`` if empty."""
        if self._closed or not self._pending:
            if not self._pending:
                self._drained.set()
                self._has_item.clear()
            return None
        slot = self._pending.popleft()
        if not self._pending:
            self._drained.set()
            self._has_item.clear()
        if slot == -1:
            self._eof = True
            self._eof_queued = False
            return (-1, 0)
        n = self._lengths[slot]
        self.frames_read += 1
        return (slot, n)

    def _release_slot(self, slot: int) -> None:
        self._free.append(slot)
        self._has_space.set()

    def read_into(self, dest: bytearray | memoryview) -> int | None:
        """Copy a frame into ``dest`` without allocating a returned bytes object.

        Return the byte count written or ``None`` when empty or at EOF.
        """
        if self._closed or not self._pending:
            return None
        slot = self._pending[0]
        if slot >= 0 and (n := self._lengths[slot]) > 0:
            memoryview(dest)[:n] = self._slots[slot][:n]
        popped = self._pop_slot()
        if popped is None:
            return None
        slot, n = popped
        if slot == -1:
            return None
        self._release_slot(slot)
        return n

    def finish_prefetch(self) -> None:
        """Release any buffered tail when no more media is expected."""
        if self._pending:
            self._primed.set()

    def read_nowait(self) -> bytes | None:
        """Pop one frame, or ``None`` when empty/EOF. Never blocks."""
        popped = self._pop_slot()
        if popped is None:
            return None
        slot, n = popped
        if slot == -1:
            return None
        out = bytes(self._slots[slot][:n])
        self._release_slot(slot)
        return out

    async def read(self, timeout: float | None = None) -> bytes | None:
        """Pop one frame, waiting up to ``timeout`` seconds."""
        while not self._closed:
            if self._pending:
                return self.read_nowait()
            try:
                if timeout is not None:
                    await asyncio.wait_for(self._has_item.wait(), timeout=timeout)
                else:
                    await self._has_item.wait()
            except asyncio.TimeoutError:
                return None
        return None

    def clear(self) -> None:
        """Drop everything buffered (used by skip/stop so stale audio never plays)."""
        self._pending.clear()
        self._free.clear()
        self._free.extend(range(self._capacity))
        self._has_item.clear()
        self._has_space.set()
        self._primed.clear()
        self._drained.set()
        self._eof = False
        self._eof_queued = False

    def close(self) -> None:
        """Close the buffer and release waiters."""
        self._closed = True
        self.clear()
        self._primed.set()
        self._has_space.set()
        self._has_item.set()
