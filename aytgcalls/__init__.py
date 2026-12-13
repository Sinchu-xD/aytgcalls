"""aytgcalls — play audio into Telegram group voice chats.

Kurigram (MTProto) for signaling, aiortc (ICE/DTLS-SRTP/RTP) for media, FFmpeg for
decoding. No py-tgcalls, no tgcalls, no Telethon.

    from aytgcalls import AyClient, AyCreds

    call = AyClient(AyCreds.from_env())
    await call.start()

    # all controls take chat_id first
    await call.play(-1001234567890, "song.mp3")
    await call.pause(-1001234567890)
    await call.resume(-1001234567890)
    await call.seek(-1001234567890, 45)
    await call.skip(-1001234567890)
    await call.end(-1001234567890)
    await call.stop()
"""

from __future__ import annotations

import asyncio
import signal
from typing import TYPE_CHECKING, Any

from .config import AyConfig, AyCreds, CallConfig, TelegramCredentials, install_fast_loop
from .exceptions import (
    AlreadyJoined,
    AlreadyPlaying,
    AssistantNotInChatError,
    AyTgCallsError,
    AytgcallsError,
    BotClientNotAllowed,
    CallLimitError,
    DTLSHandshakeFailed,
    ExtractorError,
    FFmpegError,
    FFmpegNotInstalled,
    GroupCallNotFound,
    ICEFailed,
    InvalidAudioSource,
    MediaSourceError,
    NoActiveCallError,
    NotInGroup,
    NotJoined,
    NotPlaying,
    OpusError,
    QueueFullError,
    StreamTimeoutError,
    TelegramCallError,
    TransportError,
)
from .logger import enable_debug, get_logger
from .media.filters import AudioFilter, AyFilter
from .types import (
    BYTES_PER_FRAME,
    CHANNELS,
    FRAME_MS,
    SAMPLE_RATE,
    SAMPLES_PER_FRAME,
    AudioQuality,
    AudioSource,
    AyAudioQuality,
    AyDisconnectReason,
    AyEndReason,
    AyKind,
    AyLoop,
    AySource,
    AyState,
    AyStats,
    AyTrack,
    AyVideoQuality,
    CallStats,
    DisconnectReason,
    EngineStats,
    LoopMode,
    PlaybackState,
    SourceKind,
    StreamEndReason,
    TrackInfo,
    VideoQuality,
)

__version__ = "0.7.0"

if TYPE_CHECKING:
    from .adapters import (
        BaseClientAdapter,
        HydrogramAdapter,
        KurigramAdapter,
        PyroforkAdapter,
        PyrogramAdapter,
        TelethonAdapter,
        detect_adapter,
    )
    from .call.factory import AyFac, GroupCallFactory
    from .call.group_call import AyCall, GroupCall
    from .client import AyClient
    from .media.extractors import BaseExtractor, ExtractorRegistry
    from .player.player import AyPlayer, Player
    from .player.queue import AyQueue, TrackQueue
    from .telegram.discovery import ensure_assistant_in_chat, resolve_linked_chat


def __getattr__(name: str) -> object:
    """Lazily expose the call classes.

    ``GroupCall`` pulls in aiortc and (indirectly) kurigram. Importing them lazily keeps
    ``import aytgcalls`` cheap and lets the SDP/media layers be used on a machine without
    an MTProto stack installed.
    """
    if name in ("AyCall", "GroupCall"):
        from .call.group_call import GroupCall

        return GroupCall
    if name in ("AyFac", "GroupCallFactory"):
        from .call.factory import GroupCallFactory

        return GroupCallFactory
    if name == "AyClient":
        from .client import AyClient

        return AyClient
    if name in ("AyPlayer", "Player"):
        from .player.player import Player

        return Player
    if name in ("AyQueue", "TrackQueue"):
        from .player.queue import TrackQueue

        return TrackQueue
    if name == "resolve_linked_chat":
        from .telegram.discovery import resolve_linked_chat

        return resolve_linked_chat
    if name == "ensure_assistant_in_chat":
        from .telegram.discovery import ensure_assistant_in_chat

        return ensure_assistant_in_chat
    if name in (
        "BaseClientAdapter",
        "KurigramAdapter",
        "PyroforkAdapter",
        "PyrogramAdapter",
        "HydrogramAdapter",
        "TelethonAdapter",
        "detect_adapter",
    ):
        from . import adapters

        return getattr(adapters, name)
    if name in ("BaseExtractor", "ExtractorRegistry"):
        from .media import extractors

        return getattr(extractors, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


async def idle() -> None:
    """Block until ``SIGINT`` or ``SIGTERM`` is received."""
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def _on_signal(_sig: int, _frame: Any = None) -> None:
        loop.call_soon_threadsafe(stop_event.set)

    installed: list[signal.Signals] = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
            installed.append(sig)
        except (NotImplementedError, RuntimeError, ValueError):
            try:
                signal.signal(sig, _on_signal)
            except (ValueError, OSError):
                pass
    try:
        await stop_event.wait()
    finally:
        for sig in installed:
            loop.remove_signal_handler(sig)


def clear_cache() -> None:
    """Clear stream URL resolution cache and verified chat membership cache."""
    from .media.cache import get_resolution_cache
    from .telegram.discovery import clear_verified_chats

    get_resolution_cache().clear()
    clear_verified_chats()


__all__ = [
    "__version__",
    "AyCall",
    "AyFac",
    "AyPlayer",
    "AyQueue",
    "AyConfig",
    "AyCreds",
    "AyLoop",
    "AyFilter",
    "AyAudioQuality",
    "AyVideoQuality",
    "AyState",
    "AySource",
    "AyTrack",
    "AyStats",
    "AyKind",
    "AyEndReason",
    "AyDisconnectReason",
    "GroupCall",
    "GroupCallFactory",
    "AyClient",
    "BaseClientAdapter",
    "KurigramAdapter",
    "PyroforkAdapter",
    "PyrogramAdapter",
    "HydrogramAdapter",
    "TelethonAdapter",
    "detect_adapter",
    "BaseExtractor",
    "ExtractorRegistry",
    "Player",
    "TrackQueue",
    "ensure_assistant_in_chat",
    "resolve_linked_chat",
    "idle",
    "clear_cache",
    # config
    "CallConfig",
    "TelegramCredentials",
    "install_fast_loop",
    # types
    "AudioFilter",
    "AudioQuality",
    "VideoQuality",
    "AudioSource",
    "CallStats",
    "EngineStats",
    "DisconnectReason",
    "LoopMode",
    "PlaybackState",
    "SourceKind",
    "StreamEndReason",
    "TrackInfo",
    "SAMPLE_RATE",
    "CHANNELS",
    "FRAME_MS",
    "SAMPLES_PER_FRAME",
    "BYTES_PER_FRAME",
    # logging
    "enable_debug",
    "get_logger",
    # exceptions
    "AytgcallsError",
    "AyTgCallsError",
    "BotClientNotAllowed",
    "GroupCallNotFound",
    "NoActiveCallError",
    "NotInGroup",
    "AssistantNotInChatError",
    "AlreadyJoined",
    "NotJoined",
    "AlreadyPlaying",
    "NotPlaying",
    "InvalidAudioSource",
    "MediaSourceError",
    "ExtractorError",
    "FFmpegError",
    "FFmpegNotInstalled",
    "StreamTimeoutError",
    "QueueFullError",
    "CallLimitError",
    "OpusError",
    "TransportError",
    "ICEFailed",
    "DTLSHandshakeFailed",
    "TelegramCallError",
]
