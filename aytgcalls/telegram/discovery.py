"""Find the active group call for a chat.

``full_chat.call`` is the ``InputGroupCall`` (id + access_hash) that every ``phone.*``
method needs. It is ``None`` when no voice chat is running.
"""

from __future__ import annotations

import contextlib
import random
import weakref
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..exceptions import GroupCallNotFound, NotInGroup, TelegramCallError
from ..logger import get_logger
from .client import import_pyrogram_family

if TYPE_CHECKING:
    from pyrogram import Client

logger = get_logger("telegram.discovery")

__all__ = [
    "DiscoveredCall",
    "clear_verified_chats",
    "discover_group_call",
    "ensure_assistant_in_chat",
    "invalidate_discovered_call",
    "invalidate_verified_chat",
    "resolve_join_as_peer",
    "resolve_linked_chat",
]

_VERIFIED_CHATS: set[tuple[int, int | str]] = set()
_MAX_VERIFIED_CHATS = 2048
_CALL_CACHE: weakref.WeakKeyDictionary[Any, dict[int | str, DiscoveredCall]] = (
    weakref.WeakKeyDictionary()
)


def _client_call_cache(client: Any) -> dict[int | str, DiscoveredCall] | None:
    try:
        cache = _CALL_CACHE.get(client)
        if cache is None:
            cache = {}
            _CALL_CACHE[client] = cache
        return cache
    except TypeError:
        return None


def invalidate_discovered_call(client: Any, chat_id: int | str | None = None) -> None:
    """Drop cached :class:`DiscoveredCall` entries for ``client`` (or one ``chat_id``)."""
    with contextlib.suppress(TypeError):
        cache = _CALL_CACHE.get(client)
        if cache is None:
            return
        if chat_id is None:
            cache.clear()
        else:
            cache.pop(chat_id, None)


def _mark_verified_chat(assistant: Client, chat_id: int | str) -> None:
    if len(_VERIFIED_CHATS) >= _MAX_VERIFIED_CHATS:
        _VERIFIED_CHATS.clear()
    _VERIFIED_CHATS.add((id(assistant), chat_id))

_MISSING_MEMBER_ERRORS = frozenset(
    {
        "UserNotParticipant",
        "ChannelPrivate",
        "ChannelInvalid",
        "PeerIdInvalid",
        "ChatIdInvalid",
    }
)
_BANNED_ERRORS = frozenset({"UserBannedInChannel", "ChatWriteForbidden"})


def _error_tag(exc: BaseException) -> str:
    return type(exc).__name__


def invalidate_verified_chat(assistant: Client, chat_id: int | str) -> None:
    """Drop cached membership verification for ``(assistant, chat_id)``."""
    _VERIFIED_CHATS.discard((id(assistant), chat_id))


def clear_verified_chats() -> None:
    """Clear cached chat-membership and group-call discovery tables."""
    _VERIFIED_CHATS.clear()
    _CALL_CACHE.clear()


async def _get_assistant_id(assistant: Client) -> int | None:
    me = getattr(assistant, "me", None)
    uid = getattr(me, "id", None)
    if uid is not None:
        return int(uid)
    get_me = getattr(assistant, "get_me", None)
    if callable(get_me):
        with contextlib.suppress(Exception):
            me = await get_me()
            uid = getattr(me, "id", None)
            if uid is not None:
                return int(uid)
    return None


def bot_api_client(bot: Any) -> Any:
    """Accept a bot object or the python-telegram-bot Application that owns it."""
    if bot is None or callable(getattr(bot, "get_chat", None)):
        return bot
    return getattr(bot, "bot", bot)


async def _export_invite_link(bot: Any, chat_id: int | str, cached_chat: Any = None) -> str | None:
    existing = getattr(cached_chat, "invite_link", None)
    if existing:
        return str(existing)
    create_fn = getattr(bot, "create_chat_invite_link", None)
    if callable(create_fn):
        with contextlib.suppress(Exception):
            created = await create_fn(chat_id)
            link = getattr(created, "invite_link", None)
            if link:
                return str(link)
    # Support older helpers with only the primary invite API.
    export_fn = getattr(bot, "export_chat_invite_link", None)
    if callable(export_fn):
        with contextlib.suppress(Exception):
            link = await export_fn(chat_id)
            if link:
                return str(link)
    return None


async def _join_via_target(
    assistant: Client,
    chat_id: int | str,
    target: str,
    *,
    bot: Client | None,
    assistant_id: int | None,
) -> bool:
    """Attempt ``assistant.join_chat(target)``, approving join requests via ``bot`` if needed."""
    try:
        await assistant.join_chat(target)
        _mark_verified_chat(assistant, chat_id)
        logger.info("Assistant auto-joined %s", chat_id)
        return True
    except Exception as exc:
        tag = _error_tag(exc)
        msg = str(exc)
        if tag == "UserAlreadyParticipant" or "USER_ALREADY_PARTICIPANT" in msg:
            _mark_verified_chat(assistant, chat_id)
            return False
        if tag == "InviteRequestSent" or "INVITE_REQUEST_SENT" in msg:
            approve = getattr(bot, "approve_chat_join_request", None) if bot is not None else None
            if callable(approve) and assistant_id is not None:
                await approve(chat_id, assistant_id)
                _mark_verified_chat(assistant, chat_id)
                logger.info("Assistant join request auto-approved in %s", chat_id)
                return True
            raise NotInGroup(
                f"Join request sent for assistant in {chat_id!r}, but could not auto-approve."
            ) from exc
        if tag in _BANNED_ERRORS or "USER_BANNED_IN_CHANNEL" in msg:
            raise NotInGroup(
                f"Assistant is banned in {chat_id!r}; unban the assistant account first."
            ) from exc
        raise


async def ensure_assistant_in_chat(
    assistant: Client,
    chat_id: int | str,
    *,
    bot: Any = None,
    force_check: bool = False,
) -> bool:
    """Ensure ``assistant`` is a member of ``chat_id`` (group, supergroup, or channel).

    When ``assistant`` is missing, joins automatically using the public ``@username`` or an
    invite link exported via ``bot`` (and approves pending join requests when ``bot`` is admin).

    :returns: ``True`` if the assistant joined during this call, ``False`` if already a member
        (or if this minimal client mock has no ``join_chat`` / ``get_chat_member`` methods).
    :raises NotInGroup: assistant cannot join (banned, missing bot invite rights, etc.).
    """
    bot = bot_api_client(bot)
    cache_key = (id(assistant), chat_id)
    if not force_check and cache_key in _VERIFIED_CHATS:
        return False

    join_fn = getattr(assistant, "join_chat", None)
    get_member_fn = getattr(assistant, "get_chat_member", None)
    if not callable(join_fn) and bot is None:
        return False

    assistant_id = await _get_assistant_id(assistant)
    cached_chat: Any = None
    already_member = False
    is_banned = False

    if callable(get_member_fn):
        try:
            member = await get_member_fn(chat_id, assistant_id or "me")
            status = getattr(member, "status", None)
            status_str = str(getattr(status, "value", status) or "").lower()
            if status_str in {"banned", "kicked"}:
                is_banned = True
            elif status_str not in {"left", "none"}:
                already_member = True
        except Exception as exc:
            tag = _error_tag(exc)
            msg = str(exc)
            if tag in _MISSING_MEMBER_ERRORS or any(
                k in msg for k in ("USER_NOT_PARTICIPANT", "CHANNEL_PRIVATE", "PEER_ID_INVALID")
            ):
                already_member = False
            elif tag == "ChatAdminRequired" and bot is not None and assistant_id is not None:
                bot_member_fn = getattr(bot, "get_chat_member", None)
                if callable(bot_member_fn):
                    try:
                        bmember = await bot_member_fn(chat_id, assistant_id)
                        bstatus = getattr(bmember, "status", None)
                        bstatus_str = str(getattr(bstatus, "value", bstatus) or "").lower()
                        if bstatus_str in {"banned", "kicked"}:
                            is_banned = True
                        elif bstatus_str not in {"left", "none"}:
                            already_member = True
                    except Exception:
                        already_member = False
            else:
                already_member = False

    if already_member:
        _mark_verified_chat(assistant, chat_id)
        return False

    if is_banned:
        unban_fn = getattr(bot, "unban_chat_member", None) if bot is not None else None
        if callable(unban_fn) and assistant_id is not None:
            try:
                await unban_fn(chat_id, assistant_id)
            except Exception as exc:
                raise NotInGroup(
                    f"Assistant is banned in {chat_id!r} and bot failed to unban: {exc}"
                ) from exc
        else:
            raise NotInGroup(
                f"Assistant is banned in {chat_id!r}; unban it or give the bot ban rights."
            )

    if not callable(join_fn):
        return False

    username: str | None = None
    if isinstance(chat_id, str) and not chat_id.lstrip("-").isdigit():
        username = chat_id
    elif bot is not None and callable(getattr(bot, "get_chat", None)):
        with contextlib.suppress(Exception):
            cached_chat = await bot.get_chat(chat_id)
            uname = getattr(cached_chat, "username", None)
            if uname:
                username = str(uname)

    if username:
        try:
            return await _join_via_target(
                assistant, chat_id, username, bot=bot, assistant_id=assistant_id
            )
        except NotInGroup:
            raise
        except Exception as exc:
            logger.debug("Public username join failed for %r (%s): %s", chat_id, username, exc)
            if bot is None:
                raise NotInGroup(
                    f"Assistant could not join public chat {chat_id!r}: {exc}"
                ) from exc

    if bot is None:
        raise NotInGroup(
            f"Assistant is not in {chat_id!r}. Pass bot=... to AyFac/AyClient or add the "
            "assistant account to the group/channel."
        )

    invite_link = await _export_invite_link(bot, chat_id, cached_chat=cached_chat)
    if not invite_link:
        raise NotInGroup(
            f"Assistant is not in {chat_id!r} and bot could not export an invite link "
            "(ensure bot has Invite Users admin permission)."
        )

    try:
        return await _join_via_target(
            assistant, chat_id, invite_link, bot=bot, assistant_id=assistant_id
        )
    except NotInGroup:
        raise
    except Exception as exc:
        tag = _error_tag(exc)
        if tag == "InviteHashExpired" or "INVITE_HASH_EXPIRED" in str(exc):
            fresh_link = await _export_invite_link(bot, chat_id, cached_chat=None)
            if fresh_link and fresh_link != invite_link:
                try:
                    return await _join_via_target(
                        assistant, chat_id, fresh_link, bot=bot, assistant_id=assistant_id
                    )
                except NotInGroup:
                    raise
                except Exception as retry_exc:
                    raise NotInGroup(
                        f"Assistant failed to join {chat_id!r} with fresh invite link: {retry_exc}"
                    ) from retry_exc
        raise NotInGroup(f"Assistant failed to join {chat_id!r}: {exc}") from exc


@dataclass
class DiscoveredCall:
    """An active voice chat or channel live stream plus useful state."""

    input_call: Any
    chat_id: int | str
    peer: Any
    participants_count: int = 0
    is_scheduled: bool = False
    is_rtmp: bool = False
    is_channel: bool = False
    title: str | None = None

    def __str__(self) -> str:
        return f"<GroupCall chat={self.chat_id} participants={self.participants_count}>"


async def resolve_join_as_peer(
    client: Client, target_peer: Any, join_as: Any, *, library: Any = None,
) -> Any:
    """Resolve ``join_as`` into a Telegram ``InputPeer`` for group or channel calls.

    Accepts ``None``/``"self"``, ``"channel"`` (join as the channel itself when
    ``target_peer`` is a channel), an ``@username`` / numeric ID, or a raw ``InputPeer``.
    """
    pyrogram = library or import_pyrogram_family(client)
    raw = pyrogram.raw
    if join_as is None or join_as == "self":
        return raw.types.InputPeerSelf()
    if join_as == "channel":
        if isinstance(target_peer, raw.types.InputPeerChannel):
            return target_peer
        return raw.types.InputPeerSelf()
    if isinstance(join_as, (str, int)):
        return await client.resolve_peer(join_as)
    return join_as


def _to_bot_api_channel_id(raw_id: int) -> int:
    """Convert an MTProto bare channel ID to a full ``-100...`` chat ID."""
    return raw_id if raw_id < 0 else -1_000_000_000_000 - raw_id


async def _get_linked_chat_id(helper: Any, chat_id: int | str) -> int | None:
    get_chat = getattr(helper, "get_chat", None)
    if callable(get_chat):
        with contextlib.suppress(Exception):
            chat = await get_chat(chat_id)
            linked = getattr(chat, "linked_chat", None)
            linked_id = getattr(linked, "id", None) or getattr(chat, "linked_chat_id", None)
            if linked_id is not None:
                return int(linked_id)
    return None


async def resolve_linked_chat(
    client: Client, chat_id: int | str, *, bot: Any = None, library: Any = None,
) -> int:
    """Resolve the linked channel (or linked discussion group) ID for ``chat_id``.

    For a supergroup with a linked channel, returns the channel's ``-100...`` chat ID so
    commands like ``/chplay`` in a group can immediately play in its linked channel.
    Falls back to ``bot.get_chat(chat_id)`` when ``assistant`` has not joined the group yet.

    :raises NotInGroup: ``chat_id`` cannot be resolved by this client or bot.
    :raises GroupCallNotFound: ``chat_id`` has no linked channel or discussion group.
    """
    for helper in (bot_api_client(bot), client):
        if (linked_id := await _get_linked_chat_id(helper, chat_id)) is not None:
            return linked_id

    pyrogram = library or import_pyrogram_family(client)
    raw, errors = pyrogram.raw, pyrogram.errors
    try:
        peer = await client.resolve_peer(chat_id)
    except errors.RPCError as exc:
        raise NotInGroup(
            f"Could not resolve chat {chat_id!r}. Telegram said: {exc}"
        ) from exc

    if isinstance(peer, raw.types.InputPeerChannel):
        try:
            full = await client.invoke(
                raw.functions.channels.GetFullChannel(
                    channel=raw.types.InputChannel(
                        channel_id=peer.channel_id, access_hash=peer.access_hash
                    )
                )
            )
            linked_id = getattr(getattr(full, "full_chat", None), "linked_chat_id", None)
            if linked_id:
                return _to_bot_api_channel_id(int(linked_id))
        except errors.RPCError as exc:
            raise TelegramCallError(
                f"Fetching linked chat for {chat_id!r} failed", rpc_error=exc
            ) from exc

    raise GroupCallNotFound(
        f"Chat {chat_id!r} has no linked channel or discussion group."
    )


async def discover_group_call(
    client: Client,
    chat_id: int | str,
    *,
    auto_start: bool = False,
    start_scheduled: bool = False,
    title: str | None = None,
    enrich: bool = True,
    force_refresh: bool = False,
    library: Any = None,
) -> DiscoveredCall:
    """Resolve ``chat_id`` (group, supergroup, or channel) and return its active :class:`DiscoveredCall`.

    When ``auto_start=True`` and no call is active, creates one via ``phone.CreateGroupCall``.
    When ``start_scheduled=True`` and the call is scheduled, starts it via ``phone.StartScheduledGroupCall``.

    :raises NotInGroup: the session cannot resolve/access the chat.
    :raises GroupCallNotFound: the chat has no active voice chat.
    """
    call_cache = _client_call_cache(client)
    if not force_refresh and not start_scheduled and not enrich and call_cache is not None:
        cached = call_cache.get(chat_id)
        if cached is not None:
            return cached
    pyrogram = library or import_pyrogram_family(client)
    raw, errors = pyrogram.raw, pyrogram.errors

    try:
        peer = await client.resolve_peer(chat_id)
    except errors.RPCError as exc:
        raise NotInGroup(
            f"Could not resolve chat {chat_id!r}. The assistant account must be a member "
            f"of the chat (and have seen it at least once). Telegram said: {exc}"
        ) from exc

    async def _fetch_full() -> Any:
        try:
            if isinstance(peer, raw.types.InputPeerChannel):
                return await client.invoke(
                    raw.functions.channels.GetFullChannel(
                        channel=raw.types.InputChannel(
                            channel_id=peer.channel_id, access_hash=peer.access_hash
                        )
                    )
                )
            if isinstance(peer, raw.types.InputPeerChat):
                return await client.invoke(
                    raw.functions.messages.GetFullChat(chat_id=peer.chat_id)
                )
            raise NotInGroup(
                f"{chat_id!r} resolves to {type(peer).__name__}; group voice chats & live streams "
                "only exist in groups, supergroups and channels."
            )
        except errors.RPCError as exc:
            raise TelegramCallError(
                f"Fetching full chat for {chat_id!r} failed", rpc_error=exc
            ) from exc

    full = await _fetch_full()
    input_call = getattr(full.full_chat, "call", None)

    if input_call is None and auto_start:
        try:
            updates = await client.invoke(
                raw.functions.phone.CreateGroupCall(
                    peer=peer,
                    random_id=random.randint(1, 2**31 - 1),
                    title=title,
                )
            )
            for upd in getattr(updates, "updates", []) or []:
                call_obj = getattr(upd, "call", None)
                if call_obj is not None and hasattr(call_obj, "id") and hasattr(call_obj, "access_hash"):
                    input_call = raw.types.InputGroupCall(
                        id=call_obj.id, access_hash=call_obj.access_hash
                    )
                    break
            if input_call is None:
                full = await _fetch_full()
                input_call = getattr(full.full_chat, "call", None)
        except errors.RPCError as exc:
            raise TelegramCallError(
                f"Creating group call / channel live stream in {chat_id!r} failed",
                rpc_error=exc,
            ) from exc

    if input_call is None:
        raise GroupCallNotFound(
            f"No active voice chat in {chat_id!r}. Start the voice chat first "
            "(or pass auto_start=True)."
        )

    discovered = DiscoveredCall(
        input_call=input_call,
        chat_id=chat_id,
        peer=peer,
        is_channel=isinstance(peer, raw.types.InputPeerChannel),
    )

    # Enrich with live state only when requested (saves a full MTProto RTT on fast joins).
    if enrich or start_scheduled:
        try:
            state = await client.invoke(
                raw.functions.phone.GetGroupCall(call=input_call, limit=1)
            )
            call = state.call
            discovered.participants_count = getattr(call, "participants_count", 0) or 0
            discovered.is_scheduled = getattr(call, "schedule_date", None) is not None
            discovered.is_rtmp = bool(getattr(call, "rtmp_stream", False))
            discovered.title = getattr(call, "title", None)
        except errors.RPCError as exc:
            logger.debug("phone.getGroupCall enrichment failed (non-fatal): %s", exc)

    if discovered.is_scheduled:
        if start_scheduled:
            try:
                await client.invoke(raw.functions.phone.StartScheduledGroupCall(call=input_call))
                discovered.is_scheduled = False
            except errors.RPCError as exc:
                raise TelegramCallError(
                    f"Starting scheduled call in {chat_id!r} failed", rpc_error=exc
                ) from exc
        else:
            raise GroupCallNotFound(
                f"The voice chat in {chat_id!r} is scheduled but has not started yet."
            )
    logger.info("Discovered %s", discovered)
    if call_cache is not None:
        if len(call_cache) >= 512:
            call_cache.clear()
        call_cache[chat_id] = discovered
    return discovered
