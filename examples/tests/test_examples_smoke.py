"""Smoke tests for all per-SDK example scripts in ``examples/mtproto/``."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from aytgcalls import AyCreds, EngineStats

_MTPROTO_DIR = Path(__file__).resolve().parents[1] / "mtproto"


def _load_mtproto_example(filename: str) -> ModuleType:
    path = _MTPROTO_DIR / filename
    spec = importlib.util.spec_from_file_location(f"_mtproto_example_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("filename", "required_module", "expected_adapters"),
    [
        ("kurigram.py", "pyrogram", {"kurigram", "pyrofork", "pyrogram"}),
        ("pyrogram.py", "pyrogram", {"kurigram", "pyrofork", "pyrogram"}),
        ("pyrofork.py", "pyrogram", {"kurigram", "pyrofork", "pyrogram"}),
        ("hydrogram.py", "hydrogram", {"hydrogram"}),
        ("telethon.py", "telethon", {"telethon"}),
    ],
)
async def test_mtproto_examples_build_and_register(
    filename: str,
    required_module: str,
    expected_adapters: set[str],
) -> None:
    pytest.importorskip(required_module)
    mod = _load_mtproto_example(filename)

    if required_module == "telethon":
        from telethon.sessions import StringSession

        session = StringSession().save()
    else:
        session = "abc"

    creds = AyCreds(
        api_id=12345,
        api_hash="0123456789abcdef0123456789abcdef",
        session_string=session,
        bot_token="123456:TEST_BOT_TOKEN",
    )
    assistant, bot, calls = mod.build_clients(creds)
    assert assistant is not None
    assert bot is not None
    assert calls.adapter is not None
    assert calls.adapter.client_name in expected_adapters
    mod.register_handlers(bot, calls)


@pytest.mark.asyncio
async def test_ptb_example_handlers() -> None:
    pytest.importorskip("telegram")
    mod = _load_mtproto_example("python_telegram_bot.py")

    app = mod.build_application("123456:TEST_TOKEN")
    registered = {
        cmd
        for handler in app.handlers[0]
        if hasattr(handler, "commands")
        for cmd in handler.commands
    }
    assert {
        "play",
        "vplay",
        "chplay",
        "pause",
        "resume",
        "skip",
        "previous",
        "seek",
        "loop",
        "shuffle",
        "queue",
        "stats",
        "end",
    }.issubset(registered)

    replies: list[str] = []

    async def fake_reply(text: str, **_kwargs: Any) -> None:
        replies.append(text)

    fake_track = SimpleNamespace(display_name="Demo Track")
    fake_calls = SimpleNamespace(
        play=AsyncMock(return_value=(fake_track, True)),
        pause=AsyncMock(),
        resume=AsyncMock(),
        skip=AsyncMock(return_value=fake_track),
        previous=AsyncMock(return_value=fake_track),
        seek=AsyncMock(return_value=12.5),
        shuffle=AsyncMock(),
        get_queue=lambda _chat_id: [fake_track],
        stats=AsyncMock(return_value=EngineStats(active_calls=1, max_concurrent_calls=8)),
        end_call=AsyncMock(return_value=True),
    )

    msg = SimpleNamespace(
        chat_id=-1001234567890,
        reply_to_message=None,
        reply_text=fake_reply,
    )
    update = SimpleNamespace(effective_message=msg)
    ctx = SimpleNamespace(
        args=["yt:lofi"],
        application=SimpleNamespace(bot_data={"calls": fake_calls}),
    )

    await mod.cmd_play(update, ctx)
    fake_calls.play.assert_awaited_once()
    assert replies[-1] == "Playing (audio): Demo Track"

    await mod.cmd_queue(update, ctx)
    assert "Demo Track" in replies[-1]

    await mod.cmd_stats(update, ctx)
    assert "Active calls: 1/8" in replies[-1]

    await mod.cmd_pause(update, ctx)
    fake_calls.pause.assert_awaited_once_with(-1001234567890)
