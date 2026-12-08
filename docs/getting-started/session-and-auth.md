---
title: Session & Authentication
---

<div class="ay-subhero">
<div class="ay-subhero-pill"><span class="ay-vc-live-dot"></span> Getting Started · MTProto Auth & Bot + Assistant</div>
<h1 class="ay-subhero-title">Session &amp; <span class="ay-gradient-text">Authentication</span></h1>
<p class="ay-subhero-desc">
Telegram voice chats require a user session (<code>API_ID</code> + <code>API_HASH</code> + <code>STRING_SESSION</code>) as your streaming assistant, paired cleanly with an optional <code>BOT_TOKEN</code> command bot.
</p>
</div>

## Why a User Session Is Required

Telegram's MTProto API **does not allow bot accounts (`BOT_TOKEN`) to invoke `phone.joinGroupCall`** or participate in group/channel voice chats.

To stream audio or video into a voice chat, your assistant account must authenticate as a **user session** (`API_ID` + `API_HASH` + `STRING_SESSION`). Your public Telegram Bot (`BOT_TOKEN`) handles commands like `/play` and forwards actions to the assistant — see [Bot + Assistant Pattern](../guides/bot-plus-assistant.md).

---

## Getting `API_ID` and `API_HASH`

1. Log in at [https://my.telegram.org](https://my.telegram.org).
2. Open **API development tools** and create an application.
3. Copy your numeric **`API_ID`** and 32-character **`API_HASH`**.

---

## Generating a `STRING_SESSION`

Run an interactive one-liner with Kurigram (using a disposable **assistant** Telegram account, never your main account if running public bots):

```python title="generate_session.py" linenums="1"
import asyncio
from pyrogram import Client


async def main() -> None:
    app = Client(
        "assistant_gen",
        api_id=int(input("API_ID: ")),
        api_hash=input("API_HASH: ").strip(),
        in_memory=True,
    )
    async with app:
        session = await app.export_session_string()
        print(f"\nSTRING_SESSION={session}")


asyncio.run(main())
```

---

## Environment Variables & `AyCreds`

Never hardcode secrets in your repository. Store them in environment variables or a local `.env` file:

| Variable | Required? | Purpose |
|---|---|---|
| `API_ID` | Yes | Numeric Telegram API ID from `my.telegram.org` |
| `API_HASH` | Yes | 32-char Telegram API Hash |
| `STRING_SESSION` | Yes | Kurigram user session string for the VC assistant account |
| `BOT_TOKEN` | Optional | Command bot token (`@BotFather`) for `/play`, `/skip`, auto-invite |
| `AYTUBE_COOKIES_FILE` | Recommended | Path to Netscape `cookies.txt` for fast YouTube (`yt_fast` / `aytube`) |

=== "Linux / macOS (export)"

    ```bash title="terminal.sh" linenums="1"
    export API_ID=12345678
    export API_HASH="0123456789abcdef0123456789abcdef"
    export STRING_SESSION="1BQANOTE..."
    export BOT_TOKEN="123456:ABC-DEF..."
    export AYTUBE_COOKIES_FILE="/path/to/cookies.txt"
    ```

=== ".env File"

    ```dotenv title=".env" linenums="1"
    API_ID=12345678
    API_HASH=0123456789abcdef0123456789abcdef
    STRING_SESSION=1BQANOTE...
    BOT_TOKEN=123456:ABC-DEF...
    AYTUBE_COOKIES_FILE=/path/to/cookies.txt
    ```

=== "Python (`AyCreds`)"

    ```python title="auth_client.py" linenums="1"
    from aytgcalls import AyClient, AyCreds, install_fast_loop

    install_fast_loop()
    creds = AyCreds.from_env().require()  # raises loudly if any key is missing

    client = AyClient(creds)
    await client.start()
    ```

=== "Custom Prefix (`ASSISTANT_`)"

    ```python title="multi_account.py" linenums="1"
    from aytgcalls import AyClient, AyCreds

    # Reads ASSISTANT_API_ID, ASSISTANT_API_HASH, ASSISTANT_STRING_SESSION
    creds = AyCreds.from_env(prefix="ASSISTANT_").require()
    client = AyClient(creds)
    await client.start()
    ```

!!! tip "Bot + Assistant Together"
    Pass `bot=bot_client` to `AyClient(creds, bot=bot_client)` or `AyFac(user_client, bot=bot_client)` so `aytgcalls` can automatically invite your assistant into private groups/channels via invite link and approve join requests!
