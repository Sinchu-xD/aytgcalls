---
hide:
  - navigation
  - toc
title: Home
---

<div class="ay-cosmic-hero">
<div class="ay-orbit-tags">
<span class="ay-tech-pill"><span class="ay-tech-dot"></span>Python 3.10+</span>
<span class="ay-tech-pill"><span class="ay-tech-dot"></span>PyAV In-Process</span>
<span class="ay-tech-pill"><span class="ay-tech-dot"></span>NumPy 7-Preset DSP</span>
<span class="ay-tech-pill"><span class="ay-tech-dot"></span>aiortc 1-RTT ICE</span>
<span class="ay-tech-pill"><span class="ay-tech-dot"></span>Kurigram Layer 234</span>
<span class="ay-tech-pill"><span class="ay-tech-dot"></span>yt_fast + SaavnAPI</span>
</div>

<div class="ay-vc-stage">
<div class="ay-vc-topbar">
<span class="ay-vc-live"><span class="ay-vc-live-dot"></span><span data-ay-status>48 kHz Stereo Opus · Live PCM</span></span>
<span>1-RTT ICE · 77 ms</span>
</div>
<div class="ay-vc-shader-row">
<button type="button" class="ay-orb-btn ay-orb-btn--side" data-ay-action="video" title="Toggle 720p H.264 Video">
<span>VIDEO</span>
<span>720p</span>
</button>
<button type="button" class="ay-orb-btn ay-orb-btn--mic" data-ay-action="mic" title="Pause / Resume PCM Audio">
<span class="ay-eq" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></span>
</button>
<button type="button" class="ay-orb-btn ay-orb-btn--side ay-orb-btn--leave" data-ay-action="leave" title="Simulate Leave / Rejoin">
<span>LEAVE</span>
<span>CALL</span>
</button>
</div>
<button type="button" class="ay-vc-filter-btn" data-ay-action="filter">DSP: NONE</button>
<div class="ay-vc-hint">Interactive preview — click Video, Mic, Leave, or DSP</div>
</div>

<h1 class="ay-hero-heading">Telegram Voice &amp; Video Calls, <span class="ay-gradient-text">Reimagined</span></h1>
<p class="ay-hero-lead">
Pure-Python streaming engine for Telegram Groups &amp; Channels built with <strong>PyAV</strong>, <strong>NumPy Live DSP</strong>, <strong>1-RTT WebRTC ICE</strong>, and built-in <strong>YouTube (<code>yt_fast</code>) + JioSaavn</strong> extraction — up to <strong>15.4x faster</strong> import and <strong>6.25x faster</strong> YouTube playback than legacy stacks.
</p>

<div class="ay-cta-row">
<a class="ay-white-btn" href="getting-started/installation/">Get Started <span>&rarr;</span></a>
<a class="ay-glass-btn" href="api/client/">API Reference</a>
<a class="ay-glass-btn" href="guides/migration-from-pytgcalls/">PyTgCalls Migration</a>
<a class="ay-glass-btn" href="changelog/">Changelog v0.7.0</a>
</div>

<button type="button" class="ay-install-pill" data-ay-copy='pip install -U "aytgcalls[all]"'>
<span>$ pip install -U "aytgcalls[all]"</span>
<span class="ay-copy-tag" data-ay-copy-label>Copy</span>
</button>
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

## :material-code-braces: Start Like PyTgCalls — In Seconds

=== "AyClient (Recommended)"

    ```python
    from aytgcalls import AyClient, AyCreds, AudioFilter, VideoQuality, install_fast_loop

    install_fast_loop()
    client = AyClient(AyCreds.from_env(), bot=bot_client)
    await client.start()

    # Plays local files, YouTube queries/URLs, JioSaavn, HTTPS, or Telegram Messages
    await client.play(-1001234567890, "yt:Kesariya")
    await client.play_video(-1001234567890, "cover.jpg", quality=VideoQuality.HD_720p)

    # Real-time NumPy DSP + seeking + queue control without restarts
    await client.set_filter(-1001234567890, AudioFilter.EIGHT_D)
    await client.set_volume(-1001234567890, 125)
    await client.seek(-1001234567890, 60.0)
    await client.skip(-1001234567890)
    ```

=== "AyFac (Attach to Client)"

    ```python
    from pyrogram import Client
    from aytgcalls import AyFac

    user = Client("assistant", api_id=..., api_hash=..., session_string=...)
    calls = AyFac(user, bot=bot_client)

    await user.start()
    await calls.play(chat_id, "saavn:Kesariya")
    await calls.pause(chat_id)
    await calls.resume(chat_id)
    await calls.leave(chat_id)
    ```

=== "AyCall (Events & Callbacks)"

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

=== "Migrating from py-tgcalls?"

    ```python
    # py-tgcalls 3.x                          ->  aytgcalls 0.7.0
    # call_py = PyTgCalls(app)                 ->  calls = AyFac(app)
    # await call_py.start()                    ->  await app.start()
    # await call_py.play(c, MediaStream(...))  ->  await calls.play(c, "song.mp3")
    # await call_py.pause_stream(c)            ->  await calls.pause(c)
    # await call_py.change_volume_call(c, 80)  ->  await calls.set_volume(c, 80)
    # await call_py.leave_call(c)              ->  await calls.leave(c)
    ```

---

## :material-star-four-points: Core Capabilities

<div class="grid cards" markdown>

-   :material-lightning-bolt:{ .lg .middle } **In-Process PyAV & 1-RTT ICE**

    ---

    Decodes local audio in **`~2.2 ms`** without spawning FFmpeg, pre-warms DTLS certificates at startup, and finishes STUN nomination in 1 RTT (`~77 ms`).

    [:octicons-arrow-right-24: Architecture & Benchmarks](why-aytgcalls.md)

-   :material-waveform:{ .lg .middle } **7 Live NumPy DSP Filters**

    ---

    Switch `BASS_BOOST`, `EIGHT_D`, `NIGHTCORE`, `KARAOKE`, `SOFT`, `TREBLE_BOOST`, and `0–200%` `volume()` in real time with zero restarts.

    [:octicons-arrow-right-24: DSP Filters & Queue](guides/dsp-and-queue.md)

-   :material-youtube:{ .lg .middle } **Native `yt_fast` + `SaavnAPI`**

    ---

    Resolves `yt:...` via Innertube `TVHTML5` + warm Node solver (`~199 ms` URL) and `saavn:...` at 320 kbps (`~100 ms`), plus `aytube` fallback.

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

## :material-chart-timeline-variant: Live Benchmark Comparison

<div class="ay-visual-frame">
<img src="assets/comparison.svg" alt="aytgcalls vs py-tgcalls Feature & Benchmark Comparison"/>
</div>

!!! warning "Kurigram vs Pyrogram Namespace"
    `aytgcalls` depends on **`kurigram`** (which imports as `pyrogram` using Layer 234 TL schemas). Uninstall vanilla `pyrogram` or `pyrofork` before installing `aytgcalls`:
    ```bash
    pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls && pip install -U "aytgcalls[all]"
    ```
