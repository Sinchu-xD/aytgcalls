<div align="center">

<a href="https://github.com/Sinchu-xD/AyCalls">
  <img src="assets/banner.svg" alt="AyCalls — Ultra-Fast Telegram Voice & Video Streaming Engine" width="100%"/>
</a>

<br/><br/>

<a href="https://pypi.org/project/aytgcalls/"><img src="https://img.shields.io/pypi/v/aytgcalls?style=for-the-badge&logo=pypi&logoColor=white&color=0ea5e9" alt="PyPI"/></a>
<a href="https://pepy.tech/projects/aytgcalls"><img src="https://img.shields.io/pepy/dt/aytgcalls?style=for-the-badge&logo=pypi&logoColor=white&label=Total%20Downloads&color=ec4899" alt="Total Downloads"/></a>
<a href="https://pypi.org/project/aytgcalls/"><img src="https://img.shields.io/pypi/pyversions/aytgcalls?style=for-the-badge&logo=python&logoColor=white&color=6366f1" alt="Python"/></a>
<a href="examples/tests/"><img src="https://img.shields.io/badge/tests-289%20passed-10b981?style=for-the-badge&logo=pytest&logoColor=white" alt="289 Tests Passed"/></a>
<a href="#telegram-layer-234--channels"><img src="https://img.shields.io/badge/Telegram%20MTProto-Layer%20234-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="Telegram Layer 234"/></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge&logo=open-source-initiative&logoColor=white" alt="MIT License"/></a>

<br/>

<img src="https://img.shields.io/badge/Kurigram-MTProto%20Signaling-1d4ed8?style=flat-square&logo=telegram&logoColor=white" alt="Kurigram"/>
<img src="https://img.shields.io/badge/PyAV-In--Process%20libav-059669?style=flat-square&logo=ffmpeg&logoColor=white" alt="PyAV"/>
<img src="https://img.shields.io/badge/aiortc-ORTC%20WebRTC-7c3aed?style=flat-square&logo=webrtc&logoColor=white" alt="aiortc"/>
<img src="https://img.shields.io/badge/NumPy-Real--Time%20DSP-0284c7?style=flat-square&logo=numpy&logoColor=white" alt="NumPy"/>
<img src="https://img.shields.io/badge/uvloop-Fast%20Event%20Loop-db2777?style=flat-square&logo=python&logoColor=white" alt="uvloop"/>
<img src="https://img.shields.io/badge/Opus%20%2B%20H.264-48kHz%20%7C%201080p-ea580c?style=flat-square" alt="Opus + H.264"/>

<p>
  <strong>Play HD audio, video, cover art &amp; live streams into Telegram Groups, Supergroups &amp; Channels.</strong><br/>
  No <code>py-tgcalls</code> · No <code>ntgcalls</code> segfaults · No Telethon · <strong>117× faster <code>play()</code> startup</strong>
</p>

<p>
  <a href="#quick-start">Quick Start</a> •
  <a href="#benchmarks-aytgcalls-vs-py-tgcalls">Benchmarks</a> •
  <a href="#feature-comparison">Comparison</a> •
  <a href="#video--real-time-dsp">Video &amp; DSP</a> •
  <a href="#telegram-layer-234--channels">Channels &amp; Layer 234</a> •
  <a href="#api-reference">API Reference</a>
</p>

</div>

---

## Why AyCalls?

AyCalls (`aytgcalls`) replaces heavy external C++ WebRTC wrappers (`ntgcalls`) and per-play `ffprobe`/`ffmpeg` subprocess spawns with an **in-process PyAV (`libav`) + `aiortc` ORTC + Kurigram Layer 234** engine:

<table>
<tr>
<td width="50%" valign="top">

### ⚡ Blazing Speed (`v0.7.0`)
- **1.4 ms** cold `play()` audio start (**117.9× faster** than `py-tgcalls` default)
- **3.7 ms** 720p MP4 video + audio start (**64.5× faster** than `py-tgcalls`)
- **1.1 ms** `skip()` & **1.2 ms** `seek()` (**96.9× faster** than `py-tgcalls`)
- **In-Process `PyAVDecoder` & `PyAVVideoDecoder`** — zero subprocess `fork+exec`
- **Cached DTLS Certs + Parallel `join()`** — ICE gather overlaps MTProto RPC
- **LRU + TTL `ResolutionCache`** & background queue pre-fetching

</td>
<td width="50%" valign="top">

### 🎛️ Built-In Pro Features
- **One-Call Audio + Video:** `play(chat_id, "movie.mp4", video=True)`
- **Cover-Art / Image Video Streams:** stream PNG/JPG/WebP continuously as video
- **Real-Time NumPy DSP Filters:** `bass_boost`, `8d`, `karaoke`, `treble_boost`, `nightcore`, `soft`
- **Channels & Layer 234:** `join_as="channel"`, `auto_start=True`, `send_call_message()`, `toggle_recording()`, `export_invite()`
- **Native YouTube & JioSaavn:** `yt:<query>` via `aytube`, `saavn:<query>` via `SaavnAPI`
- **Zero C++ ABI Crashes:** pure Python wheels + `uvloop` + `tgcrypto`

</td>
</tr>
</table>

---

## Quick Start

```bash
pip install "aytgcalls[all]"    # includes tgcrypto, uvloop, aytube & SaavnAPI
```

```python
from aytgcalls import (
    AyClient,
    AyCreds,
    AudioFilter,
    VideoQuality,
    install_fast_loop,
)

install_fast_loop()  # activates uvloop on Linux/macOS
client = AyClient(AyCreds.from_env())
await client.start()

# 🎵 Audio, YouTube, JioSaavn, HTTP URLs — one line handles join + queue + play
await client.play(-1001234567890, "song.mp3")
await client.play(-1001234567890, "yt:Alone Alan Walker")
await client.play(-1001234567890, "saavn:Kesariya")

# 🎬 Audio + Video together in 1080p/720p (or cover-art PNG/JPG!)
await client.play(-1001234567890, "video.mp4", video=True, video_quality=VideoQuality.HD_720p)

# 📡 Channel Live Stream (join AS the channel + auto-start if not live yet!)
await client.play("@mychannel", "podcast.mp3", join_as="channel", auto_start=True)
await client.send_call_message("@mychannel", "🔴 Live stream started!")

# 🎛️ Real-time NumPy DSP + playback controls
await client.set_filter(-1001234567890, AudioFilter.BASS_BOOST)
await client.seek(-1001234567890, 45)
await client.skip(-1001234567890)
await client.end(-1001234567890)
await client.stop()
```

---

## Benchmarks: `aytgcalls` vs `py-tgcalls`

Head-to-head local benchmark measured on **Ubuntu Linux (`Python 3.12.3`)** comparing **`aytgcalls 0.7.0`** (`install_fast_loop()` + `PyAVDecoder` + `PyAVVideoDecoder` + `numpy`) against **`py-tgcalls 3.0.1` (`ntgcalls 3.0.7`)** in isolated virtual environments.

```text
Cold play() MP3 → First 200ms Audio Ready (Lower is better)
aytgcalls 0.7.0          ▌ 0.0014 s  (1.4 ms)
py-tgcalls (IGNORE)      █████████████████████████████████ 0.1146 s  (81.9× slower)
py-tgcalls (default)     ████████████████████████████████████████████████ 0.1651 s  (117.9× slower)

720p MP4 Video+Audio Startup (Lower is better)
aytgcalls 0.7.0          ▌ 0.0037 s  (3.7 ms)
py-tgcalls 3.0.1         ████████████████████████████████████████████████ 0.2387 s  (64.5× slower)

Seek 15s on MP3 (Lower is better)
aytgcalls 0.7.0          ▌ 0.0012 s  (1.2 ms)
py-tgcalls (-ss 15)      ████████████████████████████████████████████████ 0.1163 s  (96.9× slower)
```

| Benchmark Scenario | `aytgcalls 0.7.0` | `py-tgcalls 3.0.1` (`ntgcalls 3.0.7`) | Speedup / Notes |
| :--- | :--- | :--- | :--- |
| **Cold Import Time + RSS** | **`0.3623 s`** / `89.70 MB` | `0.3746 s` / **`82.61 MB`** | **`aytgcalls` faster import** |
| **Media Probe / Validation (MP3)** | **`0.0011 s`** | `0.1365 s` (`MediaStream` default)<br>`0.0877 s` (`video_flags=IGNORE`)<br>`0.0001 s` (raw `AudioStream(WAV)`) | **`aytgcalls` 124× faster** than default `MediaStream` |
| **Cold `play()` MP3 → 200ms Audio** | **`0.0014 s`** (`0.0005 s` return) | `0.1651 s` (`MediaStream` default)<br>`0.1146 s` (`video_flags=IGNORE`) | **`aytgcalls` 117.9× faster** (default) / **81.9×** (`IGNORE`) |
| **MP4 720p Video+Audio Start** | **`0.0037 s`** (`0.0019 s` return) | `0.2387 s` (`0.1905 s` prep) | **`aytgcalls` 64.5× faster** |
| **HTTP URL Stream → 200ms Audio** | **`0.0612 s`** | `0.1238 s` (`video_flags=IGNORE`) | **`aytgcalls` 2.0× faster** |
| **Track Switch (`replace=True`)** | **`0.0018 s`** | `0.1155 s` (`video_flags=IGNORE`) | **`aytgcalls` 64.2× faster** |
| **Queue `skip()`** | **`0.0011 s`** | *(no built-in queue)* | **`1.1 ms` built-in queue skip** |
| **Seek (`15s` jump on MP3)** | **`0.0012 s`** | `0.1163 s` (`-ss 15`, `IGNORE`) | **`aytgcalls` 96.9× faster** |
| **Full 30s Pipeline (1,500 frames)**<br>*(decode + gain + encode/push)* | `0.1871 s` wall (`vol=100%`)<br>`0.2384 s` wall (`vol=80%` `numpy`) | **`0.0944 s`** wall (`ffmpeg`→`ntgcalls`)<br>`0.0784 s` Python CPU | `ntgcalls` C++ ~2.0× faster sustained throughput |
| **10 Concurrent `play()` Calls** | **`0.3760 s` wall**<br>`0.3898 s` CPU / `122.97 MB` RSS | `0.6002 s` wall (`MediaStream` default)<br>**`0.1898 s` CPU** / **`101.27 MB` RSS** | **`aytgcalls` 1.60× faster startup**; `ntgcalls` ~2× lower Python CPU |

<details>
<summary><strong>📊 Scope &amp; How to Reproduce Locally</strong></summary>

- Tests measure local client, media validation, transport prepare, decode/encode throughput, and multi-call startup without live Telegram SFU network round-trip latency.
- Why `aytgcalls` is so much faster on `play()` / `skip()` / `seek()`: `py-tgcalls`'s `MediaStream.check_stream()` spawns `ffprobe -h full`, `ffprobe`, and `ffmpeg -h full` on every play unless you manually build raw `AudioStream(WAV)` descriptors; `aytgcalls` decodes in-process via PyAV (`libav`), reuses DTLS certs, pools HTTP sessions, and pre-resolves queued tracks.
- Where `py-tgcalls` (`ntgcalls`) still wins: heavy sustained encoding across 50+ simultaneous VCs in a single Python process (because `ntgcalls` runs WebRTC in C++ threads outside the Python GIL).

```bash
python examples/scripts/benchmark_vs_pytgcalls.py \
    --ay-python /path/to/venv_ay/bin/python \
    --py-python /path/to/venv_py/bin/python
```

</details>

---

## Feature Comparison

| Feature | `aytgcalls 0.7.0` | `py-tgcalls 3.0.1` |
| :--- | :---: | :---: |
| **Zero C++ ABI / Segfault Risk** | ✅ Pure Python + `PyAV` + `aiortc` | ❌ `136 MB` C++ `ntgcalls.so` |
| **In-Process Zero-Subprocess Decode** | ✅ `PyAVDecoder` + `PyAVVideoDecoder` | ❌ Spawns `ffprobe` + `ffmpeg` |
| **Built-in Queue, History, Loop & Shuffle** | ✅ `TrackQueue` + gapless advance | ❌ DIY in bot code |
| **One-Line YouTube & JioSaavn Search** | ✅ `yt:...` (`aytube`) & `saavn:...` | ⚠️ `yt-dlp` subprocess only |
| **Real-Time Audio DSP Filters (`8D`, `Bass`, `Karaoke`)** | ✅ `AudioFilter` (NumPy `< 0.05 ms/frame`) | ❌ Manual FFmpeg filter restart |
| **One-Call Audio + Video (`video=True`)** | ✅ Synced Audio + Video + `seek()` | ✅ `MediaStream` |
| **Cover Art / Image Looping as Video** | ✅ Built-in (`.png`/`.jpg`/`.webp`) | ⚠️ Manual FFmpeg `-loop 1` |
| **Channel Live Stream (`join_as="channel"`, `auto_start`)** | ✅ Native Layer 234 support | ✅ Supported |
| **Layer 234 Live Chat (`SendGroupCallMessage`) & Recording** | ✅ Built-in on `AyClient` & `AyCall` | ❌ Raw MTProto needed |
| **Receive Incoming Audio / P2P / RTMP** | ❌ Publish-only (by design) | ✅ Supported |

---

## Architecture

```mermaid
flowchart LR
    A["Group / Supergroup / Channel"] --> B["Kurigram Layer 234<br/>(discover + CreateGroupCall + join_as)"]
    B --> C["Parallel Prepare<br/>(ICE Gather + Cached DTLS Cert)"]
    C --> D["phone.JoinGroupCall → SFU"]
    E["File / URL / Image / yt: / saavn:"] --> F["ResolutionCache +<br/>Pooled aiohttp"]
    F --> G["In-Process PyAVDecoder<br/>(Audio 48kHz + Video yuv420p)"]
    G --> H["NumPy DSP Filters<br/>+ Vectorized Volume"]
    H --> I["aiortc ORTC<br/>Opus 20ms + H.264 SRTP/RTP"]
    I --> D
```

---

## Video & Real-Time DSP

### Video Presets, Pause & Cover Art
```python
from aytgcalls import VideoQuality, AudioQuality

# Stream MP4 with both audio & video synced (including synced seek!)
await client.play(chat_id, "movie.mp4", video=True, video_quality=VideoQuality.FHD_1080p)
await client.seek(chat_id, 120)          # seeks both audio and video together

# Or stream a static album cover PNG/JPG alongside audio!
await client.play(chat_id, "song.mp3")
await client.play_video(chat_id, "cover.jpg", quality=VideoQuality.HD_720p)

await client.pause_video(chat_id)        # keeps presentation SSRC alive with black frames
await client.resume_video(chat_id)
await client.stop_video(chat_id)         # stops video; audio keeps playing
```

Presets available via `VideoQuality` (`"360p"`, `"480p"`, `"720p"`, `"1080p"`, `"source"`) and `AudioQuality` (`LOW` 48k, `MEDIUM` 64k, `HIGH` 96k, `STUDIO` 128k).

### Real-Time NumPy DSP Filters
Switch filters live mid-song with zero audio interruption or FFmpeg restarts:

```python
from aytgcalls import AudioFilter

await client.set_filter(chat_id, AudioFilter.BASS_BOOST)   # warm low-end punch
await client.set_filter(chat_id, AudioFilter.EIGHT_D)      # rotating 8D spatial audio
await client.set_filter(chat_id, AudioFilter.KARAOKE)      # center vocal attenuation
await client.set_filter(chat_id, AudioFilter.NIGHTCORE)    # bright & punchy
await client.set_filter(chat_id, AudioFilter.TREBLE_BOOST) # crisp vocals
await client.set_filter(chat_id, AudioFilter.SOFT)         # warm lo-fi tone
await client.set_filter(chat_id, "none")                   # bypass (zero overhead)
```

---

## Telegram Layer 234 & Channels

`aytgcalls` tracks Kurigram's **MTProto Layer 234** schema (`phone.*` calls) with full support for **Channels, Supergroups, and Groups**:

```python
# 1. Stream into a Broadcast Channel AS the Channel itself (and auto-start the Live Stream!)
await client.play(
    "@your_channel",
    "broadcast.mp3",
    join_as="channel",
    auto_start=True,
)

# 2. Telegram Layer 234 Live Chat, Invites, Settings & Recording
await client.send_call_message("@your_channel", "Welcome to tonight's live stream! 🎙️")
invite_link = await client.export_invite("@your_channel")
await client.toggle_recording("@your_channel", start=True, video=True, title="Episode 12")
await client.toggle_settings("@your_channel", join_muted=False, messages_enabled=True)
await client.raise_hand("@your_channel", True)

# 3. Inspect participants (works for PeerUser, PeerChannel & PeerChat!)
members = await client.get_participants("@your_channel")

# 4. End the live stream for everyone (admin only)
await client.discard_call("@your_channel")
```

> **About Telegram Bot API (`BOT_TOKEN`) & Two-Account Architecture:**
> Telegram restricts `phone.joinGroupCall` and WebRTC publishing to **user sessions** (`API_ID` + `API_HASH` + `STRING_SESSION`). Bots (`BOT_TOKEN`) cannot publish WebRTC audio/video directly — instead, use the standard two-account pattern in [`examples/bot_plus_assistant.py`](examples/bot_plus_assistant.py) where your Bot handles `/play`, `/filter`, `/video`, and inline keyboards while `AyClient` streams via your user assistant (or as the Channel via `join_as="channel"`).

---

## Installation

<details>
<summary><strong>📦 Install Options, Fork Cleanup &amp; System Packages</strong></summary>

### 1. Remove Conflicting Pyrogram Forks
Kurigram imports as `pyrogram`. Uninstall `pyrogram`, `pyrofork`, or `py-tgcalls` before installing:

```bash
pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls
pip install -U "aytgcalls[all]"
```

### 2. Optional Extras
| Extra | Command | Includes |
| :--- | :--- | :--- |
| Core (with NumPy + PyAV) | `pip install aytgcalls` | `kurigram`, `aiortc`, `av`, `aiohttp`, `numpy` |
| Speedups | `pip install "aytgcalls[fast]"` | `tgcrypto` + `uvloop` |
| YouTube / JioSaavn | `pip install "aytgcalls[all]"` | `tgcrypto`, `uvloop`, `aytube`, `SaavnAPI`, `YouTubeMusic` |
| Dev / Tests | `pip install -e ".[dev]"` | `pytest`, `pytest-asyncio`, `ruff`, `mypy` |

### 3. System Dependencies (`ffmpeg` &amp; `libopus`)
```bash
# Debian / Ubuntu
sudo apt update && sudo apt install -y ffmpeg libopus0

# Fedora / RHEL
sudo dnf install -y ffmpeg opus
```

</details>

---

## Three Usage Styles & API Reference

<details>
<summary><strong>🧩 AyClient (Unified), AyFac (Multi-Chat Factory), AyCall (Single-Call)</strong></summary>

### 1. `AyClient` — one client, all chats
```python
from aytgcalls import AyClient, AyCreds

async with AyClient(AyCreds.from_env()) as client:
    await client.play(chat_id, "song.mp3")
    stats = await client.get_stats(chat_id)
    print(f"join={stats.join_ms}ms, first_audio={stats.first_audio_ms}ms")
```

### 2. `AyFac` — attach your own Kurigram `Client`
```python
from pyrogram import Client
from aytgcalls import AyFac

app = Client("assistant", api_id=..., api_hash=..., session_string=...)
fac = AyFac(app)
await app.start()
await fac.play(chat_id, "song.mp3", video=False)
```

### 3. `AyCall` — direct single-call control & events
```python
from aytgcalls import AyCall

call = AyCall(app, chat_id)

@call.on_stream_end
async def _(c, source, reason):
    print("ended:", source.display_name, reason.value)

await call.play("song.mp3")
```

### Core Methods on `AyClient`
- **Playback:** `play(chat_id, source, *, force=False, video=False, video_quality="720p", join_as=None, auto_start=None)`, `pause()`, `resume()`, `skip()`, `previous()`, `stop_playback()`, `end_call()`, `leave_all()`
- **Seeking & Volume:** `seek(chat_id, secs)`, `forward()`, `rewind()`, `replay()`, `volume(chat_id, 0..200)`, `set_filter(chat_id, AudioFilter.BASS_BOOST)`
- **Queue:** `remove()`, `move()`, `shuffle()`, `clear_queue()`, `loop("off"|"track"|"queue"|"shuffle"|n)`
- **Video:** `play_video(chat_id, source, quality=VideoQuality.HD_720p)`, `pause_video()`, `resume_video()`, `stop_video()`, `is_playing_video()`
- **Telegram Layer 234 & Moderation:** `mute()`, `unmute()`, `raise_hand()`, `set_title()`, `send_call_message()`, `export_invite()`, `toggle_recording()`, `toggle_settings()`, `discard_call()`, `get_participants()`, `get_stats()`

</details>

---

## Configuration & Troubleshooting

<details>
<summary><strong>⚙️ AyConfig Options &amp; Environment Variables</strong></summary>

```python
from aytgcalls import AyConfig

config = AyConfig(
    # Engine & Speed (v0.7.0 defaults)
    in_process_decoder=True,       # PyAV in-process decoder (fallback: ffmpeg)
    reuse_dtls_certificate=True,   # cache DTLS certificate across joins
    url_cache_ttl=900.0,           # cache resolved yt:/saavn: URLs (seconds)
    prefetch_next=True,            # pre-resolve queued tracks in background
    # Audio / Transport
    opus_bitrate=96_000,
    buffer_ms=400,
    prefetch_ms=100,
    volume=100,
    # Automation & Channels
    auto_join=True,
    auto_start=False,              # create VC / live stream if none is running
    start_scheduled=False,         # auto-start scheduled calls
    default_join_as=None,          # "self", "channel", "@username", or chat_id
    auto_leave=True,
    auto_leave_delay=3.0,
)
```

| Environment Variable | Meaning |
|---|---|
| `API_ID`, `API_HASH`, `STRING_SESSION` | User assistant credentials (required) |
| `BOT_TOKEN` | Optional command bot token |
| `AYTGCALLS_FFMPEG` | Custom `ffmpeg` binary path |
| `AYTGCALLS_OPUS_BITRATE`, `AYTGCALLS_VOLUME` | Audio bitrate &amp; initial volume |
| `AYTGCALLS_BUFFER_MS`, `AYTGCALLS_PREFETCH_MS` | Ring buffer &amp; prefetch depth |
| `AYTGCALLS_ICE_SERVERS`, `AYTGCALLS_CONNECT_TIMEOUT` | Optional STUN/TURN &amp; timeout |
| `AYTGCALLS_DEBUG=1` | Redacted signaling &amp; pipeline debug logs |

</details>

<details>
<summary><strong>🛠️ Troubleshooting &amp; VPS Live Check</strong></summary>

```bash
export API_ID=... API_HASH=... STRING_SESSION=... TEST_CHAT_ID=-1001234567890
python examples/scripts/live_check.py
```

- **No audio heard, `packets_sent` rising:** Assistant is server-side muted. Promote or unmute it (`await client.unmute(chat_id)`).
- **`ICEFailed`:** Outbound UDP (typically 40000–65535) to Telegram media servers is blocked by a firewall.
- **`GroupCallNotFound`:** No active VC in that chat — start one or pass `auto_start=True` / `AyConfig(auto_start=True)`.
- **`ImportError` mentioning `pyrogram`:** Uninstall `pyrogram` / `pyrofork` and reinstall `kurigram`.

</details>

---

## Development & Tests

```bash
git clone https://github.com/Sinchu-xD/AyCalls.git
cd AyCalls
pip install -e ".[dev,all]"
pytest -q --ignore=examples/tests/test_youtube.py   # 289 offline tests pass
ruff check aytgcalls
mypy aytgcalls
```

---

<div align="center">
  <strong>MIT License</strong> — see <a href="LICENSE">LICENSE</a> · Built by <a href="https://github.com/Sinchu-xD">Sinchu-xD</a>
</div>
