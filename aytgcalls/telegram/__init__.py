"""Kurigram (MTProto) layer: discovery, raw phone.* signaling, update routing."""

from .client import build_user_client, ensure_user_session, import_pyrogram
from .discovery import (
    DiscoveredCall,
    discover_group_call,
    ensure_assistant_in_chat,
    resolve_join_as_peer,
    resolve_linked_chat,
)
from .signaling import GroupCallSignaling, JoinResult
from .updates import CallUpdateEvent, GroupCallUpdateRouter

__all__ = [
    "build_user_client",
    "ensure_user_session",
    "import_pyrogram",
    "DiscoveredCall",
    "discover_group_call",
    "ensure_assistant_in_chat",
    "resolve_join_as_peer",
    "resolve_linked_chat",
    "GroupCallSignaling",
    "JoinResult",
    "CallUpdateEvent",
    "GroupCallUpdateRouter",
]
