"""Abstract MTProto client adapter contract for aytgcalls."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..telegram.discovery import DiscoveredCall
    from ..telegram.signaling import JoinResult
    from ..telegram.updates import CallUpdateEvent

UpdateCallback = Callable[["CallUpdateEvent"], Awaitable[None]]

__all__ = ["BaseClientAdapter", "UpdateCallback"]


class BaseClientAdapter(ABC):
    """Isolates raw Telegram MTProto RPCs, peer resolution, and updates behind one interface.

    Concrete adapters wrap **Kurigram**, **Pyrogram**, **Hydrogram**, **Telethon**, or
    custom mock clients for unit testing.
    """

    client_name: str = "unknown"

    def __init__(self, client: Any) -> None:
        self._client = client

    @property
    def raw_client(self) -> Any:
        """Underlying MTProto client object."""
        return self._client

    @abstractmethod
    async def ensure_started(self) -> None:
        """Start/connect the client if it is not yet connected."""

    @abstractmethod
    async def stop_client(self) -> None:
        """Gracefully disconnect the underlying client."""

    @abstractmethod
    async def ensure_user_session(self) -> Any:
        """Verify this client represents a non-bot user account and return ``me``."""

    @abstractmethod
    async def resolve_peer(self, chat_id: int | str) -> Any:
        """Resolve ``chat_id`` to a raw Telegram InputPeer."""

    @abstractmethod
    async def get_full_chat(self, chat_id: int | str) -> Any:
        """Invoke ``channels.GetFullChannel`` or ``messages.GetFullChat``."""

    @abstractmethod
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
        """Discover (or optionally create/start) the active group call in ``chat_id``."""

    @abstractmethod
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
        """Invoke ``phone.JoinGroupCall`` and extract the SFU transport JSON."""

    @abstractmethod
    async def leave_group_call(self, call: Any, source: int) -> Any:
        """Invoke ``phone.LeaveGroupCall``."""

    @abstractmethod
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
        """Invoke ``phone.EditGroupCallParticipant``."""

    @abstractmethod
    async def check_group_call(self, call: Any, sources: list[int]) -> list[int]:
        """Invoke ``phone.CheckGroupCall`` keepalive."""

    @abstractmethod
    async def get_participants(self, call: Any, *, limit: int = 100) -> list[dict[str, Any]]:
        """List active call participants as normalized dicts."""

    @abstractmethod
    async def get_join_as_peers(self, peer: Any) -> Any:
        """Invoke ``phone.GetGroupCallJoinAs``."""

    @abstractmethod
    async def resolve_join_as_peer(self, target_peer: Any, join_as: Any) -> Any:
        """Resolve ``join_as`` alias/ID/username into an InputPeer."""

    @abstractmethod
    async def resolve_linked_chat(self, chat_id: int | str, *, bot: Any = None) -> int:
        """Resolve linked channel or discussion group chat ID."""

    @abstractmethod
    async def ensure_assistant_in_chat(
        self, chat_id: int | str, *, bot: Any = None, force_check: bool = False
    ) -> bool:
        """Ensure assistant account is a member of ``chat_id``, auto-joining if needed."""

    @abstractmethod
    async def set_title(self, call: Any, title: str) -> Any:
        """Update the voice chat / channel live stream title."""

    @abstractmethod
    async def send_call_message(
        self,
        call: Any,
        text: str,
        *,
        send_as: Any = None,
        allow_paid_stars: int | None = None,
    ) -> Any:
        """Send a live chat message inside the call."""

    @abstractmethod
    async def export_invite(self, call: Any, *, can_self_unmute: bool = False) -> str:
        """Export an invite link for the active call."""

    @abstractmethod
    async def toggle_recording(
        self,
        call: Any,
        *,
        start: bool = True,
        video: bool = False,
        title: str | None = None,
        video_portrait: bool | None = None,
    ) -> Any:
        """Start or stop server-side recording."""

    @abstractmethod
    async def toggle_settings(
        self,
        call: Any,
        *,
        join_muted: bool | None = None,
        messages_enabled: bool | None = None,
        reset_invite_hash: bool | None = None,
    ) -> Any:
        """Toggle group call settings."""

    @abstractmethod
    async def discard_group_call(self, call: Any) -> Any:
        """End the group call for all participants."""

    @abstractmethod
    def subscribe_updates(self, call_id: int | None, handler: UpdateCallback) -> None:
        """Subscribe a listener for normalized ``CallUpdateEvent`` instances."""

    @abstractmethod
    def unsubscribe_updates(self, call_id: int | None, handler: UpdateCallback) -> None:
        """Unsubscribe a previously registered listener."""

    @abstractmethod
    def invalidate_cache(self, chat_id: int | str | None = None) -> None:
        """Clear any per-client discovery/membership cache."""
