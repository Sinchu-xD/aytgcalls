# Live NumPy DSP & Queue Management

## Real-Time Audio DSP (`AudioFilter`)

Every filter runs vectorized in **NumPy** directly on 20 ms stereo s16le frames with continuous filter state across frames — meaning **zero clicks** and **zero FFmpeg restarts** when toggling mid-song:

```python title="live_dsp.py" linenums="1"
from aytgcalls import AudioFilter

await client.set_filter(chat_id, AudioFilter.BASS_BOOST)
await client.set_filter(chat_id, "8d")        # friendly string aliases supported
await client.set_filter(chat_id, AudioFilter.NONE)
await client.volume(chat_id, 140)             # 0..200% real-time PCM gain
```

### Available Presets

| Preset | String Aliases | Effect |
|---|---|---|
| `AudioFilter.NONE` | `"none"`, `"off"`, `"normal"` | Flat pass-through |
| `AudioFilter.BASS_BOOST` | `"bass_boost"`, `"bass"` | Low-shelf punchy bass boost |
| `AudioFilter.TREBLE_BOOST` | `"treble_boost"`, `"treble"` | High-frequency vocal/hi-hat clarity |
| `AudioFilter.EIGHT_D` | `"8d"`, `"eight_d"` | Rotating L/R spatial panning effect |
| `AudioFilter.KARAOKE` | `"karaoke"` | Mid-channel vocal attenuation |
| `AudioFilter.SOFT` | `"soft"`, `"lofi"` | Warm softened high-frequency roll-off |
| `AudioFilter.NIGHTCORE` | `"nightcore"` | Bright energetic boost |

---

## Queueing, Track Switching & Loops

By default (`force=False`), calling `play()` when a track is already active appends the source to the chat's `TrackQueue` and pre-resolves queued URLs in the background (`prefetch_next=True`):

```python title="queue_playback.py" linenums="1"
# Track 1 starts immediately (~770 ms warm join, ~1 ms switch)
track1, started = await client.play(chat_id, "yt:Kesariya")

# Track 2 & 3 are queued & background-prefetched
track2, started2 = await client.play(chat_id, "saavn:Tum Hi Ho")
track3, started3 = await client.play(chat_id, "yt:Alone Alan Walker")
assert started2 is False and started3 is False

# Interrupt immediately (jumps the queue)
await client.play(chat_id, "urgent.mp3", force=True)
```

### Queue Manipulation & Loop Modes

```python title="queue_controls.py" linenums="1"
from aytgcalls import LoopMode

await client.skip(chat_id)             # advance to next queued track
await client.previous(chat_id)         # go back to previous track
await client.remove(chat_id, 0)        # remove pending item at index 0
await client.move(chat_id, 1, 0)       # move item from index 1 -> 0
await client.shuffle(chat_id)          # shuffle pending queue
await client.clear_queue(chat_id)      # drop all pending tracks

await client.loop(chat_id, LoopMode.TRACK)   # or "track", "queue", "off", or 3 (repeat N times)
info = client.now_playing(chat_id)
print(str(info))  # renders title [playing] 01:12 / 03:45 ▬▬▬▬▬▬🔘▬▬▬▬▬▬
```
