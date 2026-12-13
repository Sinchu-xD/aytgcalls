"""Telethon MTProto assistant + optional Telethon bot example.

Install:
    pip install "aytgcalls[telethon]"

Environment:
    export API_ID=12345678
    export API_HASH="0123456789abcdef0123456789abcdef"
    export STRING_SESSION="1BQANOTE..."  # Telethon StringSession
    export BOT_TOKEN="123456:ABC-DEF..."  # optional: use a bot for commands

Run:
    python examples/mtproto/telethon.py
"""

from __future__ import annotations

import asyncio
from typing import Any

from telethon import TelegramClient, events
from telethon.sessions import MemorySession, StringSession

from aytgcalls import AudioQuality, AyClient, AyCreds, CallConfig, idle, install_fast_loop
from aytgcalls.exceptions import AytgcallsError


def build_clients(creds: AyCreds) -> tuple[TelegramClient, TelegramClient | None, AyClient]:
    """Create Telethon assistant (+ optional Telethon bot) wired to ``AyClient``."""
    if creds.api_id is None or creds.api_hash is None:
        raise ValueError("API_ID and API_HASH are required for Telethon.")

    session = StringSession(creds.session_string) if creds.session_string else MemorySession()
    assistant = TelegramClient(session, creds.api_id, creds.api_hash)
    bot = (
        TelegramClient(MemorySession(), creds.api_id, creds.api_hash)
        if creds.bot_token
        else None
    )
    cfg = CallConfig(audio_quality=AudioQuality.HIGH, auto_pause_when_empty=True)
    calls = AyClient(assistant, bot=bot, config=cfg)
    return assistant, bot, calls


def register_handlers(commander: TelegramClient, calls: AyClient) -> None:
    """Attach group/channel playback commands using Telethon ``events.NewMessage``."""

    @commander.on(events.NewMessage(pattern=r"^/(v?play)(?:\s+(.*))?$"))
    async def on_play(event: Any) -> None:
        if not (event.is_group or event.is_channel):
            return
        cmd = event.pattern_match.group(1).lower()
        arg = (event.pattern_match.group(2) or "").strip()
        source: Any = arg or (await event.get_reply_message() if event.is_reply else None)
        if source is None:
            await event.reply("Usage: /play <query|url> or reply to audio/video.")
            return
        try:
            track, started = await calls.play(event.chat_id, source, video=(cmd == "vplay"))
        except AytgcallsError as exc:
            await event.reply(f"Playback failed: {exc}")
            return
        await event.reply(f"{'Playing' if started else 'Queued'}: {track.display_name}")

    @commander.on(events.NewMessage(pattern=r"^/(pause|resume|skip|queue|end)\b"))
    async def on_control(event: Any) -> None:
        if not (event.is_group or event.is_channel):
            return
        cmd = event.pattern_match.group(1).lower()
        chat_id = event.chat_id
        if cmd == "pause":
            await calls.pause(chat_id)
            await event.reply("Paused.")
        elif cmd == "resume":
            await calls.resume(chat_id)
            await event.reply("Resumed.")
        elif cmd == "skip":
            nxt = await calls.skip(chat_id)
            await event.reply(f"Skipped -> {nxt.display_name}" if nxt else "Queue finished.")
        elif cmd == "queue":
            items = calls.get_queue(chat_id)
            text = "\n".join(f"{i}. {t.display_name}" for i, t in enumerate(items[:15], 1))
            await event.reply(f"Upcoming:\n{text}" if items else "Queue is empty.")
        elif cmd == "end":
            await calls.end_call(chat_id)
            await event.reply("Left voice chat.")


async def main() -> None:
    creds = AyCreds.from_env().require()
    assistant, bot, calls = build_clients(creds)
    commander = bot or assistant
    register_handlers(commander, calls)

    await calls.start()
    if bot is not None and creds.bot_token:
        await bot.start(bot_token=creds.bot_token)
    try:
        print(f"Telethon bot ready (adapter={calls.adapter.client_name if calls.adapter else '?'})")
        await idle()
    finally:
        if bot is not None:
            await bot.disconnect()
        await calls.stop()


if __name__ == "__main__":
    install_fast_loop()
    asyncio.run(main())
