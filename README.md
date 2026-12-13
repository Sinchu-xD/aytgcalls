<div align="center">

<a href="https://github.com/Sinchu-xD/aytgcalls">
  <img src="assets/banner.svg" alt="AyCalls — Ultra-Fast Telegram Voice &amp; Video Engine" width="100%"/>
</a>

<a href="https://pypi.org/project/aytgcalls/"><img src="https://img.shields.io/pypi/v/aytgcalls?style=flat-square&logo=pypi&logoColor=white&color=0ea5e9" alt="PyPI"/></a>
<a href="https://pepy.tech/projects/aytgcalls"><img src="https://img.shields.io/pepy/dt/aytgcalls?style=flat-square&logo=pypi&logoColor=white&label=Downloads&color=ec4899" alt="Total Downloads"/></a>
<a href="https://github.com/Sinchu-xD/aytgcalls"><img src="https://img.shields.io/github/stars/Sinchu-xD/aytgcalls?style=flat-square&logo=github&color=10b981" alt="GitHub Stars"/></a>
<a href="https://pypi.org/project/aytgcalls/"><img src="https://img.shields.io/pypi/pyversions/aytgcalls?style=flat-square&logo=python&logoColor=white&color=6366f1" alt="Python"/></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT"/></a>

<sub><a href="#quick-start">Quick Start</a> · <a href="https://sinchu-xd.github.io/aytgcalls/">Docs Site</a> · <a href="WHY_AYTGCALLS.md">Why AyCalls?</a> · <a href="#benchmarks">Live Benchmarks</a> · <a href="#features">All Features</a> · <a href="CHANGELOG.md">Changelog</a> · <a href="#api-and-config">API &amp; Config</a></sub>

</div>

<div align="center">
  <img src="assets/features.svg" alt="AyCalls Bento Features" width="100%"/>
</div>

<a id="quick-start"></a>

### Quick Start

```bash
pip install -U "aytgcalls[all]"
```

```python
from aytgcalls import AyClient, AyCreds, AudioFilter, VideoQuality, install_fast_loop

install_fast_loop()  # uvloop on Linux/macOS
client = AyClient(AyCreds.from_env())
await client.start()

# Audio, YouTube & JioSaavn — auto-joins, auto-queues, auto-leaves
await client.play(-1001234567890, "song.mp3")
await client.play(-1001234567890, "yt:Alone Alan Walker")
await client.play(-1001234567890, "saavn:Kesariya")

# Synced Audio + 720p/1080p Video (or cover-art PNG/JPG!)
await client.play(-1001234567890, "movie.mp4", video=True, video_quality=VideoQuality.HD_720p)

# Channel Live Stream (supports yt:, saavn:, files, URLs & video!)
await client.play("@mychannel", "yt:Alone Alan Walker", join_as="channel", auto_start=True)
await client.play("@mychannel", "saavn:Kesariya", join_as="channel")
await client.send_call_message("@mychannel", "Live now!")

# Live NumPy DSP & controls
await client.set_filter(-1001234567890, AudioFilter.BASS_BOOST)
await client.seek(-1001234567890, 45)
await client.skip(-1001234567890)
await client.end(-1001234567890)
```

<div align="center">
  <img src="assets/presets.svg" alt="Video Presets, Live NumPy DSP &amp; Channels Showcase" width="100%"/>
</div>

### Client compatibility

| Client | Install extra | Role |
|---|---|---|
| Kurigram | `aytgcalls[kurigram]` | MTProto user assistant, including `AyClient(AyCreds.from_env())` |
| Pyrofork | `aytgcalls[pyrofork]` | MTProto user assistant imported from `pyrogram` |
| Pyrogram | `aytgcalls[pyrogram]` | MTProto user assistant for the RPCs in its TL schema |
| Hydrogram | `aytgcalls[hydrogram]` | MTProto user assistant imported from `hydrogram` |
| Telethon 1.x | `aytgcalls[telethon]` | MTProto user assistant using its own session format |
| python-telegram-bot | `aytgcalls[ptb]` | Bot helper for commands, invites, linked chats and uploaded media |

Use one of Kurigram, Pyrofork or Pyrogram in each environment because all three install the `pyrogram` module. The `all` extra selects Kurigram and includes Hydrogram, Telethon, PTB and the media extras. To use Pyrofork with those libraries, install `aytgcalls[pyrofork,hydrogram,telethon,ptb,fast,aytube,saavn]`.

Pass an initialized or authorized MTProto user client to `AyClient(user_client)` or `AyFac(user_client)`. With PTB, pass `bot=application` or `bot=application.bot` alongside the user client. The assistant account joins the voice chat. PTB handles Bot API operations. Live call messages and related chat settings require a Telegram TL schema with those RPCs. [PTB setup](docs/guides/bot-plus-assistant.md#python-telegram-bot)

<a id="benchmarks"></a>

### Live Benchmarks (`aytgcalls` vs `py-tgcalls 3.0.1`)

> Measured live on a real Telegram Voice Chat (`py-tgcalls 3.0.1` + `ntgcalls 3.0.7`, `aytube 2.2.3`, `Python 3.12.3`, `Linux 7.0`). Full breakdown & why it's fast: **[Why AyCalls? (`WHY_AYTGCALLS.md`)](WHY_AYTGCALLS.md)**.

| Operation | `aytgcalls` (`uvloop`) | `py-tgcalls 3.0.1` | Speedup |
|---|---:|---:|---|
| Module `import` | **`116.20 ms`** | `1,790.81 ms` | **15.4x faster** |
| Client `.start()` | **`2,093.25 ms`** | `2,596.95 ms` | **~504 ms faster** |
| Warm URL `join + play` | **`769.05 ms`** *(first audio: `35.55 ms`)* | `1,365.06 ms` | **1.78x faster** |
| `saavn:Kesariya` query + join + play | **`799.55 ms`** | `1,077.98 ms` | **~278 ms faster** |
| `yt:Kesariya` query + join + play | **`806.85 ms`** | `5,040.76 ms` *(via `yt-dlp`)* | **6.25x faster** |
| Mid-call track switch (local) | **`1.02 ms`** | `98.34 ms` | **96.4x faster** |
| Mid-call switch to YouTube URL | **`377.46 ms`** | `2,679.05 ms` *(via `yt-dlp`)* | **7.1x faster** |
| `pause()` / `resume()` | **`0.049 ms` / `0.016 ms`** | `0.158 ms` / `0.057 ms` | **~3.2x – 3.6x faster** |
| Local MP3 first audio frame | **`2.23 ms`** *(in-process `PyAV`)* | — | Zero subprocess spawn |

<div align="center">
  <img src="assets/benchmark.svg" alt="AyCalls vs PyTgCalls Full Benchmark Dashboard" width="100%"/>
</div>

<details>
<summary><strong>Run the matched local media benchmark</strong></summary>

This benchmark measures decoded media readiness. The historical live timings above require a Telegram test session in a running call.

```bash
python examples/scripts/benchmark_vs_pytgcalls.py \
    --ay-python /path/to/venv_ay/bin/python \
    --py-python /path/to/venv_py/bin/python
```

</details>

<a id="features"></a>

### Why `aytgcalls` & Everything Included

See the full architecture & engineering comparison in **[Why AyCalls? (`WHY_AYTGCALLS.md`)](WHY_AYTGCALLS.md)**:

- **1-RTT Aggressive ICE + Cached DTLS + Parallel Join:** Overlaps group call discovery, ICE gathering, and media source resolution (`~769 ms` warm URL join, automatic stale-call invalidation & bot-assisted chat auto-join).
- **Native `yt_fast` + `aytube` + `SaavnAPI`:** Direct Innertube `TVHTML5` + `SAPISIDHASH` cookie auth + warm persistent Node EJS solver (`~199–377 ms` YouTube extraction vs `~2.7–5.0s` `yt-dlp`), automatic fallback to `aytube` / `yt-dlp`, plus `googlevideo` `403` activation retry.
- **In-Process Audio (`2.23 ms`) + Pooled HTTPS Pipe (`35.55 ms`):** `PyAV` local decode + persistent IPv4 `aiohttp -> FFmpeg` streaming with `Range` resume.
- **Live NumPy DSP & Controls:** `NONE`, `BASS_BOOST`, `TREBLE_BOOST`, `EIGHT_D`, `KARAOKE`, `SOFT`, `NIGHTCORE`, `0–200%` gain, `pause`/`resume`/`seek`/`forward`/`rewind`/`replay`, queue + `skip()` + `previous()` + `LoopMode`, raw PCM `send_frame()`.
- **Synced Video & Cover Art:** `360p` / `480p` / `720p` / `1080p` / `SOURCE` H.264 streaming & static PNG/JPG cover art (`play_video`, `pause_video`, `resume_video`, `stop_video`).
- **Full Layer 234 Channel & Moderation API:** `join_as="channel"`, `auto_start`, `start_scheduled`, `send_call_message`, `raise_hand`, `export_invite`, `toggle_recording`, `toggle_settings`, `get_participants`, auto-reconnect + keepalive (`299` tests passing).

<a id="comparison"></a>
<div align="center">
  <img src="assets/comparison.svg" alt="aytgcalls vs py-tgcalls Feature Comparison" width="100%"/>
</div>

<a id="architecture"></a>
<div align="center">
  <img src="assets/architecture.svg" alt="AyCalls Streaming Pipeline Architecture" width="100%"/>
</div>

<a id="api-and-config"></a>

### API & Config

<details>
<summary><strong>Video Presets, Cover Art &amp; Live NumPy DSP</strong></summary>

```python
from aytgcalls import AudioFilter, AudioQuality, VideoQuality

# VideoQuality: LOW_360p, SD_480p, HD_720p, FHD_1080p, SOURCE
await client.play_video(chat_id, "cover.jpg", quality=VideoQuality.HD_720p)
await client.pause_video(chat_id)
await client.resume_video(chat_id)
await client.stop_video(chat_id)

# AudioFilter: NONE, BASS_BOOST, TREBLE_BOOST, EIGHT_D, KARAOKE, SOFT, NIGHTCORE
await client.set_filter(chat_id, AudioFilter.EIGHT_D)
await client.volume(chat_id, 150)  # 0..200% vectorized numpy gain
```

</details>

<details>
<summary><strong>Channels, Layer 234 API &amp; Bot+Assistant Pattern</strong></summary>

```python
await client.play("@channel", "ep1.mp3", join_as="channel", auto_start=True)
await client.send_call_message("@channel", "Welcome!")
link = await client.export_invite("@channel")
await client.toggle_recording("@channel", start=True, video=True, title="Ep 1")
await client.toggle_settings("@channel", join_muted=False, messages_enabled=True)
await client.raise_hand("@channel", True)
members = await client.get_participants("@channel")  # users, channels & chats
await client.discard_call("@channel")
```

> Telegram restricts `phone.joinGroupCall` to user sessions (`STRING_SESSION`). See [`examples/bot_plus_assistant.py`](examples/bot_plus_assistant.py) and [`examples/mtproto/`](examples/mtproto/README.md) (`kurigram.py`, `pyrogram.py`, `pyrofork.py`, `hydrogram.py`, `telethon.py`, `python_telegram_bot.py`).

</details>

<details>
<summary><strong>Configuration, Usage Styles &amp; System Dependencies</strong></summary>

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

- **Styles:** `AyClient` (all-in-one), `AyFac` (bring your own `pyrogram.Client`), `AyCall` (`@call.on_stream_end`, `@call.on_disconnect`).
- **Env:** `API_ID`, `API_HASH`, `STRING_SESSION`, `BOT_TOKEN`, `AYTGCALLS_DEBUG=1`.
- **System deps:** `sudo apt install -y ffmpeg libopus0`.
- **VPS live check:** With `API_ID`, `API_HASH`, `STRING_SESSION` and `TEST_CHAT_ID` configured, run `./run_live_test.sh --require-live`. The strict check exits with code 2 when credentials are missing.

</details>

<div align="center">
  <img src="assets/logo.svg" alt="AyCalls" width="40"/><br/>
  <sub><a href="https://sinchu-xd.github.io/aytgcalls/">Docs Site</a> · <a href="WHY_AYTGCALLS.md">Why AyCalls?</a> · <a href="CHANGELOG.md">Changelog</a> · <a href="PROTOCOL.md">Protocol Spec</a> · <a href="examples/">Examples</a> · <a href="LICENSE">MIT License</a> · Built by <a href="https://github.com/Sinchu-xD">Sinchu-xD</a></sub>
</div>
