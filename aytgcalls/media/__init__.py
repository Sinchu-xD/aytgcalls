"""Media pipeline: source validation, FFmpeg decode, ring buffer, gain, Opus."""

from .av_decoder import PyAVDecoder
from .av_video import PyAVVideoDecoder
from .buffer import PcmRingBuffer
from .cache import ResolutionCache, get_resolution_cache
from .ffmpeg import FFmpegProcess, build_ffmpeg_args
from .filters import AudioFilter, AudioFilterProcessor, AyFilter
from .http import HttpStreamReader, create_shared_http_session
from .metadata import MediaInfo, probe_media_info
from .opus import OpusEncoder, opus_available
from .saavn import is_saavn_source, resolve_saavn
from .source import probe_source, validate_source
from .telegram import TelegramDownloader, is_telegram_media
from .volume import apply_gain, percent_to_gain, telegram_volume
from .youtube import (
    is_youtube_query,
    is_youtube_url,
    resolve_aytube,
    resolve_url,
    search_aytube,
)

__all__ = [
    "PyAVDecoder",
    "PyAVVideoDecoder",
    "AudioFilter",
    "AyFilter",
    "AudioFilterProcessor",
    "PcmRingBuffer",
    "ResolutionCache",
    "get_resolution_cache",
    "FFmpegProcess",
    "build_ffmpeg_args",
    "HttpStreamReader",
    "create_shared_http_session",
    "MediaInfo",
    "probe_media_info",
    "TelegramDownloader",
    "is_telegram_media",
    "OpusEncoder",
    "opus_available",
    "is_saavn_source",
    "resolve_saavn",
    "is_youtube_query",
    "is_youtube_url",
    "resolve_aytube",
    "resolve_url",
    "search_aytube",
    "probe_source",
    "validate_source",
    "apply_gain",
    "percent_to_gain",
    "telegram_volume",
]
