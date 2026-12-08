---
title: Changelog
---

<div class="ay-subhero">
<div class="ay-subhero-pill"><span class="ay-vc-live-dot"></span> Release Timeline · v0.1.0 &rarr; v0.7.0</div>
<h1 class="ay-subhero-title">Complete <span class="ay-gradient-text">Release History</span></h1>
<p class="ay-subhero-desc">
Every milestone of <strong>aytgcalls</strong> from initial pure-Python WebRTC audio (<code>0.1.0</code>) to in-process PyAV, live NumPy DSP, Layer 234 Channel streams, and <code>yt_fast</code> (<code>0.7.0</code>).
</p>
</div>

---

## [0.7.0] — In-Process Engine, Channel Streams & Hyper-Speed Optimizations

### Added
- **In-Process `PyAV` Engine & `PcmRingBuffer`:** Eliminates FFmpeg subprocess spawn latency on local audio (`~2.23 ms` first audio frame) and decodes synced H.264/image cover art in memory (`PyAVVideoDecoder`).
- **Live Vectorized NumPy DSP (`AudioFilter`):** Zero-restart real-time presets — `NONE`, `BASS_BOOST`, `TREBLE_BOOST`, `EIGHT_D`, `KARAOKE`, `SOFT`, `NIGHTCORE` — plus vectorized `0–200%` `volume()`.
- **Telegram Layer 234 Channels & Moderation:** Full channel live stream support (`join_as="channel"`, `linked=True` `/chplay`), `auto_start`, `start_scheduled`, `send_call_message()`, `raise_hand()`, `toggle_recording()`, `toggle_settings()`, `export_invite()`, `get_participants()`, `discard_call()`.
- **Assistant Auto-Join:** Automatic bot-assisted group/channel joining via invite link or public `@username` inside `play()` with join-request auto-approval (`ensure_assistant_in_chat`).
- **Native `yt_fast` Extractor (`aytgcalls/media/yt_fast.py`):** Direct YouTube Innertube (`youtubei/v1/search` & `TVHTML5`) + Netscape `SAPISIDHASH` cookie auth + cached `yt-dlp-ejs` preprocessed solver with a warm persistent Node worker (`~199–377 ms` URL extraction vs multi-second `yt-dlp` spawns).
- **Raw PCM Streaming:** `send_frame(chat_id, pcm)` for custom 48 kHz stereo PCM audio producers.
- **`Why aytgcalls?` & Full Docs Site:** Added `WHY_AYTGCALLS.md`, `CHANGELOG.md`, and complete MkDocs Material documentation (`mkdocs.yml`, `docs/`).

### Performance & Reliability Fixes
- **1-RTT Aggressive ICE Nomination:** Passes `ice_lite=False` to `aioice` so `USE-CANDIDATE` runs on the initial STUN check (`~77 ms` ICE vs `~172 ms`), paired with cached DTLS certificates pre-warmed at factory startup.
- **`DiscoveredCall` Cache + Auto-Retry:** Eliminates redundant `get_chat_member` and `phone.GetGroupCall` RTTs and caches active call discovery per chat with automatic `GROUPCALL_INVALID` invalidation & retry.
- **Parallel Join + Media Resolution:** `GroupCall.play()` overlaps VC signaling with YouTube/JioSaavn source resolution via `asyncio.gather()`.
- **Pooled IPv4 HTTPS Streaming & `googlevideo` 403 Retry:** Routes HTTPS audio directly through a shared IPv4 `aiohttp -> FFmpeg` pipe (`~35.6 ms` first frame) with resumable `Range` retries and `403` activation retry (`2.8s` -> `2.6s`).
- **Live Edge-Case Fixes:** Dynamic SFU H.264 payload type negotiation, positional `AyClient(AyCreds.from_env())` constructor support, queued track pre-resolution, `CallStats` snapshot copying, and keepalive task self-cancellation fix.

---

## [0.6.0] — `aytube` & `SaavnAPI` Integration (`2026-10-02`)

### Added
- Native integration with `aytube` for pure-Python YouTube URL/search resolution (`yt:` / `youtube:`) and `SaavnAPI` (`saavn:`) for 320 kbps JioSaavn streams.
- Pre-bundled `yt_dlp` EJS JavaScript runtime detection and fallback improvements.

### Fixed
- Fixed video decoding pipeline issues across streams and improved repository URLs & SEO package metadata.

---

## [0.5.0] — Participant Management & Queue Controls (`2026-08-24`)

### Added
- Live call participant retrieval (`get_participants`) across users, channels, and chats.
- Call title inspection & updates (`set_title`).
- Queue mutation commands: `remove(index)`, `move(source_index, target_index)`, `shuffle()`, and `clear_queue()`.

### Changed
- Package lint/type cleanup and comprehensive README overhaul.

---

## [0.4.0] — Direct Stream Hardening & `YouTubeMusic` (`2026-08-24`)

### Added
- Support for `YouTubeMusic` direct stream extraction.

### Fixed
- Strict rejection of `.m3u8` / `.mpd` HLS/DASH manifests so players never fall back to broken manifest URLs during direct audio playback.

---

## [0.3.0] — Packaging & Metadata Polish (`2026-08-24`)

### Changed
- Cleaned dependency specifications and `pyproject.toml` packaging metadata for smooth installation across Python 3.10+.

---

## [0.2.0] — Unified `AyClient` API & Synced Video (`2026-08-24`)

### Added
- **`AyClient` All-in-One Entrypoint:** Manages Kurigram user sessions, multi-chat factories, playback, and shutdown from one object (`async with AyClient(...)`).
- **Video Support:** Added synced H.264 video streaming (`play(..., video=True)`, `play_video()`, `VideoQuality`).
- **YouTube Extraction & HTTP `Range` Seeking:** Built-in URL resolution and fast `seek()` / `forward()` / `rewind()` using HTTP byte-range headers.

### Changed
- Set `fetch_urls_with_python=False` as default config option and updated project metadata.

---

## [0.1.0] — Initial Release (`2026-08`)

### Added
- First release of **aytgcalls**: pure-Python Telegram group voice chat streaming built on **Kurigram** (MTProto Layer 234) and **aiortc / aioice** (WebRTC ICE/DTLS-SRTP + Opus 48 kHz stereo).
- Automatic high-level ergonomics: `AyCall` (`GroupCall`), `AyFac` (`GroupCallFactory`), automatic join/leave, `PcmStreamTrack` 20 ms clock pacer with silence continuity, and `PcmRingBuffer`.
- Update router for `UpdateGroupCall` / `UpdateGroupCallParticipants` events, numpy-free PCM gain helpers, and full initial unit test suite.
