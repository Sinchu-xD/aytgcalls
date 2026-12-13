"""python-telegram-bot (Bot API) + MTProto Assistant voice/video bot.

Telegram Bot API bots cannot join group voice chats directly, so ``python-telegram-bot``
handles user commands and uploaded media while an MTProto assistant user session
(``API_ID``, ``API_HASH``, ``STRING_SESSION``) joins and streams via
``AyClient(..., bot=application)``.

Install:
    pip install "aytgcalls[kurigram,ptb]"

Environment:
    export API_ID=12345678
    export API_HASH="0123456789abcdef0123456789abcdef"
    export STRING_SESSION="1BQANOTE..."
    export BOT_TOKEN="123456:ABC-DEF..."

Run:
    python examples/mtproto/python_telegram_bot.py
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from telegram import Message, Update
from telegram.ext import Application, CommandHandler, ContextTypes

from aytgcalls import AudioQuality, AyClient, AyCreds, CallConfig, VideoQuality, install_fast_loop
from aytgcalls.exceptions import AytgcallsError


def _extract_source(message: Message, args: list[str] | None) -> Any:
    if args:
        return " ".join(args).strip()
    if message.reply_to_message is not None:
        return message.reply_to_message
    return None


def _get_calls(context: ContextTypes.DEFAULT_TYPE) -> AyClient:
    return context.application.bot_data["calls"]


async def _cmd_play(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    *,
    video: bool = False,
    linked: bool = False,
) -> None:
    message = update.effective_message
    if message is None:
        return
    source = _extract_source(message, context.args)
    if source is None:
        await message.reply_text("Usage: /play <query|url> or reply to audio/video.")
        return

    calls = _get_calls(context)
    try:
        track, started = await calls.play(
            message.chat_id,
            source,
            video=video,
            video_quality=VideoQuality.HD_720p,
            linked=linked,
            join_as="channel" if linked else None,
            auto_start=True if linked else None,
        )
    except AytgcallsError as exc:
        await message.reply_text(f"Playback failed: {exc}")
        return

    mode = "Playing" if started else "Queued"
    label = "video" if video else "audio"
    await message.reply_text(f"{mode} ({label}): {track.display_name}")


async def cmd_play(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _cmd_play(update, context)


async def cmd_vplay(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _cmd_play(update, context, video=True)


async def cmd_chplay(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _cmd_play(update, context, linked=True)


async def cmd_pause(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    await _get_calls(context).pause(message.chat_id)
    await message.reply_text("Paused.")


async def cmd_resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    await _get_calls(context).resume(message.chat_id)
    await message.reply_text("Resumed.")


async def cmd_skip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    nxt = await _get_calls(context).skip(message.chat_id)
    await message.reply_text(f"Skipped -> {nxt.display_name}" if nxt else "Queue finished.")


async def cmd_previous(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    prev = await _get_calls(context).previous(message.chat_id)
    await message.reply_text(f"Playing previous: {prev.display_name}" if prev else "No previous track.")


async def cmd_seek(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    if not context.args:
        await message.reply_text("Usage: /seek <seconds>")
        return
    try:
        pos = await _get_calls(context).seek(message.chat_id, float(context.args[0]))
    except (ValueError, AytgcallsError) as exc:
        await message.reply_text(f"Seek failed: {exc}")
        return
    await message.reply_text(f"Seeked to {pos:.1f}s.")


async def cmd_loop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    arg = context.args[0] if context.args else None
    mode = await _get_calls(context).loop(message.chat_id, arg)
    await message.reply_text(f"Loop mode: {mode.name.lower()}")


async def cmd_shuffle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    await _get_calls(context).shuffle(message.chat_id)
    await message.reply_text("Queue shuffled.")


async def cmd_queue(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    items = _get_calls(context).get_queue(message.chat_id)
    if not items:
        await message.reply_text("Queue is empty.")
        return
    lines = [f"{idx}. {item.display_name}" for idx, item in enumerate(items[:15], start=1)]
    await message.reply_text("Upcoming:\n" + "\n".join(lines))


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    st = await _get_calls(context).stats()
    await message.reply_text(
        f"Active calls: {st.active_calls}/{st.max_concurrent_calls}\n"
        f"FFmpeg workers: {len(st.ffmpeg_processes)}\n"
        f"Uptime: {st.uptime_seconds:.0f}s"
    )


async def cmd_end(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    await _get_calls(context).end_call(message.chat_id)
    await message.reply_text("Left voice chat.")


def build_application(
    bot_token: str,
    *,
    calls_factory: Callable[[Application[Any, Any, Any, Any, Any, Any]], AyClient] | None = None,
) -> Application[Any, Any, Any, Any, Any, Any]:
    """Create a configured PTB ``Application`` wired to ``AyClient``."""

    async def post_init(application: Application[Any, Any, Any, Any, Any, Any]) -> None:
        if calls_factory is not None:
            calls = calls_factory(application)
        else:
            cfg = CallConfig(audio_quality=AudioQuality.HIGH, auto_pause_when_empty=True)
            calls = AyClient(AyCreds.from_env().require(), bot=application, config=cfg)

        @calls.on_error
        async def _on_error(call: Any, exc: Exception) -> None:
            print(f"[aytgcalls] call {call.chat_id} error: {exc}")

        await calls.start()
        application.bot_data["calls"] = calls

    async def post_shutdown(application: Application[Any, Any, Any, Any, Any, Any]) -> None:
        calls: AyClient | None = application.bot_data.pop("calls", None)
        if calls is not None:
            await calls.stop()

    app = (
        Application.builder()
        .token(bot_token)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    handlers = {
        "play": cmd_play,
        "vplay": cmd_vplay,
        "chplay": cmd_chplay,
        "pause": cmd_pause,
        "resume": cmd_resume,
        "skip": cmd_skip,
        "previous": cmd_previous,
        "seek": cmd_seek,
        "loop": cmd_loop,
        "shuffle": cmd_shuffle,
        "queue": cmd_queue,
        "stats": cmd_stats,
        "end": cmd_end,
    }
    for name, callback in handlers.items():
        app.add_handler(CommandHandler(name, callback))
    return app


def main() -> None:
    install_fast_loop()
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("BOT_TOKEN environment variable is required.")
    build_application(token).run_polling()


if __name__ == "__main__":
    main()
