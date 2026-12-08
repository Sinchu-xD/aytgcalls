---
hide:
  - navigation
  - toc
title: Home
---

<div class="ay-hero">
<div class="ay-hero-grid">
<div>
<div class="ay-badge">v0.7.0 · Pure Python + Kurigram Layer 234 + PyAV</div>
<h1 class="ay-hero-title">Stream Telegram Voice &amp; Video at <span class="ay-gradient-text">Warp Speed</span></h1>
<p class="ay-hero-sub">
A full-stack Telegram Group &amp; Channel Voice/Video engine built with <strong>PyAV</strong>, <strong>aiortc 1-RTT ICE</strong>, <strong>NumPy Live DSP</strong>, and native <strong>YouTube (<code>yt_fast</code>) + JioSaavn</strong> extraction — without fragile C++ glue code.
</p>
<div class="ay-hero-actions">
<a class="md-button md-button--primary" href="getting-started/installation/">Get Started &rarr;</a>
<a class="md-button" href="api/client/">API Reference</a>
<a class="md-button" href="guides/migration-from-pytgcalls/">Migrate from py-tgcalls</a>
</div>
<div class="ay-hero-install">
<span class="ay-prompt">$</span>
<span class="ay-cmd">pip install -U "aytgcalls[all]"</span>
</div>
</div>
<div class="ay-hero-code" markdown="1">
<div class="ay-hero-dots">
<span class="ay-dot ay-dot--red"></span>
<span class="ay-dot ay-dot--amber"></span>
<span class="ay-dot ay-dot--green"></span>
<span style="margin-left: 0.4rem;">bot.py — 15 lines to production</span>
</div>

```python
from aytgcalls import AyClient, AyCreds, AudioFilter, VideoQuality

app = AyClient(AyCreds.from_env())
await app.start()

# Local audio, YouTube search, JioSaavn, or HTTP URLs
await app.play(-1001234567890, "yt:Kesariya")
await app.play_video(-1001234567890, "cover.jpg", quality=VideoQuality.HD_720p)

# Live NumPy DSP, seeking & queue control — zero restarts
await app.set_filter(-1001234567890, AudioFilter.BASS_BOOST)
await app.seek(-1001234567890, 45)
await app.skip(-1001234567890)
```

</div>
</div>
</div>

<div class="ay-kpi-grid">
  <div class="ay-kpi">
    <div class="ay-kpi-value">15.4x Faster</div>
    <div class="ay-kpi-label">Module Import</div>
    <div class="ay-kpi-sub">116.20 ms vs 1,790.81 ms (py-tgcalls)</div>
  </div>
  <div class="ay-kpi">
    <div class="ay-kpi-value">6.25x Faster</div>
    <div class="ay-kpi-label">YouTube Search + Play</div>
    <div class="ay-kpi-sub">806.85 ms via yt_fast vs 5,040.76 ms</div>
  </div>
  <div class="ay-kpi">
    <div class="ay-kpi-value">96.4x Faster</div>
    <div class="ay-kpi-label">Mid-Call Track Switch</div>
    <div class="ay-kpi-sub">1.02 ms instant buffer switch vs 98.34 ms</div>
  </div>
  <div class="ay-kpi">
    <div class="ay-kpi-value">2.23 ms</div>
    <div class="ay-kpi-label">First Decoded Audio</div>
    <div class="ay-kpi-sub">In-process PyAV + 20 ms PcmRingBuffer</div>
  </div>
</div>

---

## :material-star-four-points: Everything Included Out of the Box

<div class="grid cards" markdown>

-   :material-lightning-bolt:{ .lg .middle } **In-Process PyAV & 1-RTT ICE**

    ---

    Decodes local audio in **`~2.2 ms`** without spawning FFmpeg, pre-warms DTLS certificates at startup, and finishes STUN nomination in 1 RTT.

    [:octicons-arrow-right-24: Architecture & Benchmarks](why-aytgcalls.md)

-   :material-waveform:{ .lg .middle } **7 Live NumPy DSP Filters**

    ---

    Switch `BASS_BOOST`, `EIGHT_D`, `NIGHTCORE`, `KARAOKE`, `SOFT`, `TREBLE_BOOST`, and `0–200%` `volume()` in real time with zero restarts.

    [:octicons-arrow-right-24: DSP Filters & Queue](guides/dsp-and-queue.md)

-   :material-youtube:{ .lg .middle } **Native `yt_fast` + `SaavnAPI`**

    ---

    Resolves `yt:...` via Innertube `TVHTML5` + persistent Node solver (`~199 ms` URL) and `saavn:...` at 320 kbps (`~100 ms`), plus `aytube` fallback.

    [:octicons-arrow-right-24: Audio Streaming Guide](guides/audio-streaming.md)

-   :material-video-high-definition:{ .lg .middle } **Synced Video & Cover Art**

    ---

    Stream MP4/H.264 up to `FHD_1080p` / `SOURCE` with dynamic SFU payload negotiation, or turn static `PNG`/`JPG`/`WebP` art into a live video track.

    [:octicons-arrow-right-24: Video & Cover Art](guides/video-and-cover-art.md)

-   :material-broadcast:{ .lg .middle } **Channel Streams & Layer 234**

    ---

    Join as a broadcast channel (`join_as="channel"`), handle `/chplay` (`linked=True`), auto-start calls, raise hand, send messages, record, & manage participants.

    [:octicons-arrow-right-24: Channels & Moderation](guides/channels-and-moderation.md)

-   :material-playlist-music:{ .lg .middle } **Bot + Assistant Ready**

    ---

    Ships full queue controls (`skip`, `previous`, `shuffle`, `loop`, `seek`) plus automatic bot-assisted chat invites and join-request approval.

    [:octicons-arrow-right-24: Bot + Assistant Pattern](guides/bot-plus-assistant.md)

</div>

---

## :material-code-braces: Pick Your API Style (Familiar to `py-tgcalls` Devs)

=== "AyClient (All-in-One)"

    ```python
    from aytgcalls import AyClient, AyCreds, install_fast_loop

    install_fast_loop()
    client = AyClient(AyCreds.from_env(), bot=bot_client)

    await client.start()
    await client.play(chat_id, "saavn:Kesariya")
    await client.pause(chat_id)
    await client.resume(chat_id)
    await client.leave(chat_id)
    ```

=== "AyFac (Attach to Client)"

    ```python
    from pyrogram import Client
    from aytgcalls import AyFac

    user = Client("assistant", api_id=..., api_hash=..., session_string=...)
    calls = AyFac(user, bot=bot_client)

    await user.start()
    await calls.play(chat_id, "yt:Alone Alan Walker")
    await calls.set_volume(chat_id, 120)
    await calls.leave(chat_id)
    ```

=== "AyCall (Events & Control)"

    ```python
    from aytgcalls import AyCall, DisconnectReason, StreamEndReason

    call = AyCall(user, chat_id, bot=bot_client)

    @call.on_stream_end
    async def on_end(call_obj, source, reason: StreamEndReason):
        print("Finished:", source.display_name, reason)

    @call.on_disconnect
    async def on_dc(call_obj, reason: DisconnectReason):
        print("Disconnected:", reason)

    await call.play("song.mp3")
    ```

=== "Coming from py-tgcalls?"

    ```python
    # py-tgcalls 3.x                          ->  aytgcalls
    # call_py = PyTgCalls(app)                 ->  calls = AyFac(app)
    # await call_py.start()                    ->  await app.start()
    # await call_py.play(c, MediaStream(...))  ->  await calls.play(c, "song.mp3")
    # await call_py.pause_stream(c)            ->  await calls.pause(c)
    # await call_py.change_volume_call(c, 80)  ->  await calls.set_volume(c, 80)
    # await call_py.leave_call(c)              ->  await calls.leave(c)
    ```

---

## :material-chart-timeline-variant: Architecture & Benchmark Overview

<div class="ay-visual-frame">
  <img src="assets/comparison.svg" alt="aytgcalls vs py-tgcalls Feature & Benchmark Comparison"/>
</div>

!!! warning "Kurigram vs Pyrogram Namespace"
    `aytgcalls` depends on **`kurigram`** (which imports as `pyrogram` using Layer 234 TL schemas). Uninstall vanilla `pyrogram` or `pyrofork` before installing `aytgcalls`:
    ```bash
    pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls && pip install -U "aytgcalls[all]"
    ```

---

<div class="grid cards" markdown>

-   :material-book-open-page-variant:{ .lg .middle } **Start Building**

    Follow the [Installation](getting-started/installation.md) and [Session & Auth](getting-started/session-and-auth.md) guides to launch your first bot in minutes.

-   :material-history:{ .lg .middle } **Full Release History (`0.1.0` – `0.7.0`)**

    Browse every milestone from initial pure-Python WebRTC audio to PyAV, DSP, Channels, and `yt_fast` in the [Changelog](changelog.md).

</div>
