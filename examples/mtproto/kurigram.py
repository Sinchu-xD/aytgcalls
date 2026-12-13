"""Kurigram MTProto assistant + optional command bot example.

Install:
    pip install "aytgcalls[kurigram]"

Environment:
    export API_ID=12345678
    export API_HASH="0123456789abcdef0123456789abcdef"
    export STRING_SESSION="1BQANOTE..."
    export BOT_TOKEN="123456:ABC-DEF..."  # optional: use a bot for commands

Run:
    python examples/mtproto/kurigram.py
"""

from __future__ import annotations

import asyncio
from typing import Any

from pyrogram import Client, filters  # provided by kurigram
from pyrogram.types import Message

from aytgcalls import AudioQuality, AyClient, AyCreds, CallConfig, idle, install_fast_loop
from aytgcalls.exceptions import AytgcallsError


def build_clients(creds: AyCreds) -> tuple[Client, Client | None, AyClient]:
    """Create Kurigram assistant (+ optional command bot) wired to ``AyClient``."""
    assistant = Client(
        name="ay_kurigram_assistant",
        api_id=creds.api_id,
        api_hash=creds.api_hash,
        session_string=creds.session_string,
        in_memory=True,
    )
    bot = (
        Client(
            name="ay_kurigram_bot",
            api_id=creds.api_id,
            api_hash=creds.api_hash,
            bot_token=creds.bot_token,
            in_memory=True,
        )
        if creds.bot_token
        else None
    )
    cfg = CallConfig(audio_quality=AudioQuality.HIGH, auto_pause_when_empty=True)
    calls = AyClient(assistant, bot=bot, config=cfg)
    return assistant, bot, calls


def register_handlers(commander: Client, calls: AyClient) -> None:
    """Attach group/channel playback commands to ``commander``."""

    @commander.on_message(filters.command(["play", "vplay", "chplay"]) & (filters.group | filters.channel))
    async def on_play(_: Client, message: Message) -> None:
        cmd = (message.command[0] if message.command else "play").lower()
        parts = (message.text or message.caption or "").split(maxsplit=1)
        source: Any = parts[1].strip() if len(parts) > 1 else message.reply_to_message
        if source is None:
            await message.reply_text("Usage: /play <query|url> or reply to audio/video.")
            return
        try:
            track, started = await calls.play(
                message.chat.id,
                source,
                video=(cmd == "vplay"),
                linked=(cmd == "chplay"),
                join_as="channel" if cmd == "chplay" else None,
                auto_start=True if cmd == "chplay" else None,
            )
        except AytgcallsError as exc:
            await message.reply_text(f"Playback failed: {exc}")
            return
        await message.reply_text(f"{'Playing' if started else 'Queued'}: {track.display_name}")

    @commander.on_message(filters.command(["pause", "resume", "skip", "queue", "end"]) & (filters.group | filters.channel))
    async def on_control(_: Client, message: Message) -> None:
        cmd = (message.command[0] if message.command else "").lower()
        chat_id = message.chat.id
        if cmd == "pause":
            await calls.pause(chat_id)
            await message.reply_text("Paused.")
        elif cmd == "resume":
            await calls.resume(chat_id)
            await message.reply_text("Resumed.")
        elif cmd == "skip":
            nxt = await calls.skip(chat_id)
            await message.reply_text(f"Skipped -> {nxt.display_name}" if nxt else "Queue finished.")
        elif cmd == "queue":
            items = calls.get_queue(chat_id)
            text = "\n".join(f"{i}. {t.display_name}" for i, t in enumerate(items[:15], 1))
            await message.reply_text(f"Upcoming:\n{text}" if items else "Queue is empty.")
        elif cmd == "end":
            await calls.end_call(chat_id)
            await message.reply_text("Left voice chat.")


async def main() -> None:
    creds = AyCreds.from_env().require()
    assistant, bot, calls = build_clients(creds)
    commander = bot or assistant
    register_handlers(commander, calls)

    await calls.start()
    if bot is not None:
        await bot.start()
    try:
        print(f"Kurigram bot ready (adapter={calls.adapter.client_name if calls.adapter else '?'})")
        await idle()
    finally:
        if bot is not None:
            await bot.stop()
        await calls.stop()


if __name__ == "__main__":
    install_fast_loop()
    asyncio.run(main())
