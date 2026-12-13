"""Exercise framework-owned Telegram request and media types without network access."""

from __future__ import annotations

import asyncio
import contextlib
import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiortc.rtcdtlstransport import RTCDtlsFingerprint

from aytgcalls import AyClient, BotClientNotAllowed, CallConfig, GroupCall, TransportError
from aytgcalls.adapters import detect_adapter
from aytgcalls.media.telegram import TelegramDownloader
from aytgcalls.telegram.discovery import ensure_assistant_in_chat

from .test_loopback import FakeSfu


@pytest.mark.parametrize("module", ["pyrogram", "hydrogram"])
async def test_pyrogram_family_schema_and_raw_updates(monkeypatch, module):
    sdk = pytest.importorskip(module)
    raw = sdk.raw

    class UserClient(sdk.Client):
        pass

    client = UserClient("offline", api_id=1, api_hash="test", in_memory=True)
    adapter = detect_adapter(client)
    expected = module
    if module == "pyrogram":
        for distribution in ("kurigram", "pyrofork"):
            try:
                if version(distribution) == sdk.__version__:
                    expected = distribution
                    break
            except PackageNotFoundError:
                continue
    assert adapter.client_name == expected
    peer = raw.types.InputPeerChannel(channel_id=123, access_hash=456)
    input_call = raw.types.InputGroupCall(id=42, access_hash=2)
    update = raw.types.UpdateGroupCallConnection(params=raw.types.DataJSON(data="{}"))

    async def invoke(request):
        assert request.write()
        if isinstance(request, raw.functions.channels.GetFullChannel):
            assert isinstance(request.channel, raw.types.InputChannel)
            return SimpleNamespace(full_chat=SimpleNamespace(call=input_call))
        if isinstance(request, raw.functions.phone.JoinGroupCall):
            assert isinstance(request.call, raw.types.InputGroupCall)
            assert isinstance(request.params, raw.types.DataJSON)
            return SimpleNamespace(updates=[update])
        if isinstance(request, raw.functions.phone.LeaveGroupCall):
            assert request.source == 7
        return []

    monkeypatch.setattr(client, "resolve_peer", AsyncMock(return_value=peer))
    monkeypatch.setattr(client, "invoke", invoke)
    installed = []
    monkeypatch.setattr(client, "add_handler", lambda handler, group: installed.append(handler))
    monkeypatch.setattr(client, "remove_handler", lambda handler, group: installed.remove(handler))

    discovered = await adapter.discover_call(-1000000000123, enrich=False)
    assert discovered.input_call is input_call
    assert await adapter.resolve_join_as_peer(peer, "channel") is peer
    assert (await adapter.join_group_call(input_call, params_json="{}")).params == "{}"
    await adapter.toggle_settings(input_call, join_muted=True)
    if not hasattr(raw.functions.phone, "SendGroupCallMessage"):
        with pytest.raises(TransportError, match="live call messages"):
            await adapter.send_call_message(input_call, "hello")
        with pytest.raises(TransportError, match="call chat settings"):
            await adapter.toggle_settings(input_call, messages_enabled=True)
    else:
        await adapter.send_call_message(input_call, "hello")
    await adapter.leave_group_call(input_call, 7)

    handler = AsyncMock()
    other_handler = AsyncMock()
    adapter.subscribe_updates(42, handler)
    assert isinstance(installed[0], sdk.handlers.RawUpdateHandler)
    await installed[0].callback(client, update, {}, {})
    assert handler.await_count == 1
    adapter.subscribe_updates(43, other_handler)
    await installed[0].callback(client, update, {}, {})
    assert handler.await_count == 1 and other_handler.await_count == 0
    adapter.unsubscribe_updates(43, other_handler)
    adapter.unsubscribe_updates(42, handler)
    assert installed == []


async def test_telethon_schema_and_media(tmp_path):
    telethon = pytest.importorskip("telethon")
    from telethon.sessions import MemorySession
    from telethon.tl import functions, types

    peer = types.InputPeerChannel(123, 456)
    input_call = types.InputGroupCall(42, 2)

    class OfflineClient(telethon.TelegramClient):
        async def get_input_entity(self, entity):
            return peer

        async def __call__(self, request, **kwargs):
            assert bytes(request)
            if isinstance(request, functions.channels.GetFullChannelRequest):
                assert isinstance(request.channel, types.InputChannel)
                return SimpleNamespace(full_chat=SimpleNamespace(call=input_call))
            if isinstance(request, functions.phone.JoinGroupCallRequest):
                assert request.call is input_call
                update = types.UpdateGroupCallConnection(params=types.DataJSON(data="{}"))
                return SimpleNamespace(updates=[update])
            assert isinstance(request, functions.phone.LeaveGroupCallRequest)
            return []

        async def download_media(self, media, file, **kwargs):
            assert isinstance(media, types.Document)
            path = Path(file) / "voice.ogg"
            await asyncio.to_thread(path.write_bytes, b"voice bytes")
            return str(path)

    user = OfflineClient(MemorySession(), api_id=1, api_hash="test")
    adapter = detect_adapter(user)
    assert adapter.client_name == "telethon"
    discovered = await adapter.discover_call(-1000000000123, enrich=False)
    assert discovered.input_call is input_call
    assert (await adapter.join_group_call(input_call, params_json="{}")).params == "{}"
    await adapter.leave_group_call(input_call, 7)
    document = types.Document(
        id=1,
        access_hash=2,
        file_reference=b"local",
        date=None,
        mime_type="audio/ogg",
        size=11,
        dc_id=1,
        attributes=[types.DocumentAttributeAudio(duration=1, voice=True)],
    )
    downloader = TelegramDownloader(user, directory=str(tmp_path))
    track = await downloader.resolve(SimpleNamespace(voice=document))
    assert await asyncio.to_thread(Path(track.uri).read_bytes) == b"voice bytes"
    downloader.release(track)
    assert not await asyncio.to_thread(Path(track.uri).exists)


async def test_ptb_application_invite_linked_chat_and_voice(monkeypatch, tmp_path):
    ptb = pytest.importorskip("telegram")
    from telegram.ext import Application

    group_id, channel_id = -1000000000123, -1000000000456
    application = Application.builder().token("123456:offline").build()
    chat_type = getattr(ptb, "ChatFullInfo", ptb.Chat)
    chat = chat_type.de_json(
        {
            "id": group_id,
            "type": "supergroup",
            "accent_color_id": 0,
            "max_reaction_count": 10,
            "linked_chat_id": channel_id,
        },
        application.bot,
    )
    monkeypatch.setattr(type(application.bot), "get_chat", AsyncMock(return_value=chat))
    invite = AsyncMock(return_value=SimpleNamespace(invite_link="https://t.me/+local"))
    monkeypatch.setattr(type(application.bot), "create_chat_invite_link", invite)

    class UserNotParticipant(Exception):
        pass

    assistant = SimpleNamespace(
        me=SimpleNamespace(id=123, is_bot=False),
        get_chat_member=AsyncMock(side_effect=UserNotParticipant),
        join_chat=AsyncMock(),
    )
    assert await ensure_assistant_in_chat(assistant, group_id, bot=application, force_check=True)
    assistant.join_chat.assert_awaited_once_with("https://t.me/+local")
    invite.assert_awaited_once_with(group_id)

    client = AyClient(assistant, bot=application, config=CallConfig())
    await client.start()
    assert await client.resolve_linked_chat(group_id) == channel_id
    await client.stop()
    with pytest.raises(BotClientNotAllowed, match="MTProto"):
        AyClient(application)

    async def download(*, custom_path):
        await asyncio.to_thread(Path(custom_path).write_bytes, b"voice bytes")

    file = SimpleNamespace(download_to_drive=AsyncMock(side_effect=download))
    get_file = AsyncMock(return_value=file)
    monkeypatch.setattr(type(application.bot), "get_file", get_file)
    voice = ptb.Voice(file_id="file", file_unique_id="unique", duration=1, mime_type="audio/ogg")
    message = ptb.Message.de_json(
        {
            "message_id": 1,
            "date": 0,
            "chat": {"id": group_id, "type": "supergroup"},
            "voice": voice.to_dict(),
        },
        application.bot,
    )
    update = ptb.Update(update_id=1, message=message)
    call = GroupCall(
        assistant, group_id, bot=application, config=CallConfig(download_dir=str(tmp_path))
    )
    track = await call._downloader.resolve(update)
    get_file.assert_awaited_once_with("file")
    assert await asyncio.to_thread(Path(track.uri).read_bytes) == b"voice bytes"
    await call.leave()
    assert not await asyncio.to_thread(Path(track.uri).exists)


def _ptb_test_application(chat_id, wav):
    from telegram.ext import Application
    from telegram.request import BaseRequest

    chat = {"id": chat_id, "type": "supergroup", "title": "Offline chat"}
    operations = []

    class OfflineRequest(BaseRequest):
        @property
        def read_timeout(self):
            return None

        async def initialize(self):
            pass

        async def shutdown(self):
            pass

        async def do_request(self, url, method, request_data=None, **kwargs):
            endpoint = url.rsplit("/", 1)[-1]
            operations.append(endpoint)
            if endpoint == "tone.wav":
                assert method == "GET"
                return 200, wav
            params = request_data.parameters if request_data is not None else {}
            if endpoint == "getMe":
                result = {
                    "id": 10,
                    "first_name": "Test bot",
                    "is_bot": True,
                    "username": "offline_bot",
                }
            elif endpoint == "getFile":
                assert params["file_id"] == "test-file"
                result = {
                    "file_id": "test-file",
                    "file_unique_id": "unique",
                    "file_path": "audio/tone.wav",
                    "file_size": len(wav),
                }
            elif endpoint == "sendMessage":
                assert params["chat_id"] == chat_id
                assert params["text"] == "Playing Test tone"
                result = {"message_id": 3, "date": 0, "chat": chat, "text": params["text"]}
            else:
                raise AssertionError(f"Unexpected Bot API method: {endpoint}")
            return 200, json.dumps({"ok": True, "result": result}).encode()

    transport = OfflineRequest()
    app = (
        Application.builder()
        .token("123456:offline")
        .request(transport)
        .get_updates_request(transport)
        .build()
    )
    return app, chat, operations


async def _play_ptb_command(app, client, chat):
    from telegram import Update
    from telegram.ext import CommandHandler

    tracks = []

    async def play(update, context):
        message = update.effective_message
        track, started = await client.play(message.chat_id, message.reply_to_message)
        assert started
        tracks.append(track)
        await message.reply_text(f"Playing {track.display_name}")

    app.add_handler(CommandHandler("play", play))
    sender = {"id": 42, "first_name": "Assistant", "is_bot": False}
    update = Update.de_json(
        {
            "update_id": 1,
            "message": {
                "message_id": 2,
                "date": 0,
                "chat": chat,
                "from": sender,
                "text": "/play",
                "entities": [{"type": "bot_command", "offset": 0, "length": 5}],
                "reply_to_message": {
                    "message_id": 1,
                    "date": 0,
                    "chat": chat,
                    "from": sender,
                    "audio": {
                        "file_id": "test-file",
                        "file_unique_id": "unique",
                        "duration": 1,
                        "mime_type": "audio/wav",
                        "file_name": "tone.wav",
                        "title": "Test tone",
                    },
                },
            },
        },
        app.bot,
    )
    await app.process_update(update)
    assert len(tracks) == 1
    return tracks[0]


@pytest.mark.parametrize("module", ["pyrogram", "hydrogram", "telethon"])
@pytest.mark.parametrize("use_ptb", [False, True], ids=["direct", "ptb"])
async def test_sdk_plays_audio_through_public_api(monkeypatch, tone_wav, tmp_path, module, use_ptb):
    sdk = pytest.importorskip(module)
    chat_id = -1000000000123
    me = SimpleNamespace(id=42, bot=False, is_bot=False)
    sfu = FakeSfu()
    accept_task = None
    left_sources = []

    if module == "telethon":
        from telethon.sessions import MemorySession
        from telethon.tl import types

        class UserClient(sdk.TelegramClient):
            async def __call__(self, request, **kwargs):
                assert bytes(request)
                return await exchange(request)

        user = UserClient(MemorySession(), api_id=1, api_hash="test")
        monkeypatch.setattr(user, "is_connected", lambda: True)
        monkeypatch.setattr(user, "disconnect", AsyncMock())
        monkeypatch.setattr(user, "get_me", AsyncMock(return_value=me))
        peer_lookup = "get_input_entity"
    else:
        types = sdk.raw.types
        user = sdk.Client("offline", api_id=1, api_hash="test", in_memory=True)
        monkeypatch.setattr(user, "is_connected", True)
        monkeypatch.setattr(user, "stop", AsyncMock())
        monkeypatch.setattr(user, "me", me)
        peer_lookup = "resolve_peer"

        async def invoke(request):
            assert request.write()
            return await exchange(request)

        monkeypatch.setattr(user, "invoke", invoke)

    peer = types.InputPeerChannel(channel_id=123, access_hash=456)
    input_call = types.InputGroupCall(id=43, access_hash=789)
    monkeypatch.setattr(user, peer_lookup, AsyncMock(return_value=peer))
    app = None
    if use_ptb:
        pytest.importorskip("telegram")
        wav = await asyncio.to_thread(tone_wav.read_bytes)
        app, chat, operations = _ptb_test_application(chat_id, wav)
    client = AyClient(
        user,
        bot=app,
        config=CallConfig(auto_leave=False, auto_reconnect=False, download_dir=str(tmp_path)),
    )

    async def exchange(request):
        nonlocal accept_task
        match type(request).__name__.removesuffix("Request"):
            case "GetFullChannel":
                return SimpleNamespace(full_chat=SimpleNamespace(call=input_call))
            case "JoinGroupCall":
                active = client.get_call(chat_id)
                assert active is not None and active._transport is not None
                for candidate in active._transport.local_candidates:
                    if candidate.protocol == "udp" and ":" not in candidate.ip:
                        await sfu.ice.addRemoteCandidate(candidate)
                await sfu.ice.addRemoteCandidate(None)
                payload = json.loads(request.params.data)
                certificate = payload["fingerprints"][0]
                remote = RTCDtlsFingerprint(certificate["hash"], certificate["fingerprint"])
                accept_task = asyncio.create_task(
                    sfu.accept(payload["ufrag"], payload["pwd"], remote)
                )
                update = types.UpdateGroupCallConnection(
                    params=types.DataJSON(data=json.dumps(sfu.join_response_json())),
                )
                return SimpleNamespace(updates=[update])
            case "CheckGroupCall":
                return list(request.sources)
            case "LeaveGroupCall":
                assert request.call is input_call
                left_sources.append(request.source)
                return None
            case _:
                raise AssertionError(f"Unexpected SDK request: {type(request).__name__}")

    async def receive_audio(receiver):
        while True:
            frame = await receiver.track.recv()
            if frame.to_ndarray().any():
                assert frame.sample_rate == 48_000
                return

    try:
        await sfu.gather()
        if app is not None:
            await app.initialize()
        await client.start()
        if app is None:
            _, started = await client.play(chat_id, tone_wav)
            assert started
        else:
            downloaded = await _play_ptb_command(app, client, chat)
            assert operations == ["getMe", "getFile", "tone.wav", "sendMessage"]
        active = client.get_call(chat_id)
        assert active is not None and active.is_connected and active.ssrc is not None
        source = active.ssrc
        assert accept_task is not None
        await asyncio.wait_for(accept_task, timeout=5)
        receiver = await sfu.start_receiver(source)
        await asyncio.wait_for(receive_audio(receiver), timeout=5)
        assert await client.leave(chat_id)
        assert left_sources == [source]
        assert client.get_call(chat_id) is None
        if app is not None:
            assert not await asyncio.to_thread(Path(downloaded.uri).exists)
    finally:
        if accept_task is not None:
            accept_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await accept_task
        await client.stop()
        if app is not None:
            await app.shutdown()
        await sfu.close()
