<div align="center">
  <img src="assets/banner.svg" alt="aytgcalls — Ultra-Fast Telegram Voice &amp; Video Engine" width="100%"/>
</div>

# Welcome to aytgcalls

**`aytgcalls`** is an ultra-fast, pure-Python Telegram Group & Channel Voice/Video streaming engine powered by **Kurigram (MTProto Layer 234)**, **aiortc / aioice WebRTC (1-RTT ICE + cached DTLS-SRTP)**, **in-process PyAV**, **NumPy live DSP**, and native **YouTube (`yt_fast` / `aytube`) + JioSaavn (`SaavnAPI`)** extraction.

Unlike thin C++ wrapper bindings that only give you a raw frame pipe, `aytgcalls` ships the **entire streaming stack** out of the box — queues, seeking, 8D/Bass Boost filters, synced 1080p video, cover-art PNG/JPG streaming, channel live streams, and sub-second track playback.

---

## Quick Install

```bash
pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls
pip install -U "aytgcalls[all]"
```

!!! warning "Kurigram vs Pyrogram"
    `aytgcalls` depends on **`kurigram`** (which imports as `pyrogram` using Layer 234 TL schemas). Never install vanilla `pyrogram` or `pyrofork` in the same virtual environment.

---

## Your First Voice Bot in 20 Lines

```python
import asyncio
from aytgcalls import AyClient, AyCreds, AudioFilter, VideoQuality, install_fast_loop

async def main() -> None:
    install_fast_loop()  # activates uvloop on Linux/macOS
    app = AyClient(AyCreds.from_env())  # reads API_ID, API_HASH, STRING_SESSION
    await app.start()

    # Local audio, YouTube search, or JioSaavn — auto-joins & auto-queues
    await app.play(-1001234567890, "song.mp3")
    await app.play(-1001234567890, "yt:Alone Alan Walker")
    await app.play(-1001234567890, "saavn:Kesariya")

    # Synced Video or Cover Art (PNG/JPG)
    await app.play_video(-1001234567890, "cover.jpg", quality=VideoQuality.HD_720p)

    # Real-time NumPy DSP + queue controls (zero restarts)
    await app.set_filter(-1001234567890, AudioFilter.BASS_BOOST)
    await app.seek(-1001234567890, 45)
    await app.skip(-1001234567890)
    await app.end(-1001234567890)

asyncio.run(main())
```

---

## Choose Your API Style

`aytgcalls` offers three clean layers — pick whichever fits your bot architecture:

| Class | Alias | Best For |
|---|---|---|
| [`AyClient`](api/client.md) | — | **New bots:** manages your Kurigram session, factory, playback, channels & cleanup in one object. |
| [`GroupCallFactory`](api/factory.md) | `AyFac` | **Existing Pyrogram/Kurigram bots:** attach voice calls to your existing `Client` with multi-chat concurrency. |
| [`GroupCall`](api/group-call.md) | `AyCall` | **Low-level control:** per-chat lifecycle, custom event decorators (`@on_stream_end`, `@on_disconnect`, `@on_participant_update`). |

---

## Live Performance Snapshot (`aytgcalls` vs `py-tgcalls 3.0.1`)

Measured live on a real Telegram Supergroup Voice Chat (`py-tgcalls v3.0.1` + `ntgcalls v3.0.7`, `Linux 7.0`, `Python 3.12.3`):

| Operation | `aytgcalls` | `py-tgcalls 3.0.1` | Advantage |
|---|---:|---:|---|
| Module `import` | **`116.20 ms`** | `1,790.81 ms` | **15.4x faster** |
| Warm URL `join + play` | **`769.05 ms`** | `1,365.06 ms` | **1.78x faster** |
| `saavn:Kesariya` join + play | **`799.55 ms`** | `1,077.98 ms` | **~278 ms faster** |
| `yt:Kesariya` join + play | **`806.85 ms`** | `5,040.76 ms` *(with `yt-dlp`)* | **6.25x faster** |
| Mid-call local switch | **`1.02 ms`** | `98.34 ms` | **96.4x faster** |
| Mid-call YouTube switch | **`377.46 ms`** | `2,679.05 ms` *(with `yt-dlp`)* | **7.1x faster** |
| `pause()` / `resume()` | **`0.049 ms` / `0.016 ms`** | `0.158 ms` / `0.057 ms` | **~3.2x – 3.6x faster** |

See full numbers & architecture details on **[Why `aytgcalls`?](why-aytgcalls.md)**.
