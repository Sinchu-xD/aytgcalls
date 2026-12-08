# Migration from `py-tgcalls`

Coming from `py-tgcalls` (`PyTgCalls`, `MediaStream`, `AudioQuality`, `VideoQuality`)? **`aytgcalls`** covers the same Telegram VC workflows — plus built-in queues, YouTube/JioSaavn resolution, NumPy DSP filters, cover-art video, and Channel Live Streams — in a much simpler, faster Python API.

---

## 1. Install Cleanly

Because `aytgcalls` uses **Kurigram (MTProto Layer 234)** (which installs under the `pyrogram` import namespace), remove older Pyrogram / `tgcalls` packages first to avoid namespace conflicts:

```bash
pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls
pip install -U "aytgcalls[all]"
```

---

## 2. Quick Side-by-Side Comparison

=== "`py-tgcalls` (3.x)"

    ```python
    from pyrogram import Client
    from pytgcalls import PyTgCalls, idle
    from pytgcalls.types import MediaStream, AudioQuality, VideoQuality

    app = Client("assistant", api_id=..., api_hash=..., session_string=...)
    call_py = PyTgCalls(app)

    async def main():
        await call_py.start()
        await call_py.play(
            -1001234567890,
            MediaStream(
                "song.mp3",
                audio_parameters=AudioQuality.HIGH,
                video_parameters=VideoQuality.HD_720p,
            ),
        )
        await call_py.pause_stream(-1001234567890)
        await call_py.resume_stream(-1001234567890)
        await call_py.change_volume_call(-1001234567890, 80)
        await call_py.leave_call(-1001234567890)
        await idle()
    ```

=== "`aytgcalls` (`AyFac` on existing `Client`)"

    ```python
    from pyrogram import Client
    from aytgcalls import AyFac, VideoQuality

    app = Client("assistant", api_id=..., api_hash=..., session_string=...)
    calls = AyFac(app)

    async def main():
        await app.start()
        await calls.play(
            -1001234567890,
            "song.mp3",
            video=False,
            video_quality=VideoQuality.HD_720p,
        )
        await calls.pause(-1001234567890)
        await calls.resume(-1001234567890)
        await calls.set_volume(-1001234567890, 80)
        await calls.leave(-1001234567890)
    ```

=== "`aytgcalls` (`AyClient` all-in-one)"

    ```python
    from aytgcalls import AyClient, AyCreds, VideoQuality

    client = AyClient(AyCreds.from_env())

    async def main():
        await client.start()
        await client.play(
            -1001234567890,
            "yt:Kesariya",
            video=True,
            video_quality=VideoQuality.HD_720p,
        )
        await client.pause(-1001234567890)
        await client.resume(-1001234567890)
        await client.volume(-1001234567890, 80)
        await client.stop(-1001234567890)
    ```

---

## 3. Method Mapping Reference

| `py-tgcalls` | `aytgcalls` (`AyClient`) | `aytgcalls` (`AyFac` / `AyCall`) | Notes |
|---|---|---|---|
| `PyTgCalls(user)` | `AyClient(AyCreds(...))` | `AyFac(user)` | `AyClient` owns the Kurigram session; `AyFac` wraps yours |
| `await call_py.start()` | `await client.start()` | `await user.start()` | Or `await client.run()` to start + idle until Ctrl+C / SIGTERM |
| `await call_py.play(chat, MediaStream(...))` | `await client.play(chat, source)` | `await calls.play(chat, source)` | Accepts local path, HTTP(S) URL, `yt:...`, `saavn:...`, or `AudioSource` |
| Video stream via `MediaStream` | `await client.play_video(chat, src, quality=...)` | `await calls.play_video(chat, src, quality=...)` | Also supports cover-art images (`PNG`/`JPG`/`WebP`) |
| `await call_py.leave_call(chat)` | `await client.leave(chat)` / `stop(chat)` | `await calls.leave(chat)` | `end_call(chat)` also clears queue |
| `await call_py.pause_stream(chat)` | `await client.pause(chat)` | `await calls.pause(chat)` | Emits silence frames so Telegram SFU stays connected |
| `await call_py.resume_stream(chat)` | `await client.resume(chat)` | `await calls.resume(chat)` | Instant resume |
| `await call_py.mute_stream(chat)` | `await client.mute(chat)` | `await calls.mute(chat)` | Server-side participant mute |
| `await call_py.unmute_stream(chat)` | `await client.unmute(chat)` | `await calls.unmute(chat)` | Server-side participant unmute |
| `await call_py.change_volume_call(chat, v)` | `await client.volume(chat, v)` | `await calls.set_volume(chat, v)` | Vectorized gain (`0`–`200`%) |
| `await call_py.time(chat)` | `client.position(chat)` / `client.time(chat)` | `calls.position(chat)` / `calls.time(chat)` | Synchronous property/lookup returning elapsed seconds |
| `await call_py.get_participants(chat)` | `await client.get_participants(chat)` | `await calls.get_participants(chat)` | Returns normalized participant dicts |
| `call_py.calls` | `client.active_calls` | `calls.calls` | Mapping of active `GroupCall` objects |
| `call_py.ping` | `client.ping` / `await client.measure_ping(chat)` | `calls.ping` / `await calls.measure_ping(chat)` | Signaling RTT in milliseconds |
| Raw frame writing | `await client.send_frame(chat, pcm)` | `await calls.send_frame(chat, pcm)` | Push raw 48 kHz stereo `s16le` PCM bytes directly |

---

## 4. Event Handlers (`@call.on_*`)

In `py-tgcalls`, updates are wired via `@call_py.on_update(...)` filters. In `aytgcalls`, each [`GroupCall` (`AyCall`)](../api/group-call.md) exposes typed decorators directly:

```python
from aytgcalls import AyFac, DisconnectReason, StreamEndReason

calls = AyFac(user)
call = calls.create(-1001234567890)

@call.on_stream_end
async def handle_stream_end(call_obj, source, reason: StreamEndReason) -> None:
    print("Finished:", source.display_name, reason)

@call.on_disconnect
async def handle_disconnect(call_obj, reason: DisconnectReason) -> None:
    print("Disconnected:", reason)

@call.on_participant_update
async def handle_participants(call_obj, event) -> None:
    print("Participant update:", event)
```

---

## 5. Extra Capabilities Not in `py-tgcalls`

Once migrated, you immediately get built-in helpers that normally require custom bot code:

- **Queue Engine:** `skip()`, `previous()`, `remove()`, `move()`, `shuffle()`, `clear_queue()`, `loop("off" | "track" | "queue" | int)`
- **Instant Seeking:** `seek(pos)`, `forward(seconds)`, `rewind(seconds)`, `replay()`
- **Live NumPy DSP:** `set_filter(chat, AudioFilter.BASS_BOOST)` (`"8d"`, `"karaoke"`, `"nightcore"`, `"soft"`, `"treble_boost"`)
- **Native Search Prefixes:** `yt:Song Name` (via `yt_fast` / `aytube` with `TVHTML5` + Node EJS solver) and `saavn:Song Name` (`SaavnAPI` 320 kbps)
- **Channel Live Streams & Layer 234:** `linked=True`, `resolve_linked_chat()`, `set_title()`, `raise_hand()`, `send_call_message()`, `export_invite()`, `toggle_recording()`, `toggle_settings()`, `discard_call()`
