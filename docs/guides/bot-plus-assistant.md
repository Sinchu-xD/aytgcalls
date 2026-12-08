# Bot + Assistant Pattern (Production Music Bot)

Because Telegram restricts `phone.joinGroupCall` to **user accounts**, production Telegram music bots run **two Kurigram clients side by side**:

1. **Public Bot (`BOT_TOKEN`):** Receives `/play`, `/skip`, `/chplay`, `/pause`, `/bass` commands from users.
2. **Assistant Account (`STRING_SESSION` via `AyClient` / `AyFac`):** Streams audio and video into the group or channel voice chat.

---

## Minimal Production Setup

Pass `bot=bot_client` into `AyClient` (or `AyFac`) so the assistant (`STRING_SESSION`) can automatically export invite links and approve its own join requests when added to a new group or channel:

=== "Auto-Assistant (`AyClient(creds, bot=bot)`)"

    ```python title="music_bot.py" linenums="1"
    import asyncio
    from pyrogram import Client, filters
    from pyrogram.types import Message
    from aytgcalls import AudioFilter, AyClient, AyCreds, install_fast_loop

    install_fast_loop()
    creds = AyCreds.from_env().require()

    # Bot handles slash commands + auto-invites (it NEVER joins the voice chat)
    bot = Client(
        "music_bot",
        api_id=creds.api_id,
        api_hash=creds.api_hash,
        bot_token=creds.bot_token,
        in_memory=True,
    )

    # `creds` creates & starts the assistant USER session (STRING_SESSION) for VC calls;
    # optional `bot=bot` lets play() auto-invite the assistant into private chats.
    calls = AyClient(creds, bot=bot)


    @bot.on_message(filters.command("play") & filters.group)
    async def on_play(_: Client, message: Message) -> None:
        query = message.text.split(maxsplit=1)[1] if len(message.text.split()) > 1 else ""
        if not query and message.reply_to_message:
            track, started = await calls.play(message.chat.id, message.reply_to_message)
        else:
            track, started = await calls.play(message.chat.id, query)
        status = "Playing" if started else "Queued"
        await message.reply_text(f"{status}: {track.display_name}")


    @bot.on_message(filters.command("chplay") & filters.group)
    async def on_chplay(_: Client, message: Message) -> None:
        query = message.text.split(maxsplit=1)[1]
        track, _ = await calls.play(
            message.chat.id, query, linked=True, join_as="channel", auto_start=True
        )
        await message.reply_text(f"Streaming on linked channel: {track.display_name}")


    @bot.on_message(filters.command("bass") & filters.group)
    async def on_bass(_: Client, message: Message) -> None:
        await calls.set_filter(message.chat.id, AudioFilter.BASS_BOOST)
        await message.reply_text("Bass Boost enabled!")


    async def main() -> None:
        await bot.start()
        await calls.start()  # starts the assistant user session internally
        print("Music bot is live!")
        await calls.run()


    asyncio.run(main())
    ```

=== "Explicit Assistant (`AyFac(assistant, bot=bot)`)"

    ```python title="explicit_assistant.py" linenums="1"
    import asyncio
    from pyrogram import Client, filters
    from aytgcalls import AyCreds, AyFac, idle

    creds = AyCreds.from_env().require()

    # 1. Assistant USER session — this account actually joins the Voice Chat
    assistant = Client(
        "assistant",
        api_id=creds.api_id,
        api_hash=creds.api_hash,
        session_string=creds.session_string,
        in_memory=True,
    )

    # 2. Bot session — receives /play commands only (helper for auto-invite)
    bot = Client(
        "music_bot",
        api_id=creds.api_id,
        api_hash=creds.api_hash,
        bot_token=creds.bot_token,
        in_memory=True,
    )

    calls = AyFac(assistant, bot=bot)


    @bot.on_message(filters.command("play") & filters.group)
    async def on_play(_: Client, message) -> None:
        query = message.text.split(maxsplit=1)[1]
        track, _ = await calls.play(message.chat.id, query)
        await message.reply_text(f"Playing: {track.display_name}")


    async def main() -> None:
        await assistant.start()
        await bot.start()
        await idle()


    asyncio.run(main())
    ```

See the full runnable script in [`examples/bot_plus_assistant.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/examples/bot_plus_assistant.py).
