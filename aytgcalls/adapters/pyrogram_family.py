"""Adapters for Kurigram, Pyrogram / Pyrofork, and Hydrogram clients."""

from __future__ import annotations

import contextlib
import importlib
from typing import Any

from ..exceptions import AytgcallsError, BotClientNotAllowed, NotInGroup, TelegramCallError
from ..logger import get_logger
from ..telegram.discovery import (
    DiscoveredCall,
    discover_group_call,
    ensure_assistant_in_chat,
    invalidate_discovered_call,
    invalidate_verified_chat,
    resolve_join_as_peer,
    resolve_linked_chat,
)
from ..telegram.signaling import GroupCallSignaling, JoinResult
from ..telegram.updates import GroupCallUpdateRouter
from .base import BaseClientAdapter, UpdateCallback

logger = get_logger("adapters.pyrogram")

__all__ = [
    "KurigramAdapter",
    "PyrogramAdapter",
    "PyroforkAdapter",
    "HydrogramAdapter",
]


class _BasePyrogramAdapter(BaseClientAdapter):
    """Shared implementation for Pyrogram API-compatible clients (Kurigram, Pyrogram, Hydrogram)."""

    package_name: str = "pyrogram"

    def __init__(self, client: Any) -> None:
        super().__init__(client)
        self._signaling: GroupCallSignaling | None = None
        self._router: GroupCallUpdateRouter | None = None

    def _lib(self) -> Any:
        return importlib.import_module(self.package_name)

    def _get_signaling(self) -> GroupCallSignaling:
        if self._signaling is None:
            self._signaling = GroupCallSignaling(self._client, library=self._lib())
        return self._signaling

    async def ensure_started(self) -> None:
        if not getattr(self._client, "is_connected", False):
            start_fn = getattr(self._client, "start", None)
            if callable(start_fn):
                await start_fn()

    async def stop_client(self) -> None:
        if getattr(self._client, "is_connected", False):
            stop_fn = getattr(self._client, "stop", None)
            if callable(stop_fn):
                with contextlib.suppress(Exception):
                    await stop_fn()

    async def ensure_user_session(self) -> Any:
        me = getattr(self._client, "me", None)
        if me is None:
            get_me = getattr(self._client, "get_me", None)
            if not callable(get_me):
                raise AytgcallsError(
                    f"Invalid {self.client_name} client: missing .me and .get_me()."
                )
            me = await get_me()
        if getattr(me, "is_bot", False):
            raise BotClientNotAllowed(f"Session belongs to bot @{getattr(me, 'username', '?')}.")
        return me

    async def resolve_peer(self, chat_id: int | str) -> Any:
        return await self._client.resolve_peer(chat_id)

    async def get_full_chat(self, chat_id: int | str) -> Any:
        lib = self._lib()
        raw, errors = lib.raw, lib.errors
        try:
            peer = await self.resolve_peer(chat_id)
            if isinstance(peer, raw.types.InputPeerChannel):
                return await self._client.invoke(
                    raw.functions.channels.GetFullChannel(
                        channel=raw.types.InputChannel(
                            channel_id=peer.channel_id, access_hash=peer.access_hash
                        )
                    )
                )
            if isinstance(peer, raw.types.InputPeerChat):
                return await self._client.invoke(
                    raw.functions.messages.GetFullChat(chat_id=peer.chat_id)
                )
            raise NotInGroup(f"{chat_id!r} is not a group, supergroup, or channel.")
        except errors.RPCError as exc:
            raise TelegramCallError(f"get_full_chat({chat_id!r}) failed", rpc_error=exc) from exc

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
        return await discover_group_call(
            self._client,
            chat_id,
            auto_start=auto_start,
            start_scheduled=start_scheduled,
            title=title,
            enrich=enrich,
            force_refresh=force_refresh,
            library=self._lib(),
        )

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
        return await self._get_signaling().join(
            call,
            params_json=params_json,
            join_as=join_as,
            muted=muted,
            video_stopped=video_stopped,
            invite_hash=invite_hash,
        )

    async def leave_group_call(self, call: Any, source: int) -> Any:
        return await self._get_signaling().leave(call, source)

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
        return await self._get_signaling().edit_participant(
            call,
            participant=participant,
            muted=muted,
            volume=volume,
            raise_hand=raise_hand,
            video_stopped=video_stopped,
            video_paused=video_paused,
            presentation_paused=presentation_paused,
        )

    async def check_group_call(self, call: Any, sources: list[int]) -> list[int]:
        return await self._get_signaling().check(call, sources)

    async def get_participants(self, call: Any, *, limit: int = 100) -> list[dict[str, Any]]:
        return await self._get_signaling().get_participants(call, limit=limit)

    async def get_join_as_peers(self, peer: Any) -> Any:
        return await self._get_signaling().get_join_as_peers(peer)

    async def resolve_join_as_peer(self, target_peer: Any, join_as: Any) -> Any:
        return await resolve_join_as_peer(self._client, target_peer, join_as, library=self._lib())

    async def resolve_linked_chat(self, chat_id: int | str, *, bot: Any = None) -> int:
        return await resolve_linked_chat(self._client, chat_id, bot=bot)

    async def ensure_assistant_in_chat(
        self, chat_id: int | str, *, bot: Any = None, force_check: bool = False
    ) -> bool:
        return await ensure_assistant_in_chat(
            self._client, chat_id, bot=bot, force_check=force_check
        )

    async def set_title(self, call: Any, title: str) -> Any:
        return await self._get_signaling().set_title(call, title)

    async def send_call_message(
        self,
        call: Any,
        text: str,
        *,
        send_as: Any = None,
        allow_paid_stars: int | None = None,
    ) -> Any:
        return await self._get_signaling().send_message(
            call, text, send_as=send_as, allow_paid_stars=allow_paid_stars
        )

    async def export_invite(self, call: Any, *, can_self_unmute: bool = False) -> str:
        return await self._get_signaling().export_invite(call, can_self_unmute=can_self_unmute)

    async def toggle_recording(
        self,
        call: Any,
        *,
        start: bool = True,
        video: bool = False,
        title: str | None = None,
        video_portrait: bool | None = None,
    ) -> Any:
        return await self._get_signaling().toggle_recording(
            call, start=start, video=video, title=title, video_portrait=video_portrait
        )

    async def toggle_settings(
        self,
        call: Any,
        *,
        join_muted: bool | None = None,
        messages_enabled: bool | None = None,
        reset_invite_hash: bool | None = None,
    ) -> Any:
        return await self._get_signaling().toggle_settings(
            call,
            join_muted=join_muted,
            messages_enabled=messages_enabled,
            reset_invite_hash=reset_invite_hash,
        )

    async def discard_group_call(self, call: Any) -> Any:
        return await self._get_signaling().discard(call)

    def subscribe_updates(self, call_id: int | None, handler: UpdateCallback) -> None:
        self._router = GroupCallUpdateRouter.for_client(self._client, library=self._lib())
        self._router.subscribe(call_id, handler)

    def unsubscribe_updates(self, call_id: int | None, handler: UpdateCallback) -> None:
        if self._router is not None:
            self._router.unsubscribe(call_id, handler)

    def invalidate_cache(self, chat_id: int | str | None = None) -> None:
        invalidate_discovered_call(self._client, chat_id)
        if chat_id is not None:
            invalidate_verified_chat(self._client, chat_id)


class KurigramAdapter(_BasePyrogramAdapter):
    """Concrete adapter for Kurigram (``kurigram``, imported as ``pyrogram``)."""

    client_name = "kurigram"
    package_name = "pyrogram"


class PyrogramAdapter(_BasePyrogramAdapter):
    """Concrete adapter for vanilla Pyrogram clients."""

    client_name = "pyrogram"
    package_name = "pyrogram"


class PyroforkAdapter(PyrogramAdapter):
    """Concrete adapter for the Pyrofork distribution of ``pyrogram``."""

    client_name = "pyrofork"


class HydrogramAdapter(_BasePyrogramAdapter):
    """Concrete adapter for Hydrogram clients."""

    client_name = "hydrogram"
    package_name = "hydrogram"
