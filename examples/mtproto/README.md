# MTProto & Bot SDK Examples

Every Telegram SDK supported by `aytgcalls` has its own standalone example here:

| File | SDK | Install |
| --- | --- | --- |
| [`kurigram.py`](kurigram.py) | Kurigram (Layer 234 + channel calls) | `pip install "aytgcalls[kurigram]"` |
| [`pyrogram.py`](pyrogram.py) | Pyrogram (classic) | `pip install "aytgcalls[pyrogram]"` |
| [`pyrofork.py`](pyrofork.py) | Pyrofork | `pip install "aytgcalls[pyrofork]"` |
| [`hydrogram.py`](hydrogram.py) | Hydrogram | `pip install "aytgcalls[hydrogram]"` |
| [`telethon.py`](telethon.py) | Telethon | `pip install "aytgcalls[telethon]"` |
| [`python_telegram_bot.py`](python_telegram_bot.py) | python-telegram-bot + MTProto assistant | `pip install "aytgcalls[kurigram,ptb]"` |

> Telegram restricts `phone.joinGroupCall` to **user sessions** (`STRING_SESSION`). Set `BOT_TOKEN` as well if you want a separate command bot alongside your assistant user client.
