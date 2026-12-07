<div align="center">

<a href="https://github.com/Sinchu-xD/aytgcalls">
  <img src="assets/banner.svg" alt="AyCalls — Ultra-Fast Telegram Voice & Video Engine" width="100%"/>
</a>

<br/><br/>

<a href="https://pypi.org/project/aytgcalls/"><img src="https://img.shields.io/pypi/v/aytgcalls?style=for-the-badge&logo=pypi&logoColor=white&color=0ea5e9" alt="PyPI"/></a>
<a href="https://pepy.tech/projects/aytgcalls"><img src="https://img.shields.io/pepy/dt/aytgcalls?style=for-the-badge&logo=pypi&logoColor=white&label=Downloads&color=ec4899" alt="Total Downloads"/></a>
<a href="https://github.com/Sinchu-xD/aytgcalls"><img src="https://img.shields.io/github/stars/Sinchu-xD/aytgcalls?style=for-the-badge&logo=github&color=10b981" alt="GitHub Stars"/></a>
<a href="https://pypi.org/project/aytgcalls/"><img src="https://img.shields.io/pypi/pyversions/aytgcalls?style=for-the-badge&logo=python&logoColor=white&color=6366f1" alt="Python"/></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge&logo=open-source-initiative&logoColor=white" alt="MIT"/></a>

<br/><br/>

<img src="https://img.shields.io/badge/Kurigram-Layer%20234-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Kurigram Layer 234"/>
<img src="https://img.shields.io/badge/PyAV-In--Process%20libav-059669?style=flat-square&logo=ffmpeg&logoColor=white" alt="PyAV"/>
<img src="https://img.shields.io/badge/aiortc-ORTC%20WebRTC-7c3aed?style=flat-square&logo=webrtc&logoColor=white" alt="aiortc"/>
<img src="https://img.shields.io/badge/NumPy-Live%20DSP-0284c7?style=flat-square&logo=numpy&logoColor=white" alt="NumPy"/>
<img src="https://img.shields.io/badge/uvloop-Accelerated-db2777?style=flat-square&logo=python&logoColor=white" alt="uvloop"/>
<img src="https://img.shields.io/badge/Opus%20%2B%20H.264-48kHz%20%7C%201080p-ea580c?style=flat-square&logo=youtube&logoColor=white" alt="Opus + H.264"/>

<br/><br/>

<a href="#quick-start"><img src="https://img.shields.io/badge/Quick%20Start-1%20Line%20Setup-22d3ee?style=for-the-badge&logo=python&logoColor=white" alt="Quick Start"/></a>
<a href="#benchmarks"><img src="https://img.shields.io/badge/Benchmarks-117x%20Faster-38bdf8?style=for-the-badge&logo=speedtest&logoColor=white" alt="Benchmarks"/></a>
<a href="#comparison"><img src="https://img.shields.io/badge/Comparison-aytgcalls%20vs%20py--tgcalls-818cf8?style=for-the-badge&logo=stackshare&logoColor=white" alt="Comparison"/></a>
<a href="#architecture"><img src="https://img.shields.io/badge/Architecture-Zero%20Subprocess%20Engine-f472b6?style=for-the-badge&logo=webrtc&logoColor=white" alt="Architecture"/></a>
<a href="#api-and-config"><img src="https://img.shields.io/badge/API%20%26%20Config-Docs%20%26%20Presets-10b981?style=for-the-badge&logo=readthedocs&logoColor=white" alt="API & Config"/></a>

</div>

---

<div align="center">
  <img src="assets/features.svg" alt="AyCalls Bento Features" width="100%"/>
</div>

---

<a id="quick-start"></a>
<div align="center">
  <img src="https://img.shields.io/badge/Quick%20Start-Install%20%26%20Stream-22d3ee?style=for-the-badge&logo=python&logoColor=white" alt="Quick Start"/>
</div>

```bash
pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls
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

# Channel Live Stream (join AS the channel + auto-start + Layer 234 live chat)
await client.play("@mychannel", "live.mp3", join_as="channel", auto_start=True)
await client.send_call_message("@mychannel", "Live now!")

# Live NumPy DSP & controls
await client.set_filter(-1001234567890, AudioFilter.BASS_BOOST)
await client.seek(-1001234567890, 45)
await client.skip(-1001234567890)
await client.end(-1001234567890)
```

---

<div align="center">
  <img src="assets/showcase.svg" alt="Video Presets, Live NumPy DSP & Channels Showcase" width="100%"/>
</div>

---

<a id="benchmarks"></a>
<div align="center">
  <img src="assets/benchmark.svg" alt="AyCalls vs PyTgCalls Full Benchmark Dashboard" width="100%"/>
</div>

<details>
<summary><strong>Reproduce Benchmarks Locally</strong></summary>

```bash
python examples/scripts/benchmark_vs_pytgcalls.py \
    --ay-python /path/to/venv_ay/bin/python \
    --py-python /path/to/venv_py/bin/python
```

</details>

---

<a id="comparison"></a>
<div align="center">
  <img src="assets/comparison.svg" alt="aytgcalls vs py-tgcalls Feature Comparison" width="100%"/>
</div>

---

<a id="architecture"></a>
<div align="center">
  <img src="assets/architecture.svg" alt="AyCalls Streaming Pipeline Architecture" width="100%"/>
</div>

---

<a id="api-and-config"></a>
<div align="center">
  <img src="https://img.shields.io/badge/API%20%26%20Config-Reference%20Drawers-10b981?style=for-the-badge&logo=readthedocs&logoColor=white" alt="API & Config"/>
</div>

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

> Telegram restricts `phone.joinGroupCall` to user sessions (`STRING_SESSION`). Use [`examples/bot_plus_assistant.py`](examples/bot_plus_assistant.py) so your `BOT_TOKEN` bot handles commands while `AyClient` streams.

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
- **VPS live check:** `TEST_CHAT_ID=-100... python examples/scripts/live_check.py`.

</details>

---

<div align="center">
  <img src="assets/logo.svg" alt="AyCalls" width="46"/><br/><br/>
  <a href="PROTOCOL.md"><img src="https://img.shields.io/badge/Protocol-Spec-1e293b?style=flat-square&logo=readthedocs&logoColor=white" alt="Protocol Spec"/></a>
  <a href="examples/"><img src="https://img.shields.io/badge/Examples-Scripts-1e293b?style=flat-square&logo=python&logoColor=white" alt="Examples"/></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-1e293b?style=flat-square&logo=open-source-initiative&logoColor=white" alt="MIT License"/></a>
  <a href="https://github.com/Sinchu-xD"><img src="https://img.shields.io/badge/Author-Sinchu--xD-0ea5e9?style=flat-square&logo=github&logoColor=white" alt="Sinchu-xD"/></a>
</div>
