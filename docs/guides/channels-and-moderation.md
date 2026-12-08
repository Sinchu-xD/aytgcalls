# Channels & Telegram Layer 234 APIs

`aytgcalls` is built directly on **Kurigram MTProto Layer 234** — supporting both regular group voice chats and **Telegram Channel Live Streams**.

---

## Streaming in a Channel or Linked Channel

```python title="channel_live.py" linenums="1"
# Join & broadcast directly as the channel itself (auto-starts live stream if none active)
await client.play("@mychannel", "yt:Alone Alan Walker", join_as="channel", auto_start=True)

# Stream JioSaavn or Video into a group's linked channel (/chplay pattern)
await client.play(-1001234567890, "saavn:Kesariya", linked=True, join_as="channel")

# Set "channel" as default join_as globally in AyConfig
from aytgcalls import AyClient, AyConfig, AyCreds

client = AyClient(
    AyCreds.from_env(),
    config=AyConfig(default_join_as="channel", auto_start=True),
)
```

---

## Live Stream Chat, Participants & Admin Controls

```python title="channel_moderation.py" linenums="1"
# Send a message inside the live voice chat / channel live stream
await client.send_call_message("@mychannel", "Now streaming live!")

# Raise / lower hand (for speaker requests)
await client.raise_hand("@mychannel", True)

# Rename VC / live stream (admin only)
await client.set_title("@mychannel", "Late Night Lo-Fi Radio")

# Mute / unmute our participant
await client.mute("@mychannel")
await client.unmute("@mychannel")

# Start / stop Telegram server-side recording (admin only)
await client.toggle_recording("@mychannel", start=True, video=True, title="Session 1")
await client.toggle_recording("@mychannel", start=False)

# Configure call permissions & export invite link
await client.toggle_settings("@mychannel", join_muted=False, messages_enabled=True)
invite_link = await client.export_invite("@mychannel", can_self_unmute=True)

# List live call participants (users, channels, and chats)
participants = await client.get_participants("@mychannel", limit=100)
for p in participants:
    print(p["name"], p["is_speaking"], p["muted"])

# Discard/end the voice chat for all participants (admin only)
await client.discard_call("@mychannel")
```
