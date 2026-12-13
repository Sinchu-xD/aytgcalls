"""Multi-client MTProto adapters (Kurigram, Pyrogram, Hydrogram, Telethon)."""

from .base import BaseClientAdapter, UpdateCallback
from .pyrogram_family import HydrogramAdapter, KurigramAdapter, PyroforkAdapter, PyrogramAdapter
from .registry import detect_adapter
from .telethon import TelethonAdapter

__all__ = [
    "BaseClientAdapter",
    "UpdateCallback",
    "KurigramAdapter",
    "PyrogramAdapter",
    "PyroforkAdapter",
    "HydrogramAdapter",
    "TelethonAdapter",
    "detect_adapter",
]
