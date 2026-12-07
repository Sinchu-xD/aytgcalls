"""A complete Group + Linked-Channel + Channel music & video bot.

A bot **cannot** join a voice chat. The bot here only parses commands and dispatches to
the assistant (user) client, which is the one actually in the call.

    export API_ID=... API_HASH=... STRING_SESSION=... BOT_TOKEN=...
    python examples/bot_plus_assistant.py

Works everywhere — inside **Groups**, **Supergroups** (playing locally or into their
**Linked Channel**), and **directly inside Channels**:

    Group / Channel playback (song name, YouTube/Saavn/HTTP link, or reply to audio/video):
      /play <song|link>     or reply to voice/audio/video/document (caption works too)
      /vplay <song|link>    or reply to video/video_note/document
      /pause  /resume  /skip  /previous  /replay  /stop  /end
      /seek <secs>  /forward [secs]  /rewind [secs]
      /volume <0-200>  /mute  /unmute  /loop <n|track|queue|off>  /now  /queue

    Linked-Channel playback from a Group (assistant joins & plays in linked channel):
      /chplay <song|link>   (alias: /cplay) — auto-resolves group's linked channel
      /chvplay <song|link>  (alias: /cvplay) — video + audio in linked channel
      /setchannel <@ch|id>  — optional override if the group has no Telegram-linked channel
      /chpause  /chresume  /chskip  /chprevious  /chreplay  /chstop  /chend
      /chseek  /chvolume  /chmute  /chunmute  /chloop  /chnow  /chqueue  (also /c* aliases)
"""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from typing import Any

from pyrogram import Client, filters  # provided by kurigram
from pyrogram.enums import ChatType
from pyrogram.types import Message

from aytgcalls import AudioSource, AyCreds, SourceKind
from aytgcalls.call.factory import GroupCallFactory
from aytgcalls.exceptions import AytgcallsError
from aytgcalls.media.telegram import extract_media_with_kind, is_telegram_media
from aytgcalls.telegram import build_user_client

credentials = AyCreds.from_env().require()
if not credentials.bot_token:
    raise SystemExit("BOT_TOKEN is required for the command interface")

# The user ("assistant") session — this is the account that joins the voice chat.
assistant: Client = build_user_client(credentials, name="assistant")

# The bot session — commands only. It never touches the call.
bot = Client(
    name="commander",
    api_id=credentials.api_id,
    api_hash=credentials.api_hash,
    bot_token=credentials.bot_token,
    in_memory=True,
)

# Passing ``bot=bot`` lets ``ay.play()`` auto-join the assistant into groups & channels via invite link.
ay = GroupCallFactory(assistant, bot=bot)
_CHAT_SCOPE = filters.group | filters.channel
_CUSTOM_CHANNELS: dict[int, int | str] = {}
_DOWNLOAD_DIR = tempfile.mkdtemp(prefix="aybot_media_")


def _command_name(message: Message) -> str:
    return (message.command[0] if message.command else "").lower()


def _is_channel_command(cmd: str) -> bool:
    return cmd.startswith("ch") or (cmd.startswith("c") and cmd not in {"clear"})


def _base_action(cmd: str) -> str:
    if cmd.startswith("ch"):
        return cmd[2:]
    if cmd.startswith("c") and len(cmd) > 2:
        return cmd[1:]
    return cmd


def argument(message: Message, default: str | None = None) -> str | None:
    text = message.text or message.caption or ""
    parts = text.split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else default


def number(message: Message, default: float) -> float:
    try:
        return float(argument(message) or default)
    except ValueError:
        return default


def _chat_id(message: Message) -> int:
    chat = message.chat
    if chat is None or chat.id is None:
        raise AytgcallsError("Cannot determine chat ID for this message.")
    return int(chat.id)


def _is_channel_chat(message: Message) -> bool:
    chat_type = getattr(message.chat, "type", None)
    return chat_type == ChatType.CHANNEL


def _file_exists(path: str) -> bool:
    return os.path.isfile(path)


async def _resolve_target_chat(message: Message, *, channel_mode: bool) -> int | str:
    """Return ``message.chat.id``, or resolve the linked channel for ``/ch*`` commands."""
    chat_id = _chat_id(message)
    if not channel_mode or _is_channel_chat(message):
        return chat_id
    if chat_id in _CUSTOM_CHANNELS:
        return _CUSTOM_CHANNELS[chat_id]

    try:
        chat = await bot.get_chat(chat_id)
        linked = getattr(chat, "linked_chat", None)
        if linked is not None and getattr(linked, "id", None) is not None:
            return int(linked.id)
    except Exception:
        pass

    try:
        return await ay.resolve_linked_chat(chat_id)
    except AytgcallsError as exc:
        raise AytgcallsError(
            "No linked channel found for this group. Link a channel in Group Settings "
            "or run `/setchannel @your_channel`."
        ) from exc


async def _extract_source(message: Message) -> Any | None:
    """Resolve text query/URL or download replied/captioned Telegram audio/video media."""
    query = argument(message)
    if query:
        return query

    media_msg: Message | None = None
    if message.reply_to_message is not None and is_telegram_media(message.reply_to_message):
        media_msg = message.reply_to_message
    elif is_telegram_media(message):
        media_msg = message

    if media_msg is None:
        return None

    # Download via the bot session that received the message so bot/assistant file_reference
    # mismatches cannot break replied or /chplay cross-chat media files.
    media, kind = extract_media_with_kind(media_msg)
    label = (
        getattr(media, "title", None)
        or getattr(media, "file_name", None)
        or getattr(media, "performer", None)
        or (f"telegram {kind}" if kind else "telegram media")
    )
    try:
        downloaded = await bot.download_media(
            media_msg, file_name=_DOWNLOAD_DIR + os.sep, in_memory=False
        )
        if isinstance(downloaded, list):
            downloaded = downloaded[0] if downloaded else None
        if downloaded:
            file_path = str(downloaded)
            if await asyncio.to_thread(_file_exists, file_path):
                return AudioSource(uri=file_path, kind=SourceKind.FILE, title=str(label))
    except Exception:
        pass
    return media_msg


@bot.on_message(filters.command(["setchannel", "clearchannel"]) & filters.group)  # type: ignore[misc]
async def configure_channel(_: Client, message: Message) -> None:
    cmd = _command_name(message)
    chat_id = _chat_id(message)
    if cmd == "clearchannel":
        _CUSTOM_CHANNELS.pop(chat_id, None)
        await message.reply("Cleared custom channel target; `/chplay` will use Telegram linked channel.")
        return

    raw_target = argument(message)
    if not raw_target:
        await message.reply("Usage: `/setchannel @channel` or `/setchannel -100...`")
        return
    target: int | str = int(raw_target) if raw_target.lstrip("-").isdigit() else raw_target
    _CUSTOM_CHANNELS[chat_id] = target
    await message.reply(f"Channel play target set to `{target}`.")


@bot.on_message(  # type: ignore[misc]
    filters.command(["play", "add", "vplay", "video", "chplay", "cplay", "chvplay", "cvplay"])
    & _CHAT_SCOPE
)
async def play(_: Client, message: Message) -> None:
    cmd = _command_name(message)
    channel_mode = _is_channel_command(cmd)
    want_video = cmd in {"vplay", "video", "chvplay", "cvplay"}

    source = await _extract_source(message)
    if not source:
        prefix = f"/{cmd}"
        await message.reply(
            f"Usage: `{prefix} <song name | url>` — or reply to an audio/video file."
        )
        return

    try:
        target_chat = await _resolve_target_chat(message, channel_mode=channel_mode)
        in_channel = channel_mode or _is_channel_chat(message)
        join_as = os.environ.get("CHANNEL_JOIN_AS") or None
        track, started = await ay.play(
            target_chat,
            source,
            video=want_video,
            join_as=join_as,
            auto_start=True if in_channel else None,
        )
    except AytgcallsError as exc:
        await message.reply(f"❌ {exc}")
        return

    where = f" in channel `{target_chat}`" if channel_mode and target_chat != _chat_id(message) else ""
    mode = "🎬 Video" if want_video else "▶️ Playing"
    await message.reply(
        f"{mode} **{track.display_name}**{where}"
        if started
        else f"➕ Queued **{track.display_name}**{where} (#{len(ay[target_chat].queue)})"
    )


@bot.on_message(  # type: ignore[misc]
    filters.command(
        [
            "pause", "resume", "skip", "previous", "replay", "stop", "end",
            "chpause", "chresume", "chskip", "chprevious", "chreplay", "chstop", "chend",
            "cpause", "cresume", "cskip", "cprevious", "creplay", "cstop", "cend",
        ]
    )
    & _CHAT_SCOPE
)
async def control(_: Client, message: Message) -> None:
    cmd = _command_name(message)
    action = _base_action(cmd)
    try:
        chat = await _resolve_target_chat(message, channel_mode=_is_channel_command(cmd))
        if action == "pause":
            await ay.pause(chat)
            await message.reply("⏸ Paused")
        elif action == "resume":
            await ay.resume(chat)
            await message.reply("▶️ Resumed")
        elif action == "skip":
            following = await ay.skip(chat)
            await message.reply(
                f"⏭ **{following.display_name}**" if following else "⏭ Queue finished"
            )
        elif action == "previous":
            earlier = await ay.previous(chat)
            await message.reply(
                f"⏮ **{earlier.display_name}**" if earlier else "⏮ No previous track"
            )
        elif action == "replay":
            await ay.replay(chat)
            await message.reply("🔁 From the top")
        else:  # stop / end
            await ay.stop(chat)
            await message.reply("⏹ Stopped and left the voice chat")
    except AytgcallsError as exc:
        await message.reply(f"❌ {exc}")


@bot.on_message(  # type: ignore[misc]
    filters.command(
        [
            "seek", "forward", "rewind",
            "chseek", "chforward", "chrewind",
            "cseek", "cforward", "crewind",
        ]
    )
    & _CHAT_SCOPE
)
async def seeking(_: Client, message: Message) -> None:
    cmd = _command_name(message)
    action = _base_action(cmd)
    try:
        chat = await _resolve_target_chat(message, channel_mode=_is_channel_command(cmd))
        if action == "seek":
            if argument(message) is None:
                await message.reply(f"Usage: `/{cmd} <seconds>`")
                return
            landed = await ay.seek(chat, number(message, 0))
        elif action == "forward":
            landed = await ay.forward(chat, number(message, 10))
        else:
            landed = await ay.rewind(chat, number(message, 10))
    except AytgcallsError as exc:
        await message.reply(f"❌ {exc}")
        return
    info = ay.now_playing(chat)
    if info is None:
        await message.reply(f"⏩ `{landed:.1f}s`")
        return
    await message.reply(
        f"⏩ `{info.format_time(landed)} / {info.format_time(info.duration)}`\n"
        f"{info.progress_bar()}"
    )


@bot.on_message(  # type: ignore[misc]
    filters.command(
        ["volume", "mute", "unmute", "chvolume", "chmute", "chunmute", "cvolume", "cmute", "cunmute"]
    )
    & _CHAT_SCOPE
)
async def loudness(_: Client, message: Message) -> None:
    cmd = _command_name(message)
    action = _base_action(cmd)
    try:
        chat = await _resolve_target_chat(message, channel_mode=_is_channel_command(cmd))
        if action == "mute":
            await ay.mute(chat)
            await message.reply("🔇 Muted")
        elif action == "unmute":
            await ay.unmute(chat)
            await message.reply("🔊 Unmuted")
        else:
            percent = int(number(message, -1))
            if not 0 <= percent <= 200:
                await message.reply(f"Usage: `/{cmd} <0-200>`")
                return
            await ay.set_volume(chat, percent)
            await message.reply(f"🔊 Volume {percent}%")
    except AytgcallsError as exc:
        await message.reply(f"❌ {exc}")


@bot.on_message(filters.command(["loop", "chloop", "cloop"]) & _CHAT_SCOPE)  # type: ignore[misc]
async def loop(_: Client, message: Message) -> None:
    cmd = _command_name(message)
    try:
        chat = await _resolve_target_chat(message, channel_mode=_is_channel_command(cmd))
        mode = await ay.loop(chat, argument(message, "off"))
    except (AytgcallsError, ValueError) as exc:
        await message.reply(f"❌ {exc}")
        return
    times = ay[chat].queue.loop_times
    await message.reply(f"🔁 Loop: **{mode.value}**" + (f" ×{times}" if times else ""))


@bot.on_message(  # type: ignore[misc]
    filters.command(["now", "np", "queue", "chnow", "cnow", "chqueue", "cqueue"]) & _CHAT_SCOPE
)
async def status(_: Client, message: Message) -> None:
    cmd = _command_name(message)
    action = _base_action(cmd)
    try:
        chat = await _resolve_target_chat(message, channel_mode=_is_channel_command(cmd))
    except AytgcallsError as exc:
        await message.reply(f"❌ {exc}")
        return

    info = ay.now_playing(chat)
    if info is None or info.source is None:
        await message.reply("Nothing is playing here.")
        return
    if action == "queue":
        items = ay[chat].queue.items
        if not items:
            await message.reply(f"Now: **{info.title}**\nQueue is empty.")
            return
        lines = "\n".join(f"{i + 1}. {t.display_name}" for i, t in enumerate(items[:15]))
        await message.reply(f"Now: **{info.title}**\n\n**Up next**\n{lines}")
        return
    await message.reply(
        f"**{info.title}**\n"
        f"`{info.format_time(info.position)} / {info.format_time(info.duration)}`\n"
        f"{info.progress_bar()}\n"
        f"state: {info.state.value} · volume: {info.volume:.0f}% · "
        f"loop: {info.loop.value} · queued: {info.queued}"
    )


async def main() -> None:
    await assistant.start()
    await bot.start()
    print("Assistant and bot are running (Groups + Linked Channels + Channels). Ctrl-C to quit.")
    try:
        await asyncio.Event().wait()
    finally:
        await ay.leave_all()
        await bot.stop()
        await assistant.stop()
        shutil.rmtree(_DOWNLOAD_DIR, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
