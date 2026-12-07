"""Find the active group call for a chat.

``full_chat.call`` is the ``InputGroupCall`` (id + access_hash) that every ``phone.*``
method needs. It is ``None`` when no voice chat is running.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..exceptions import GroupCallNotFound, NotInGroup, TelegramCallError
from ..logger import get_logger
from .client import import_pyrogram

if TYPE_CHECKING:
    from pyrogram import Client

logger = get_logger("telegram.discovery")

__all__ = [
    "DiscoveredCall",
    "discover_group_call",
    "resolve_join_as_peer",
    "resolve_linked_chat",
]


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


async def resolve_join_as_peer(client: Client, target_peer: Any, join_as: Any) -> Any:
    """Resolve ``join_as`` into a Telegram ``InputPeer`` for group or channel calls.

    Accepts ``None``/``"self"``, ``"channel"`` (join as the channel itself when
    ``target_peer`` is a channel), an ``@username`` / numeric ID, or a raw ``InputPeer``.
    """
    pyrogram = import_pyrogram()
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
    return raw_id if raw_id < 0 else int(f"-100{raw_id}")


async def resolve_linked_chat(client: Client, chat_id: int | str) -> int:
    """Resolve the linked channel (or linked discussion group) ID for ``chat_id``.

    For a supergroup with a linked channel, returns the channel's ``-100...`` chat ID so
    commands like ``/chplay`` in a group can immediately play in its linked channel.

    :raises NotInGroup: ``chat_id`` cannot be resolved by this client.
    :raises GroupCallNotFound: ``chat_id`` has no linked channel or discussion group.
    """
    pyrogram = import_pyrogram()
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

    get_chat = getattr(client, "get_chat", None)
    if callable(get_chat):
        try:
            chat = await get_chat(chat_id)
            linked = getattr(chat, "linked_chat", None)
            linked_obj_id = getattr(linked, "id", None)
            if linked_obj_id is not None:
                return int(linked_obj_id)
        except Exception:
            pass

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
) -> DiscoveredCall:
    """Resolve ``chat_id`` (group, supergroup, or channel) and return its active :class:`DiscoveredCall`.

    When ``auto_start=True`` and no call is active, creates one via ``phone.CreateGroupCall``.
    When ``start_scheduled=True`` and the call is scheduled, starts it via ``phone.StartScheduledGroupCall``.

    :raises NotInGroup: the session cannot resolve/access the chat.
    :raises GroupCallNotFound: the chat has no active voice chat.
    """
    pyrogram = import_pyrogram()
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

    # Enrich with live state; failure here is non-fatal.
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
    return discovered
