"""Auto-detection registry for MTProto clients."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from typing import Any

from ..exceptions import BotClientNotAllowed
from .base import BaseClientAdapter
from .pyrogram_family import HydrogramAdapter, KurigramAdapter, PyroforkAdapter, PyrogramAdapter
from .telethon import TelethonAdapter

__all__ = ["detect_adapter"]


def detect_adapter(client: Any) -> BaseClientAdapter:
    """Wrap ``client`` in the matching :class:`BaseClientAdapter` implementation.

    Supports:
    - an existing :class:`BaseClientAdapter` instance (returned untouched)
    - **Telethon** (``telethon.TelegramClient``)
    - **Hydrogram** (``hydrogram.Client``)
    - **Kurigram** (``pyrogram.Client`` with Layer 234 ``kurigram`` extensions)
    - **Pyrogram / Pyrofork** (``pyrogram.Client``)
    - Mock / duck-typed clients (``FakeClient`` in tests) via ``KurigramAdapter``.
    """
    if isinstance(client, BaseClientAdapter):
        return client

    modules = {cls.__module__.split(".")[0].lower() for cls in type(client).__mro__}

    if "telegram" in modules:
        raise BotClientNotAllowed(
            "Pass python-telegram-bot as bot= alongside an MTProto user client."
        )
    if "telethon" in modules or (
        hasattr(client, "get_input_entity")
        and hasattr(client, "add_event_handler")
        and not hasattr(client, "add_handler")
    ):
        return TelethonAdapter(client)

    if "hydrogram" in modules or type(client).__name__.lower().startswith("hydrogram"):
        return HydrogramAdapter(client)

    if "kurigram" in modules:
        return KurigramAdapter(client)

    if "pyrogram" in modules:
        try:
            import pyrogram
        except ImportError:
            return PyrogramAdapter(client)
        for distribution, adapter in (("kurigram", KurigramAdapter), ("pyrofork", PyroforkAdapter)):
            try:
                if version(distribution) == getattr(pyrogram, "__version__", None):
                    return adapter(client)
            except PackageNotFoundError:
                continue
        return PyrogramAdapter(client)

    # Default duck-typed mock client (`.invoke`, `.resolve_peer`, `.add_handler`, `.me`)
    return KurigramAdapter(client)
