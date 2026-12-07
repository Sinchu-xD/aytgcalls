<div align="center">

<a href="https://github.com/Sinchu-xD/aytgcalls">
  <img src="assets/banner.svg" alt="AyCalls — Ultra-Fast Telegram Voice & Video Engine" width="100%"/>
</a>

<br/><br/>

<a href="https://pypi.org/project/aytgcalls/"><img src="https://img.shields.io/pypi/v/aytgcalls?style=for-the-badge&logo=pypi&logoColor=white&color=0ea5e9" alt="PyPI"/></a>
<a href="https://pepy.tech/projects/aytgcalls"><img src="https://img.shields.io/pepy/dt/aytgcalls?style=for-the-badge&logo=pypi&logoColor=white&label=Downloads&color=ec4899" alt="Total Downloads"/></a>
<a href="https://pypi.org/project/aytgcalls/"><img src="https://img.shields.io/pypi/pyversions/aytgcalls?style=for-the-badge&logo=python&logoColor=white&color=6366f1" alt="Python"/></a>
<a href="examples/tests/"><img src="https://img.shields.io/badge/Tests-289%20Passed-10b981?style=for-the-badge&logo=pytest&logoColor=white" alt="Tests"/></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge&logo=open-source-initiative&logoColor=white" alt="MIT"/></a>

<br/>

<img src="https://img.shields.io/badge/Kurigram-Layer%20234-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Kurigram Layer 234"/>
<img src="https://img.shields.io/badge/PyAV-In--Process%20libav-059669?style=flat-square&logo=ffmpeg&logoColor=white" alt="PyAV"/>
<img src="https://img.shields.io/badge/aiortc-ORTC%20WebRTC-7c3aed?style=flat-square&logo=webrtc&logoColor=white" alt="aiortc"/>
<img src="https://img.shields.io/badge/NumPy-Live%20DSP-0284c7?style=flat-square&logo=numpy&logoColor=white" alt="NumPy"/>
<img src="https://img.shields.io/badge/uvloop-Accelerated-db2777?style=flat-square&logo=python&logoColor=white" alt="uvloop"/>

<p>
  <strong>Ultra-fast Telegram Group, Supergroup &amp; Channel voice/video streaming in pure Python.</strong><br/>
  No <code>py-tgcalls</code> · No <code>ntgcalls</code> segfaults · <strong>117× faster <code>play()</code> startup</strong>
</p>

</div>

---

<table>
<tr>
<td width="33%" valign="top">
<h4>⚡ Zero-Subprocess Speed</h4>
In-process <code>PyAV</code> audio &amp; video decoding, cached DTLS certs, parallel <code>join()</code>, pooled HTTP &amp; background queue pre-fetch.
</td>
<td width="33%" valign="top">
<h4>🎬 Video + Live DSP</h4>
One-call <code>video=True</code>, 360p–1080p presets, cover-art looping, synced <code>seek()</code>, plus real-time NumPy <code>8D</code>, <code>Bass</code> &amp; <code>Karaoke</code> filters.
</td>
<td width="33%" valign="top">
<h4>📡 Channels &amp; Layer 234</h4>
Stream as a Channel (<code>join_as="channel"</code>), <code>auto_start=True</code>, live chat messages, invites, recording &amp; participant controls.
</td>
</tr>
</table>

---

## ⚡ Quick Start

```bash
pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls
pip install -U "aytgcalls[all]"
```

```python
from aytgcalls import AyClient, AyCreds, AudioFilter, VideoQuality, install_fast_loop

install_fast_loop()  # uvloop on Linux/macOS
client = AyClient(AyCreds.from_env())
await client.start()

# Audio / YouTube / JioSaavn — auto-joins, auto-queues, auto-leaves
await client.play(-1001234567890, "song.mp3")
await client.play(-1001234567890, "yt:Alone Alan Walker")
await client.play(-1001234567890, "saavn:Kesariya")

# Synced Audio + 720p/1080p Video (or static cover image!)
await client.play(-1001234567890, "movie.mp4", video=True, video_quality=VideoQuality.HD_720p)

# Channel Live Stream (join AS the channel + auto-start + Layer 234 live chat)
await client.play("@mychannel", "live.mp3", join_as="channel", auto_start=True)
await client.send_call_message("@mychannel", "🔴 Live now!")

# Live NumPy DSP & controls
await client.set_filter(-1001234567890, AudioFilter.BASS_BOOST)
await client.seek(-1001234567890, 45)
await client.skip(-1001234567890)
await client.end(-1001234567890)
```

---

## 📊 Benchmarks: `aytgcalls` vs `py-tgcalls`

<div align="center">
  <img src="assets/benchmark.svg" alt="AyCalls vs PyTgCalls Benchmarks" width="100%"/>
</div>

<br/>

| Scenario | `aytgcalls 0.7.0` | `py-tgcalls 3.0.1` | Result |
| :--- | :--- | :--- | :--- |
| **Cold Import + RAM** | **`0.3623 s`** / `89.70 MB` | `0.3746 s` / **`82.61 MB`** | **Faster import** |
| **Media Probe (MP3)** | **`0.0011 s`** | `0.1365 s` (`0.0877 s` `IGNORE`) | **124× faster** |
| **Cold `play()` MP3 → 200ms** | **`0.0014 s`** | `0.1651 s` (`0.1146 s` `IGNORE`) | **117.9× faster** |
| **720p MP4 Video+Audio** | **`0.0037 s`** | `0.2387 s` | **64.5× faster** |
| **HTTP URL Stream** | **`0.0612 s`** | `0.1238 s` (`IGNORE`) | **2.0× faster** |
| **Switch / Skip / Seek(`15s`)** | **`0.0018 s` / `0.0011 s` / `0.0012 s`** | `0.1155 s` / — / `0.1163 s` | **64×–96.9× faster** |
| **10 Concurrent `play()` Calls** | **`0.3760 s` wall** (`122.97 MB`) | `0.6002 s` wall (**`101.27 MB`**) | **1.60× faster startup** |
| **30s Full Pipeline (1,500f)** | `0.1871 s` (`0.2384 s` `vol=80%`) | **`0.0944 s`** (`ntgcalls` C++) | `ntgcalls` ~2× sustained C++ |

<details>
<summary><strong>🧪 Test Scope &amp; Reproduce Command</strong></summary>

Measured locally on Ubuntu Linux (`Python 3.12.3`) in isolated venvs without live Telegram SFU network round-trip latency. `py-tgcalls` spawns `ffprobe`/`ffmpeg` subprocesses per `MediaStream`; `aytgcalls` decodes in-process via `PyAV` (`ntgcalls` keeps an advantage in sustained single-process C++ encoding at 50+ simultaneous calls).

```bash
python examples/scripts/benchmark_vs_pytgcalls.py \
    --ay-python /path/to/venv_ay/bin/python \
    --py-python /path/to/venv_py/bin/python
```

</details>

---

## 🆚 Feature Matrix

| Capability | `aytgcalls 0.7.0` | `py-tgcalls 3.0.1` |
| :--- | :---: | :---: |
| **Zero C++ ABI / Segfaults** | ✅ Pure Python + PyAV | ❌ `136 MB` `ntgcalls.so` |
| **In-Process Audio & Video Decode** | ✅ `PyAVDecoder` + `PyAVVideoDecoder` | ❌ External `ffprobe`/`ffmpeg` |
| **Built-in Queue, Skip, Loop & Shuffle** | ✅ Gapless `TrackQueue` | ❌ Manual |
| **YouTube (`yt:`) & JioSaavn (`saavn:`)** | ✅ `aytube` + `SaavnAPI` + TTL Cache | ⚠️ `yt-dlp` subprocess |
| **Live NumPy DSP (`8D`, `Bass`, `Karaoke`)** | ✅ `< 0.05 ms/frame` | ❌ FFmpeg restart |
| **Cover Art Image Video + Synced `seek()`** | ✅ Built-in | ⚠️ Manual `-loop 1` |
| **Channels (`join_as="channel"`, `auto_start`)** | ✅ Layer 234 Native | ✅ Supported |
| **Layer 234 Live Chat & Call Recording** | ✅ `send_call_message()` / `toggle_recording()` | ❌ Raw MTProto |
| **Incoming Audio / P2P / RTMP** | ❌ Publish-only | ✅ Supported |

---

## 📚 Guides & Reference

<details>
<summary><strong>🏗️ Architecture Pipeline (Mermaid)</strong></summary>

```mermaid
flowchart LR
    A["Group / Channel"] --> B["Kurigram Layer 234"]
    B --> C["Parallel ICE + Cached DTLS"]
    C --> D["phone.JoinGroupCall → SFU"]
    E["File / URL / Image / yt: / saavn:"] --> F["ResolutionCache + Pooled aiohttp"]
    F --> G["In-Process PyAV (Audio + Video)"]
    G --> H["NumPy DSP + Gain"]
    H --> I["aiortc ORTC (Opus + H.264)"]
    I --> D
```

</details>

<details>
<summary><strong>🎬 Video Presets, Cover Art &amp; NumPy DSP Filters</strong></summary>

```python
from aytgcalls import AudioFilter, AudioQuality, VideoQuality

# Quality presets: LOW_360p, SD_480p, HD_720p, FHD_1080p, SOURCE
await client.play_video(chat_id, "cover.jpg", quality=VideoQuality.HD_720p)
await client.pause_video(chat_id)
await client.resume_video(chat_id)
await client.stop_video(chat_id)

# DSP presets: NONE, BASS_BOOST, TREBLE_BOOST, EIGHT_D, KARAOKE, SOFT, NIGHTCORE
await client.set_filter(chat_id, AudioFilter.EIGHT_D)
await client.volume(chat_id, 150)  # 0..200% vectorized numpy gain
```

</details>

<details>
<summary><strong>📡 Channels, Layer 234 API &amp; Bot+Assistant Pattern</strong></summary>

```python
await client.play("@channel", "ep1.mp3", join_as="channel", auto_start=True)
await client.send_call_message("@channel", "Welcome! 🎙️")
link = await client.export_invite("@channel")
await client.toggle_recording("@channel", start=True, video=True, title="Ep 1")
await client.toggle_settings("@channel", join_muted=False, messages_enabled=True)
await client.raise_hand("@channel", True)
members = await client.get_participants("@channel")  # supports users, channels, chats
await client.discard_call("@channel")
```

> **Note on `BOT_TOKEN`:** Telegram restricts `phone.joinGroupCall` to user sessions (`STRING_SESSION`). Use [`examples/bot_plus_assistant.py`](examples/bot_plus_assistant.py) so your Bot handles commands while `AyClient` streams.

</details>

<details>
<summary><strong>⚙️ Configuration, Styles (`AyClient` / `AyFac` / `AyCall`) &amp; Env Vars</strong></summary>

```python
from aytgcalls import AyConfig, AyFac, AyCall

config = AyConfig(
    in_process_decoder=True,
    reuse_dtls_certificate=True,
    url_cache_ttl=900.0,
    prefetch_next=True,
    auto_start=False,
    default_join_as=None,   # "self", "channel", "@username", or chat_id
    auto_leave=True,
    auto_leave_delay=3.0,
)
```

- **`AyClient`**: one-class unified API (`await client.play(chat_id, ...)`).
- **`AyFac`**: wrap your own `pyrogram.Client` (`fac = AyFac(app)`).
- **`AyCall`**: single-chat object with `@call.on_stream_end` & `@call.on_disconnect`.
- **Env:** `API_ID`, `API_HASH`, `STRING_SESSION`, `BOT_TOKEN`, `AYTGCALLS_DEBUG=1`.

</details>

<details>
<summary><strong>🛠️ VPS Check, Troubleshooting &amp; Tests</strong></summary>

```bash
# Live VPS RTP check
export API_ID=... API_HASH=... STRING_SESSION=... TEST_CHAT_ID=-1001234567890
python examples/scripts/live_check.py

# Dev checks
pip install -e ".[dev,all]"
pytest -q --ignore=examples/tests/test_youtube.py   # 289 passed
ruff check aytgcalls && mypy aytgcalls
```

- **No audio (`packets_sent` rising):** Assistant is server-muted → `await client.unmute(chat_id)`.
- **`ICEFailed`:** Outbound UDP (40000–65535) blocked by firewall.
- **System deps:** `sudo apt install -y ffmpeg libopus0`.

</details>

---

<div align="center">
  <a href="PROTOCOL.md">Protocol Spec</a> · <a href="examples/">Examples</a> · <a href="LICENSE">MIT License</a> · Built by <a href="https://github.com/Sinchu-xD">Sinchu-xD</a>
</div>
