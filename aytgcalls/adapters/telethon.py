"""Concrete MTProto adapter for Telethon (``telethon.TelegramClient``)."""

from __future__ import annotations

import contextlib
import random
from typing import Any

from ..exceptions import (
    AytgcallsError,
    BotClientNotAllowed,
    GroupCallNotFound,
    NotInGroup,
    TelegramCallError,
    TransportError,
)
from ..logger import get_logger
from ..telegram.discovery import (
    DiscoveredCall,
    _export_invite_link,
    _get_linked_chat_id,
    _to_bot_api_channel_id,
    bot_api_client,
)
from ..telegram.signaling import JoinResult
from ..telegram.updates import CallUpdateEvent, update_handlers
from .base import BaseClientAdapter, UpdateCallback

logger = get_logger("adapters.telethon")

__all__ = ["TelethonAdapter"]


class TelethonAdapter(BaseClientAdapter):
    """Translates aytgcalls MTProto operations to a ``telethon.TelegramClient``."""

    client_name = "telethon"

    def __init__(self, client: Any) -> None:
        super().__init__(client)
        self._subscribers: dict[int, list[UpdateCallback]] = {}
        self._wildcard: list[UpdateCallback] = []
        self._raw_callback: Any = None
        self._me: Any = None

    @staticmethod
    def _tl() -> tuple[Any, Any, Any, Any]:
        try:
            from telethon import errors, events
            from telethon.tl import functions, types
        except ImportError as exc:
            raise AytgcallsError(
                "telethon is not installed. Run: pip install telethon"
            ) from exc
        return functions, types, errors, events

    async def _invoke(self, request: Any, *, what: str) -> Any:
        _, _, errors, _ = self._tl()
        try:
            return await self._client(request)
        except errors.RPCError as exc:
            raise TelegramCallError(f"{what} failed", rpc_error=exc) from exc

    async def ensure_started(self) -> None:
        is_conn = getattr(self._client, "is_connected", None)
        connected = is_conn() if callable(is_conn) else bool(is_conn)
        if not connected:
            await self._client.connect()
            is_auth = getattr(self._client, "is_user_authorized", None)
            if callable(is_auth) and not await is_auth():
                raise AytgcallsError("Telethon client is not authorized; call client.start() first.")

    async def stop_client(self) -> None:
        disconnect = getattr(self._client, "disconnect", None)
        if callable(disconnect):
            with contextlib.suppress(Exception):
                await disconnect()

    async def ensure_user_session(self) -> Any:
        me = self._me
        if me is None:
            me = await self._client.get_me()
            self._me = me
        if getattr(me, "bot", False) or getattr(me, "is_bot", False):
            raise BotClientNotAllowed(f"Telethon session belongs to bot @{getattr(me, 'username', '?')}.")
        return me

    async def resolve_peer(self, chat_id: int | str) -> Any:
        try:
            return await self._client.get_input_entity(chat_id)
        except Exception as exc:
            raise NotInGroup(
                f"Telethon could not resolve chat {chat_id!r}: {exc}"
            ) from exc

    async def get_full_chat(self, chat_id: int | str) -> Any:
        functions, types, _, _ = self._tl()
        peer = await self.resolve_peer(chat_id)
        if isinstance(peer, types.InputPeerChannel):
            return await self._invoke(
                functions.channels.GetFullChannelRequest(
                    channel=types.InputChannel(peer.channel_id, peer.access_hash)
                ),
                what="channels.GetFullChannelRequest",
            )
        if isinstance(peer, types.InputPeerChat):
            return await self._invoke(
                functions.messages.GetFullChatRequest(chat_id=peer.chat_id),
                what="messages.GetFullChatRequest",
            )
        raise NotInGroup(f"{chat_id!r} resolves to {type(peer).__name__}; expected group/channel.")

    async def discover_call(
        self,
        chat_id: int | str,
        *,
        auto_start: bool = False,
        start_scheduled: bool = False,
        title: str | None = None,
        enrich: bool = True,
        force_refresh: bool = False,
    ) -> DiscoveredCall:
        functions, types, _, _ = self._tl()
        peer = await self.resolve_peer(chat_id)
        full = await self.get_full_chat(chat_id)
        input_call = getattr(getattr(full, "full_chat", None), "call", None)

        if input_call is None and auto_start:
            updates = await self._invoke(
                functions.phone.CreateGroupCallRequest(
                    peer=peer,
                    random_id=random.randint(1, 2**31 - 1),
                    title=title,
                ),
                what="phone.CreateGroupCallRequest",
            )
            for upd in getattr(updates, "updates", []) or []:
                call_obj = getattr(upd, "call", None)
                if call_obj is not None and hasattr(call_obj, "id") and hasattr(call_obj, "access_hash"):
                    input_call = types.InputGroupCall(id=call_obj.id, access_hash=call_obj.access_hash)
                    break
            if input_call is None:
                full = await self.get_full_chat(chat_id)
                input_call = getattr(getattr(full, "full_chat", None), "call", None)

        if input_call is None:
            raise GroupCallNotFound(
                f"No active voice chat in {chat_id!r} (or pass auto_start=True)."
            )

        discovered = DiscoveredCall(
            input_call=input_call,
            chat_id=chat_id,
            peer=peer,
            is_channel=isinstance(peer, types.InputPeerChannel),
        )
        if enrich or start_scheduled:
            with contextlib.suppress(Exception):
                state = await self._invoke(
                    functions.phone.GetGroupCallRequest(call=input_call, limit=1),
                    what="phone.GetGroupCallRequest",
                )
                call_obj = getattr(state, "call", None)
                if call_obj is not None:
                    discovered.participants_count = getattr(call_obj, "participants_count", 0) or 0
                    discovered.is_scheduled = getattr(call_obj, "schedule_date", None) is not None
                    discovered.is_rtmp = bool(getattr(call_obj, "rtmp_stream", False))
                    discovered.title = getattr(call_obj, "title", None)

        if discovered.is_scheduled:
            if start_scheduled:
                await self._invoke(
                    functions.phone.StartScheduledGroupCallRequest(call=input_call),
                    what="phone.StartScheduledGroupCallRequest",
                )
                discovered.is_scheduled = False
            else:
                raise GroupCallNotFound(f"Voice chat in {chat_id!r} is scheduled, not started.")
        return discovered

    async def join_group_call(
        self,
        call: Any,
        *,
        params_json: str,
        join_as: Any = None,
        muted: bool = False,
        video_stopped: bool = True,
        invite_hash: str | None = None,
    ) -> JoinResult:
        functions, types, _, _ = self._tl()
        if join_as is None:
            join_as = types.InputPeerSelf()
        updates = await self._invoke(
            functions.phone.JoinGroupCallRequest(
                call=call,
                join_as=join_as,
                params=types.DataJSON(data=params_json),
                muted=muted,
                video_stopped=video_stopped,
                invite_hash=invite_hash,
            ),
            what="phone.JoinGroupCallRequest",
        )
        conn_params: str | None = None
        for upd in getattr(updates, "updates", []) or []:
            if isinstance(upd, types.UpdateGroupCallConnection) and not getattr(
                upd, "presentation", False
            ):
                conn_params = upd.params.data
                break
        if conn_params is None:
            params_obj = getattr(updates, "params", None)
            if params_obj is not None and hasattr(params_obj, "data"):
                conn_params = params_obj.data
        if conn_params is None:
            raise TransportError(
                "phone.JoinGroupCallRequest succeeded without UpdateGroupCallConnection params"
            )
        return JoinResult(params=conn_params, updates=updates)

    async def leave_group_call(self, call: Any, source: int) -> Any:
        functions, _, _, _ = self._tl()
        return await self._invoke(
            functions.phone.LeaveGroupCallRequest(call=call, source=int(source)),
            what="phone.LeaveGroupCallRequest",
        )

    async def edit_group_call_participant(
        self,
        call: Any,
        *,
        participant: Any = None,
        muted: bool | None = None,
        volume: int | None = None,
        raise_hand: bool | None = None,
        video_stopped: bool | None = None,
        video_paused: bool | None = None,
        presentation_paused: bool | None = None,
    ) -> Any:
        functions, types, _, _ = self._tl()
        if participant is None:
            participant = types.InputPeerSelf()
        if volume is not None:
            volume = max(0, min(20_000, int(volume)))
        kwargs: dict[str, Any] = {
            "call": call,
            "participant": participant,
            "muted": muted,
            "volume": volume,
            "raise_hand": raise_hand,
            "video_stopped": video_stopped,
            "video_paused": video_paused,
            "presentation_paused": presentation_paused,
        }
        return await self._invoke(
            functions.phone.EditGroupCallParticipantRequest(**kwargs),
            what="phone.EditGroupCallParticipantRequest",
        )

    async def check_group_call(self, call: Any, sources: list[int]) -> list[int]:
        functions, _, _, _ = self._tl()
        res = await self._invoke(
            functions.phone.CheckGroupCallRequest(call=call, sources=list(sources)),
            what="phone.CheckGroupCallRequest",
        )
        if isinstance(res, list):
            return [int(x) for x in res]
        return [int(x) for x in getattr(res, "sources", []) or []]

    async def get_participants(self, call: Any, *, limit: int = 100) -> list[dict[str, Any]]:
        functions, _, _, _ = self._tl()
        result = await self._invoke(
            functions.phone.GetGroupCallRequest(call=call, limit=limit),
            what="phone.GetGroupCallRequest",
        )
        out: list[dict[str, Any]] = []
        for p in getattr(result, "participants", []) or []:
            peer = getattr(p, "peer", None)
            uid = getattr(peer, "user_id", None)
            cid = getattr(peer, "channel_id", None)
            gid = getattr(peer, "chat_id", None)
            if uid is not None:
                pid, ptype = int(uid), "user"
            elif cid is not None:
                pid, ptype = int(cid), "channel"
            elif gid is not None:
                pid, ptype = int(gid), "chat"
            else:
                continue
            out.append(
                {
                    "user_id": pid,
                    "peer_id": pid,
                    "peer_type": ptype,
                    "muted": bool(getattr(p, "muted", False)),
                    "can_self_unmute": bool(getattr(p, "can_self_unmute", True)),
                    "is_speaking": bool(getattr(p, "is_speaking", False)),
                    "raise_hand": bool(getattr(p, "raise_hand", False)),
                    "volume": int(getattr(p, "volume", None) or 0),
                    "video": getattr(p, "video", None) is not None,
                }
            )
        return out

    async def get_join_as_peers(self, peer: Any) -> Any:
        functions, _, _, _ = self._tl()
        return await self._invoke(
            functions.phone.GetGroupCallJoinAsRequest(peer=peer),
            what="phone.GetGroupCallJoinAsRequest",
        )

    async def resolve_join_as_peer(self, target_peer: Any, join_as: Any) -> Any:
        _, types, _, _ = self._tl()
        if join_as is None or join_as == "self":
            return types.InputPeerSelf()
        if join_as == "channel":
            return target_peer if isinstance(target_peer, types.InputPeerChannel) else types.InputPeerSelf()
        if isinstance(join_as, (str, int)):
            return await self.resolve_peer(join_as)
        return join_as

    async def resolve_linked_chat(self, chat_id: int | str, *, bot: Any = None) -> int:
        helper_id = await _get_linked_chat_id(bot_api_client(bot), chat_id)
        if helper_id is not None:
            return helper_id
        full = await self.get_full_chat(chat_id)
        linked_id = getattr(getattr(full, "full_chat", None), "linked_chat_id", None)
        if not linked_id:
            raise GroupCallNotFound(f"Chat {chat_id!r} has no linked channel or discussion group.")
        return _to_bot_api_channel_id(int(linked_id))

    async def ensure_assistant_in_chat(
        self, chat_id: int | str, *, bot: Any = None, force_check: bool = False
    ) -> bool:
        functions, _, errors, _ = self._tl()
        bot = bot_api_client(bot)
        chat = None
        username = chat_id if isinstance(chat_id, str) and not chat_id.lstrip("-").isdigit() else None
        if username is None and callable(getattr(bot, "get_chat", None)):
            with contextlib.suppress(Exception):
                chat = await bot.get_chat(chat_id)
                username = getattr(chat, "username", None)
        if username:
            with contextlib.suppress(Exception):
                entity = await self._client.get_input_entity(username)
                await self._client(functions.channels.JoinChannelRequest(channel=entity))
                return True
        if bot is not None and (link := await _export_invite_link(bot, chat_id, chat)):
            invite_hash = link.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1].lstrip("+")
            try:
                await self._client(functions.messages.ImportChatInviteRequest(hash=invite_hash))
                return True
            except errors.UserAlreadyParticipantError:
                return True
            except errors.InviteRequestSentError:
                approve = getattr(bot, "approve_chat_join_request", None)
                if callable(approve):
                    me = await self.ensure_user_session()
                    await approve(chat_id, me.id)
                    return True
            except errors.RPCError:
                logger.debug("Telethon assistant could not join %r", chat_id, exc_info=True)
        return False

    async def set_title(self, call: Any, title: str) -> Any:
        functions, _, _, _ = self._tl()
        return await self._invoke(
            functions.phone.EditGroupCallTitleRequest(call=call, title=title),
            what="phone.EditGroupCallTitleRequest",
        )

    async def send_call_message(
        self,
        call: Any,
        text: str,
        *,
        send_as: Any = None,
        allow_paid_stars: int | None = None,
    ) -> Any:
        functions, types, _, _ = self._tl()
        req_cls = getattr(functions.phone, "SendGroupCallMessageRequest", None)
        if req_cls is None:
            raise TransportError("SendGroupCallMessageRequest unavailable in this Telethon build")
        kwargs: dict[str, Any] = {
            "call": call,
            "random_id": random.randint(1, 2**63 - 1),
            "message": types.TextWithEntities(text=text, entities=[]),
        }
        if send_as is not None:
            kwargs["send_as"] = send_as
        if allow_paid_stars is not None:
            kwargs["allow_paid_stars"] = allow_paid_stars
        return await self._invoke(req_cls(**kwargs), what="phone.SendGroupCallMessageRequest")

    async def export_invite(self, call: Any, *, can_self_unmute: bool = False) -> str:
        functions, _, _, _ = self._tl()
        res = await self._invoke(
            functions.phone.ExportGroupCallInviteRequest(
                call=call, can_self_unmute=can_self_unmute
            ),
            what="phone.ExportGroupCallInviteRequest",
        )
        return str(getattr(res, "link", res))

    async def toggle_recording(
        self,
        call: Any,
        *,
        start: bool = True,
        video: bool = False,
        title: str | None = None,
        video_portrait: bool | None = None,
    ) -> Any:
        functions, _, _, _ = self._tl()
        return await self._invoke(
            functions.phone.ToggleGroupCallRecordRequest(
                call=call,
                start=start,
                video=video,
                title=title,
                video_portrait=video_portrait,
            ),
            what="phone.ToggleGroupCallRecordRequest",
        )

    async def toggle_settings(
        self,
        call: Any,
        *,
        join_muted: bool | None = None,
        messages_enabled: bool | None = None,
        reset_invite_hash: bool | None = None,
    ) -> Any:
        functions, _, _, _ = self._tl()
        return await self._invoke(
            functions.phone.ToggleGroupCallSettingsRequest(
                call=call,
                join_muted=join_muted,
                messages_enabled=messages_enabled,
                reset_invite_hash=reset_invite_hash,
            ),
            what="phone.ToggleGroupCallSettingsRequest",
        )

    async def discard_group_call(self, call: Any) -> Any:
        functions, _, _, _ = self._tl()
        return await self._invoke(
            functions.phone.DiscardGroupCallRequest(call=call),
            what="phone.DiscardGroupCallRequest",
        )

    def subscribe_updates(self, call_id: int | None, handler: UpdateCallback) -> None:
        if call_id is None:
            self._wildcard.append(handler)
        else:
            self._subscribers.setdefault(call_id, []).append(handler)
        if self._raw_callback is None:
            _, types, _, events = self._tl()

            async def _on_raw(update: Any) -> None:
                event = self._classify_telethon_update(update, types)
                if event is None:
                    return
                for cb in update_handlers(event, self._subscribers, self._wildcard):
                    with contextlib.suppress(Exception):
                        await cb(event)

            self._raw_callback = _on_raw
            self._client.add_event_handler(_on_raw, events.Raw())

    def unsubscribe_updates(self, call_id: int | None, handler: UpdateCallback) -> None:
        bucket = self._wildcard if call_id is None else self._subscribers.get(call_id, [])
        if handler in bucket:
            bucket.remove(handler)
        if call_id is not None and not self._subscribers.get(call_id):
            self._subscribers.pop(call_id, None)
        if not self._subscribers and not self._wildcard and self._raw_callback is not None:
            _, _, _, events = self._tl()
            with contextlib.suppress(Exception):
                self._client.remove_event_handler(self._raw_callback, events.Raw())
            self._raw_callback = None

    def invalidate_cache(self, chat_id: int | str | None = None) -> None:
        return None

    @staticmethod
    def _classify_telethon_update(update: Any, types: Any) -> CallUpdateEvent | None:
        if isinstance(update, types.UpdateGroupCallConnection):
            if getattr(update, "presentation", False):
                return None
            return CallUpdateEvent("connection", None, update, params=update.params.data)
        if isinstance(update, types.UpdateGroupCallParticipants):
            call = getattr(update, "call", None)
            return CallUpdateEvent(
                "participants",
                getattr(call, "id", None),
                update,
                participants=list(getattr(update, "participants", []) or []),
            )
        if isinstance(update, types.UpdateGroupCall):
            call = getattr(update, "call", None)
            call_id = getattr(call, "id", None)
            discarded_cls = getattr(types, "GroupCallDiscarded", None)
            if discarded_cls is not None and isinstance(call, discarded_cls):
                return CallUpdateEvent("discarded", call_id, update, call=call)
            return CallUpdateEvent("state", call_id, update, call=call)
        return None
