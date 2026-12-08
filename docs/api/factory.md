# `AyFac` (`GroupCallFactory`)

`GroupCallFactory` (`AyFac`) attaches voice/video call management to an **existing** started Kurigram `Client`.

```python
from pyrogram import Client
from aytgcalls import AyFac, CallConfig

user = Client("assistant", api_id=..., api_hash=..., session_string=...)
calls = AyFac(user, bot=bot_client, config=CallConfig())

await user.start()
await calls.play(chat_id, "yt:Kesariya")
```

---

## Factory Lifecycle & Methods

- `calls.calls` *(property)*: `dict[int | str, GroupCall]` of tracked calls.
- `calls.get(chat_id)`: return existing `GroupCall` or `None`.
- `calls.create(chat_id)`: create a new `GroupCall` instance (registers automatic cleanup on terminal disconnect).
- `await calls.get_or_create(chat_id, **join_kwargs)`: return joined `GroupCall`, joining if needed.
- `await calls.resolve_linked_chat(chat_id)`: resolve linked channel / discussion group ID.
- `await calls.play(chat_id, source, *, force=False, video=False, video_quality=VideoQuality.HD_720p, join_as=None, auto_start=None, linked=False)`
- `await calls.play_video(chat_id, source, *, quality=VideoQuality.HD_720p, join_as=None, auto_start=None, linked=False)`
- Playback controls per `chat_id`: `pause`, `resume`, `skip`, `previous`, `seek`, `forward`, `rewind`, `replay`, `loop`, `set_volume`, `mute`, `unmute`, `send_frame`, `stop_playback`, `remove`, `move`, `shuffle`, `clear_queue`, `set_filter`, `pause_video`, `resume_video`, `stop_video`.
- Inspection per `chat_id`: `now_playing`, `position`, `time`, `duration`, `volume`, `playback_state`, `is_playing_video`, `audio_filter`, `get_stats`, `measure_ping`, `ping`.
- Telegram Layer 234 actions: `get_participants`, `set_title`, `raise_hand`, `send_call_message`, `export_invite`, `toggle_recording`, `toggle_settings`, `discard_call`.
- Teardown: `await calls.leave(chat_id)` / `await calls.stop(chat_id)` / `await calls.end(chat_id)` / `await calls.leave_all()`.
- Cache reset: `GroupCallFactory.clear_cache()`.
