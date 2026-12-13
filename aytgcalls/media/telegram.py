"""Turn Telegram media into something FFmpeg can play.

``play()`` accepts more than paths and URLs: hand it a Kurigram ``Message`` (a voice note,
an audio track, a document, a video) or any media object carrying a ``file_id`` and it is
downloaded through the same MTProto session that is already in the call, then played like
any other file.

Downloads land in a temporary directory and are deleted as soon as the track finishes, so
nothing accumulates on disk.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import tempfile
from typing import Any

from ..exceptions import InvalidAudioSource, MediaSourceError
from ..logger import get_logger
from ..telegram.discovery import bot_api_client
from ..types import AudioSource, SourceKind

logger = get_logger("media.telegram")

__all__ = [
    "is_telegram_media",
    "extract_media",
    "extract_media_with_kind",
    "TelegramDownloader",
]

#: Message attributes that can carry playable audio, in priority order.
_MEDIA_ATTRS = ("voice", "audio", "document", "video", "video_note", "animation")


def extract_media_with_kind(source: Any) -> tuple[Any | None, str | None]:
    """Return ``(media, kind)`` for ``source``.

    ``kind`` is the *message attribute* the media came from (``"voice"``, ``"audio"``…),
    which is a far more reliable label than the media object's class name.
    """
    if source is None or isinstance(source, (str, bytes, os.PathLike, AudioSource)):
        return None, None
    source = getattr(source, "effective_message", None) or source
    for attribute in _MEDIA_ATTRS:
        media = getattr(source, attribute, None)
        if _is_downloadable(media):
            return media, attribute
    if _is_downloadable(source):
        return source, None
    return None, None


def _is_downloadable(media: Any) -> bool:
    # Telethon exposes raw Documents instead of Bot API/Pyrogram file IDs.
    return bool(getattr(media, "file_id", None)) or (
        getattr(media, "mime_type", None) is not None
        and getattr(media, "file_reference", None) is not None
    )


def extract_media(source: Any) -> Any | None:
    """Return the downloadable media object inside ``source``, or ``None``.

    Accepts a ``Message`` (picks its voice/audio/document/video) or a media object that
    already has a ``file_id``.
    """
    return extract_media_with_kind(source)[0]


def is_telegram_media(source: Any) -> bool:
    """Whether ``source`` is a Telegram message/media that needs downloading."""
    return extract_media(source) is not None


def _size_or_none(path: str) -> int | None:
    """Blocking stat, meant to be run through :func:`asyncio.to_thread`."""
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _title_for(media: Any, kind: str | None = None) -> str:
    """A human label: real metadata first, then the message attribute it came from."""
    for attribute in ("title", "file_name"):
        value = getattr(media, attribute, None)
        if value:
            return str(value)
    performer = getattr(media, "performer", None)
    if performer:
        return str(performer)
    label = (kind or type(media).__name__).lower()
    return "voice message" if label in {"voice", "video_note"} else f"telegram {label}"


_DOC_MEDIA_EXTENSIONS = frozenset(
    {
        ".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".oga", ".opus",
        ".webm", ".mka", ".mp4", ".mkv", ".mov", ".avi", ".ts", ".wma",
    }
)


def _is_playable_mime(media: Any) -> bool:
    mime = str(getattr(media, "mime_type", "") or "").lower()
    if not mime or mime.startswith(("audio/", "video/")) or mime == "application/ogg":
        return True
    if mime == "application/octet-stream":
        file_name = str(getattr(media, "file_name", "") or "").lower()
        return os.path.splitext(file_name)[1] in _DOC_MEDIA_EXTENSIONS
    return False


class TelegramDownloader:
    """Downloads Telegram media to a temp dir and cleans up after itself."""

    def __init__(
        self, client: Any, *, bot: Any = None, directory: str | None = None,
    ) -> None:
        self._client = client
        self._bot = bot_api_client(bot)
        self._root = directory
        self._owns_root = directory is None
        self._files: dict[str, str] = {}

    @property
    def directory(self) -> str:
        if self._root is None:
            self._root = tempfile.mkdtemp(prefix="aytgcalls_")
        os.makedirs(self._root, exist_ok=True)
        return self._root

    async def resolve(self, source: Any) -> AudioSource:
        """Download ``source`` and return a playable :class:`AudioSource`.

        :raises InvalidAudioSource: ``source`` carries no downloadable media.
        :raises MediaSourceError: the download failed or produced nothing.
        """
        media, kind = extract_media_with_kind(source)
        if media is None:
            raise InvalidAudioSource(f"{type(source).__name__} carries no Telegram media")

        mime = str(getattr(media, "mime_type", "") or "")
        if not _is_playable_mime(media):
            raise InvalidAudioSource(
                f"Telegram media has mime type {mime!r}, which is not audio or video."
            )

        title = _title_for(media, kind)
        logger.info("Downloading %s from Telegram…", title)
        try:
            result = await self._download(media)
        except Exception as exc:
            raise MediaSourceError(f"Could not download {title!r} from Telegram: {exc}") from exc
        # download_media returns str | list[str] (and None if the download failed).
        downloaded: str | None
        if isinstance(result, list):
            downloaded = str(result[0]) if result else None
        else:
            downloaded = str(result) if result else None
        if not downloaded:
            raise MediaSourceError(f"Telegram download for {title!r} produced no file")

        path = downloaded
        size = await asyncio.to_thread(_size_or_none, path)
        if size is None:
            raise MediaSourceError(
                f"Telegram download for {title!r} produced no file at {path!r}"
            )
        logger.info("Downloaded %s (%.1f KiB)", title, size / 1024)
        track = AudioSource(uri=path, kind=SourceKind.FILE, title=title)
        self._files[track.id] = path
        return track

    async def _download(self, media: Any) -> Any:
        media_file = getattr(media, "get_file", None)
        if callable(media_file):
            bot_get_file = getattr(self._bot, "get_file", None)
            file = await bot_get_file(media.file_id) if callable(bot_get_file) else await media_file()
            suffix = os.path.splitext(getattr(media, "file_name", "") or "")[1]
            fd, target = tempfile.mkstemp(dir=self.directory, suffix=suffix)
            os.close(fd)
            try:
                await file.download_to_drive(custom_path=target)
                return target
            except BaseException:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(target)
                raise
        if getattr(media, "file_reference", None) is not None:
            return await self._client.download_media(media, file=self.directory + os.sep)
        return await self._client.download_media(
            media.file_id, file_name=self.directory + os.sep, in_memory=False,
        )

    def release(self, source: AudioSource) -> None:
        """Delete the temp file backing ``source``, if we downloaded it."""
        path = self._files.pop(source.id, None)
        if path and os.path.exists(path):
            try:
                os.remove(path)
                logger.debug("Removed temp download %s", path)
            except OSError as exc:
                logger.debug("Could not remove %s: %s", path, exc)

    def owns(self, source: AudioSource) -> bool:
        return source.id in self._files

    def cleanup(self) -> None:
        """Delete every remaining download (and the temp dir, if we made it)."""
        for path in list(self._files.values()):
            if os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass
        self._files.clear()
        if self._owns_root and self._root and os.path.isdir(self._root):
            shutil.rmtree(self._root, ignore_errors=True)
            self._root = None
