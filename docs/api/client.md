# `AyClient`

`AyClient` is the recommended all-in-one entrypoint — managing the Kurigram user session, per-chat calls, queues, DSP, video, and clean shutdown.

```python
from aytgcalls import AyClient, AyCreds, AyConfig

client = AyClient(
    credentials=AyCreds.from_env(),
    bot=None,
    config=AyConfig(),
)
```

Also supports positional credentials (`AyClient(AyCreds.from_env())`), context manager (`async with AyClient(...) as client:`), and `await client.run()`.

---

## Lifecycle Methods

| Method | Signature | Description |
|---|---|---|
| `start` | `async def start() -> None` | Start the Kurigram user session and initialize the call factory. |
| `stop` | `async def stop(chat_id: int \| str \| None = None) -> bool \| None` | With `chat_id`: stop playback & leave that chat. With `None`: leave all calls and stop Kurigram. *(Alias: `end`)* |
| `run` | `async def run() -> None` | Start client, idle until Ctrl+C / SIGTERM, then cleanly leave all calls. |
| `join` | `async def join(chat_id: int \| str, **kwargs: Any) -> GroupCall` | Join `chat_id` without starting playback. |
| `leave` | `async def leave(chat_id: int \| str) -> bool` | Leave the voice chat in `chat_id`. Returns `False` if not connected. |
| `leave_all` | `async def leave_all() -> None` | Leave every active call concurrently. |
| `end_call` | `async def end_call(chat_id: int \| str) -> bool` | Stop playback, clear queue, and leave `chat_id`. |
| `is_connected` | `def is_connected(chat_id: int \| str) -> bool` | Whether currently connected to `chat_id`'s call. |
| `get_call` | `def get_call(chat_id: int \| str) -> GroupCall \| None` | Return the `GroupCall` instance for `chat_id`, if present. |

---

## Playback & Queue Methods

| Method | Signature | Description |
|---|---|---|
| `play` | `async def play(chat_id, source, *, force=False, video=False, video_quality=VideoQuality.HD_720p, join_as=None, auto_start=None, linked=False) -> tuple[AudioSource, bool]` | Auto-join and play/queue `source`. Returns `(track, started_now)`. *(Alias: `add`)* |
| `stop_playback` | `async def stop_playback(chat_id: int \| str) -> None` | Stop audio in `chat_id` while staying in the voice chat. |
| `pause` | `async def pause(chat_id: int \| str) -> None` | Pause audio (continues emitting silence to keep SFU alive). |
| `resume` | `async def resume(chat_id: int \| str) -> None` | Resume paused playback. |
| `skip` | `async def skip(chat_id: int \| str) -> AudioSource \| None` | Skip current track and advance to next queued track. |
| `previous` | `async def previous(chat_id: int \| str) -> AudioSource \| None` | Go back to previously played track. |
| `seek` | `async def seek(chat_id: int \| str, position: float) -> float` | Seek to `position` seconds; returns landed position. |
| `forward` | `async def forward(chat_id: int \| str, seconds: float = 10.0) -> float` | Jump forward `seconds`. |
| `rewind` | `async def rewind(chat_id: int \| str, seconds: float = 10.0) -> float` | Jump backward `seconds`. |
| `replay` | `async def replay(chat_id: int \| str) -> float` | Restart current track from `0.0s`. |
| `remove` | `async def remove(chat_id: int \| str, index: int) -> AudioSource \| None` | Remove queued item at `index`. |
| `move` | `async def move(chat_id: int \| str, source_index: int, target_index: int) -> bool` | Move queued item between indices. |
| `shuffle` | `async def shuffle(chat_id: int \| str) -> None` | Shuffle pending queue. |
| `clear_queue` | `async def clear_queue(chat_id: int \| str) -> int` | Clear pending tracks; returns count removed. |
| `loop` | `async def loop(chat_id: int \| str, value: Any = None) -> LoopMode` | Get or set loop mode (`"off"`, `"track"`, `"queue"`, int repeat count, or `None`). |
| `send_frame` | `async def send_frame(chat_id: int \| str, pcm: bytes) -> None` | Push raw 48 kHz stereo s16le PCM bytes directly. |

---

## Audio DSP & Video Methods

| Method | Signature | Description |
|---|---|---|
| `volume` | `async def volume(chat_id: int \| str, percent: float) -> None` | Set vectorized PCM gain (`0`–`200`%). |
| `get_volume` | `def get_volume(chat_id: int \| str) -> float` | Current volume percent for `chat_id`. |
| `set_filter` | `async def set_filter(chat_id: int \| str, audio_filter: AudioFilter \| str \| None) -> AudioFilter` | Apply live NumPy DSP filter (`"bass_boost"`, `"8d"`, `"karaoke"`, `"nightcore"`, `"soft"`, `"treble_boost"`, `"none"`). |
| `get_filter` | `def get_filter(chat_id: int \| str) -> AudioFilter` | Active `AudioFilter` for `chat_id`. |
| `play_video` | `async def play_video(chat_id, source, *, quality=VideoQuality.HD_720p, join_as=None, auto_start=None, linked=False) -> None` | Stream synced MP4/H.264 video or static cover-art image (`PNG`/`JPG`/`WebP`). |
| `pause_video` | `async def pause_video(chat_id: int \| str) -> None` | Pause outgoing video stream. |
| `resume_video` | `async def resume_video(chat_id: int \| str) -> None` | Resume paused video stream. |
| `stop_video` | `async def stop_video(chat_id: int \| str) -> None` | Stop video stream while audio continues. |
| `is_playing_video` | `def is_playing_video(chat_id: int \| str) -> bool` | Whether video is active in `chat_id`. |

---

## Channel, Layer 234 & Telemetry Methods

| Method | Signature | Description |
|---|---|---|
| `resolve_linked_chat` | `async def resolve_linked_chat(chat_id: int \| str) -> int` | Resolve linked broadcast channel or discussion group ID. |
| `mute` / `unmute` | `async def mute(chat_id: int \| str) -> None` | Server-side mute / unmute participant. |
| `get_participants` | `async def get_participants(chat_id: int \| str, *, limit: int = 100) -> list[dict[str, Any]]` | Fetch active call participants (users, channels, chats). |
| `set_title` | `async def set_title(chat_id: int \| str, title: str) -> None` | Rename active voice chat / channel live stream (admin only). |
| `raise_hand` | `async def raise_hand(chat_id: int \| str, raised: bool = True) -> None` | Raise or lower speaking hand. |
| `send_call_message` | `async def send_call_message(chat_id, text, *, send_as=None, allow_paid_stars=None) -> Any` | Send live call chat message. |
| `export_invite` | `async def export_invite(chat_id: int \| str, *, can_self_unmute: bool = False) -> str` | Export call invite link. |
| `toggle_recording` | `async def toggle_recording(chat_id, *, start=True, video=False, title=None) -> Any` | Start or stop server-side call recording (admin only). |
| `toggle_settings` | `async def toggle_settings(chat_id, *, join_muted=None, messages_enabled=None, reset_invite_hash=None) -> Any` | Toggle voice chat permissions (admin only). |
| `discard_call` | `async def discard_call(chat_id: int \| str) -> None` | Terminate the active voice chat for everyone (admin only). |
| `now_playing` | `def now_playing(chat_id: int \| str) -> TrackInfo \| None` | Snapshot of current track, state, progress, volume, loop, queue size. |
| `position` / `time` | `def position(chat_id: int \| str) -> float` | Elapsed playback position in seconds. |
| `duration` | `def duration(chat_id: int \| str) -> float \| None` | Track duration in seconds, if known. |
| `playback_state` | `def playback_state(chat_id: int \| str) -> PlaybackState` | Current playback state (`IDLE`, `PLAYING`, `PAUSED`, `STOPPED`). |
| `get_stats` | `async def get_stats(chat_id: int \| str) -> CallStats \| None` | Live WebRTC RTP packet/byte, ICE/DTLS state & timing telemetry. |
| `measure_ping` | `async def measure_ping(chat_id: int \| str) -> float` | Measure signaling round-trip ping (ms) via `phone.CheckGroupCall`. |
| `ping` | *(property)* `float \| None` | Average signaling latency (ms) across active calls. |
| `active_calls` | *(property)* `dict[int \| str, GroupCall]` | Active calls mapping (`len(client)` returns active count). |
| `cpu_usage` | `@staticmethod def cpu_usage() -> float` | Interpreter CPU usage percentage. |
| `clear_cache` | `@staticmethod def clear_cache() -> None` | Clear stream URL resolution & verified chat caches. |
