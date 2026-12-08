# Why `aytgcalls`?

> **Built from scratch in Python + C-accelerated primitives (`PyAV`, `NumPy`, `aiortc`, `uvloop`, `tgcrypto`) to replace fragile C++ wrapper bots with a faster, self-contained, battery-included Telegram Voice & Video streaming engine.**

[Back to README](index.md) · [Protocol Spec](protocol.md) · [Examples](https://github.com/Sinchu-xD/aytgcalls/tree/main/examples)

---

## 1. The Real Problem With Legacy Stacks

Most Telegram music/video bots built on `py-tgcalls` (`ntgcalls`) hit the exact same bottlenecks in production:

1. **You only get a raw frame pipe — nothing else.** You have to bolt on queues, history, skip/previous, seek, `yt-dlp` subprocesses, JioSaavn APIs, HTTPS retry logic, and reconnect state machines yourself.
2. **Slow real-world YouTube playback.** Calling `yt-dlp` as a subprocess per song spawns Python + loads 1,700+ extractors + hits multiple Innertube endpoints + triggers GoogleVideo `403` delays -> **`2.7s – 5.0s+`** just to resolve and start a track.
3. **Expensive cold imports & slow switching.** Importing `py-tgcalls` + C++ bindings takes **`~1.79s`**, and switching tracks stalls **`~98 ms`**.
4. **No built-in live audio DSP or cover-art video.** Adding 8D audio, bass boost, nightcore, or static PNG cover art requires external FFmpeg filter graphs and restarts.
5. **Channel & assistant headaches.** Auto-creating scheduled/inactive calls, joining as a channel, auto-inviting the assistant via your bot, and Layer 234 call moderation all require raw TL boilerplate.

**`aytgcalls` solves every single one of those out of the box.**

---

## 2. Live Telegram VC Benchmarks (`aytgcalls` vs `py-tgcalls 3.0.1`)

Measured live against a real Telegram Supergroup Voice Chat (`py-tgcalls v3.0.1` powered by `ntgcalls v3.0.7`, `aytube 2.2.3`, `Linux 7.0.0-1013-oracle`, `Python 3.12.3`, `4 vCPU`):

| Operation | `aytgcalls` (`install_fast_loop`) | `py-tgcalls 3.0.1` (`ntgcalls 3.0.7`) | Speedup |
|---|---:|---:|---|
| Module `import` | **`116.20 ms`** | `1,790.81 ms` | **15.4x faster** |
| Client `.start()` | **`2,093.25 ms`** | `2,596.95 ms` | **~504 ms faster** |
| Warm URL `join + play` | **`769.05 ms`** *(first audio: `35.55 ms`)* | `1,365.06 ms` | **~1.78x (`-596 ms`) faster** |
| `saavn:Kesariya` search + join + play | **`799.55 ms`** | `1,077.98 ms` | **~278 ms faster** |
| `yt:Kesariya` YouTube search + join + play | **`806.85 ms`** | `5,040.76 ms` *(with `yt-dlp`)* | **6.25x faster (`-4.23s`)** |
| Mid-call local track switch | **`1.02 ms`** | `98.34 ms` | **96.4x faster** |
| Mid-call YouTube URL switch | **`377.46 ms`** | `2,679.05 ms` *(with `yt-dlp`)* | **7.1x faster** |
| `pause()` | **`0.049 ms`** | `0.158 ms` | **3.2x faster** |
| `resume()` | **`0.016 ms`** | `0.057 ms` | **3.6x faster** |
| First decoded local MP3 audio frame | **`2.23 ms`** *(in-process `PyAV`)* | — | Instant |
| First decoded HTTPS audio frame | **`35.55 ms`** *(pooled `aiohttp -> FFmpeg`)* | — | Zero TLS setup lag |
| Cold MP3 `join + play` *(first empty VC)* | `2,086.11 ms` *(1,482.29 ms when SFU warm)* | `1,845.09 ms` *(1,852.62 ms when first)* | Comparable *(1–2 Telegram RTTs)* |
| `leave()` | `562.80 ms` | `547.03 ms` | Tied *(1 Telegram RPC RTT)* |

> **Honest engineering note on memory (`RSS`):** `aytgcalls` keeps `PyAV`, `NumPy`, `aiortc`, resolution caches, and a persistent HTTP TLS pool resident (`~202.6 MB` vs `~103 MB` base for `py-tgcalls` without external `yt-dlp` — though adding external `yt-dlp` bumps Python+subprocess usage up toward `~492 MB`).

---

## 3. Why It's Fast Under the Hood

1. **1-RTT Aggressive ICE Nomination** ([`aytgcalls/transport/webrtc.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/transport/webrtc.py)):
   Sends `USE-CANDIDATE` directly in the initial STUN binding check instead of waiting for a 2-RTT regular nomination exchange (`~77 ms` ICE vs `~172 ms`), while pre-warming the cached DTLS certificate at factory startup ([`aytgcalls/call/factory.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/call/factory.py)).
2. **Parallel Discovery, ICE Gather & Media Resolution** ([`aytgcalls/call/group_call.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/call/group_call.py)):
   `GroupCall.join()` overlaps `discover_group_call()` with `transport.prepare()`, and `GroupCall.play()` overlaps `_ensure_joined()` with `_resolve_source()` so YouTube/JioSaavn lookups finish inside the Telegram RPC wait.
3. **Zero Redundant RPCs & `DiscoveredCall` Cache** ([`aytgcalls/telegram/discovery.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/telegram/discovery.py)):
   Skips unnecessary `get_chat_member` and `phone.GetGroupCall` calls on normal joins, caches `DiscoveredCall` per client/chat (auto-invalidating & retrying once on `GROUPCALL_INVALID`), and falls back cleanly to auto-invite via your `bot` client if the assistant isn't in the chat yet.
4. **Native `yt_fast` + `aytube 2.2.3` + Safe Fallbacks** ([`aytgcalls/media/yt_fast.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/media/yt_fast.py), [`aytgcalls/media/youtube.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/media/youtube.py)):
   - Queries YouTube Innertube (`youtubei/v1/search` & `TVHTML5`) over a pooled IPv4 `aiohttp` session with Netscape cookie `SAPISIDHASH` auth.
   - Preprocesses the TV player JS solver **once** per player revision (`~/.cache/aytgcalls/yt_tv_solver.json`) and keeps a warm persistent Node worker that solves `sig` and `n` challenges in **~0.5 ms** instead of spawning `yt-dlp` (`~2.7s–5.0s`) on every song.
   - Standalone `aytube 2.2.3` (`verify=False`) also extracts URLs in **`193.7 – 330.6 ms`** and acts as an automatic fallback alongside `YouTubeMusic` / `yt-dlp`.
   - [`HttpStreamReader`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/media/http.py) transparently waits through GoogleVideo's 5-second `403` URL-activation window with `Range` resume support so streams don't crash.
5. **In-Process `PyAV` + Pre-Primed Ring Buffer** ([`aytgcalls/player/player.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/player/player.py), [`aytgcalls/media/av_decoder.py`](https://github.com/Sinchu-xD/aytgcalls/blob/main/aytgcalls/media/av_decoder.py)):
   Local audio starts in **`~2.2 ms`** without spawning FFmpeg, tracks switch in **`~1 ms`** by resetting the `PcmStreamTrack`-fed buffer, and HTTPS streams pipe straight through a persistent IPv4 `aiohttp` pool (**`~35.6 ms`** first frame).

---

## 4. Everything Included (More Than Just Audio)

- **Three Clean APIs:**
  - `AyClient` — single high-level client managing sessions, playback, queues, video, DSP, and channel streams.
  - `AyFac` (`GroupCallFactory`) — plug into your existing Pyrogram/Kurigram user client.
  - `AyCall` (`GroupCall`) — low-level call object with `@call.on_stream_end`, `@call.on_disconnect`, `@call.on_participant_update`.
- **Live NumPy DSP (`AudioFilter`):** `NONE`, `BASS_BOOST`, `TREBLE_BOOST`, `EIGHT_D`, `KARAOKE`, `SOFT`, `NIGHTCORE` + vectorized `0–200%` `volume()` — applied in real time on every 20 ms frame with zero FFmpeg restart.
- **Full Queue & Playback Engine:** `play(force=False)`, `skip()`, `previous()`, `seek()`, `forward()`, `rewind()`, `replay()`, `remove()`, `move()`, `shuffle()`, `clear_queue()`, `LoopMode` (`OFF`, `TRACK`, `QUEUE`, `TIMES`), background `prefetch_next`, `now_playing()`, `send_frame()` raw PCM push.
- **Synced H.264 Video & Cover Art:** `LOW_360p`, `SD_480p`, `HD_720p`, `FHD_1080p`, `SOURCE`, dynamic SFU H.264 payload-type negotiation, `pause_video()`, `resume_video()`, `stop_video()`, and static PNG/JPG/WebP cover-art streaming.
- **Telegram Layer 234 Channel & Moderation API:** `join_as="channel"`, `auto_start=True`, `start_scheduled=True`, `send_call_message()`, `raise_hand()`, `export_invite()`, `toggle_recording()`, `toggle_settings()`, `get_participants()`, `discard_call()`.
- **Self-Healing Reliability:** Keepalive `phone.CheckGroupCall` SFU timeout detection, exponential backoff auto-reconnect, `measure_ping()`, live `CallStats` telemetry, and automatic bot-assisted assistant invite + join-request approval (https://github.com/Sinchu-xD/aytgcalls/blob/main/examples/bot_plus_assistant.py`).

---

## 5. Verification Status

- **Automated Test Suite:** `299 passed in 21.47s` (`pytest -q`), `ruff check .` clean, `mypy` clean (`43 source files`).
- **Live Telegram VC Suite:** Verified cold & warm MP3/HTTPS/JioSaavn/YouTube playback, queueing/skip/previous/loop, live 8D & Bass Boost filters, mute/unmute, pause/resume, `measure_ping()`, `get_participants()`, 720p H.264 video (`274` delta packets), static PNG cover-art video, and clean leave.
