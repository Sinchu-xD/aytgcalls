# `AyCall` (`GroupCall`)

`GroupCall` (`AyCall`) is the single-chat call object combining Telegram discovery, `phone.*` signaling, `aiortc` WebRTC transport, keepalive/reconnect, and the `Player`.

```python
from aytgcalls import AyCall, CallConfig, DisconnectReason, StreamEndReason

call = AyCall(user_client, chat_id=-1001234567890, bot=bot_client, config=CallConfig())

@call.on_stream_end
async def on_end(call_obj, source, reason: StreamEndReason) -> None:
    print("Finished:", source.display_name, reason)

@call.on_disconnect
async def on_dc(call_obj, reason: DisconnectReason) -> None:
    print("Left VC:", reason)

@call.on_participant_update
async def on_parts(call_obj, event) -> None:
    print("Participants updated:", event)

await call.play("song.mp3")
```

---

## Core Methods & Properties

### Properties
- `call.queue` -> `TrackQueue`
- `call.is_connected` -> `bool`
- `call.chat_id` -> `int | str | None`
- `call.ssrc` -> `int | None`
- `call.video_ssrc` -> `int | None`
- `call.playback_state` -> `PlaybackState`
- `call.position` -> `float`
- `call.duration` -> `float | None`
- `call.volume` -> `float`
- `call.audio_filter` -> `AudioFilter`
- `call.is_reconnecting` -> `bool`
- `call.is_playing_video` -> `bool`
- `call.ping_ms` -> `float | None`
- `call.now_playing` -> `TrackInfo`

### Event Decorators
- `@call.on_stream_end`: callback `(call, source: AudioSource, reason: StreamEndReason)`
- `@call.on_disconnect`: callback `(call, reason: DisconnectReason)`
- `@call.on_participant_update`: callback `(call, event: CallUpdateEvent)`

When a transport drops, a factory-managed call keeps its chat entry and playback queue during reconnect. The disconnect callback reports the drop, and `call.is_reconnecting` indicates whether the call is retrying. Leaving cancels any pending retry. If reconnect attempts end unsuccessfully, the call releases its resources and the factory removes it.

### Async Controls
- `await call.join(chat_id=None, *, join_as=None, invite_hash=None, auto_start=None, start_scheduled=None, title=None)`
- `await call.leave(*, reason=DisconnectReason.REQUESTED)`
- `await call.play(source, *, chat_id=None, force=False, video=False, video_quality=VideoQuality.HD_720p, join_as=None, auto_start=None)`
- `await call.play_video(...)`, `pause_video()`, `resume_video()`, `stop_video()`
- `await call.pause()`, `resume()`, `stop()`, `stop_playback(clear_queue=True)`
- `await call.skip()`, `previous()`, `seek(position)`, `forward(seconds=10.0)`, `rewind(seconds=10.0)`, `replay()`
- `await call.shuffle()`, `clear_queue()`, `remove(index)`, `move(source_index, target_index)`, `loop(value=None)`
- `await call.set_volume(percent)`, `set_filter(audio_filter)`, `send_frame(pcm)`
- `await call.mute()`, `unmute()`, `get_participants(limit=100)`, `set_title(title)`, `raise_hand(raised=True)`, `send_call_message(text, ...)`, `export_invite(can_self_unmute=False)`, `toggle_recording(...)`, `toggle_settings(...)`, `discard_call()`
- `await call.get_stats()`, `await call.measure_ping()`
