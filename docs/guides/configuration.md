# Configuration & Tuning

Customize behavior via `CallConfig` (alias `AyConfig`) or `AYTGCALLS_*` environment variables:

```python title="config_tuning.py" linenums="1"
from aytgcalls import AyClient, AyConfig, AyCreds, install_fast_loop

install_fast_loop()  # installs uvloop on Linux/macOS

config = AyConfig.from_env(
    opus_bitrate=128_000,       # 6_000 .. 510_000 bps (96_000 default)
    in_process_decoder=True,    # PyAV local decode (~2.2 ms first audio)
    reuse_dtls_certificate=True,
    url_cache_ttl=900.0,
    prefetch_next=True,
    auto_join=True,
    auto_join_chat=True,
    auto_start=False,
    start_scheduled=False,
    default_join_as=None,       # None, "self", "channel", @username, or chat_id
    auto_leave=True,
    auto_leave_delay=3.0,
)

client = AyClient(AyCreds.from_env(), config=config)
```

---

## All `CallConfig` / `AyConfig` Fields

| Field | Default | Description |
|---|---|---|
| `ffmpeg_path` | `"ffmpeg"` | FFmpeg binary path (`AYTGCALLS_FFMPEG`) |
| `opus_bitrate` | `96_000` | Opus encoder bitrate (`6_000`–`510_000` bps, `AYTGCALLS_OPUS_BITRATE`) |
| `buffer_ms` | `400` | Ahead-of-sender PCM ring buffer capacity (`AYTGCALLS_BUFFER_MS`) |
| `prefetch_ms` | `100` | Initial PCM buffer fill before releasing audio (`AYTGCALLS_PREFETCH_MS`) |
| `volume` | `100` | Initial volume percent (`0`–`200`, `AYTGCALLS_VOLUME`) |
| `fetch_urls_with_python` | `False` | Force Python `aiohttp -> FFmpeg` pipe for all URLs (HTTPS already uses pooled pipe) |
| `http_headers` | `None` | Custom HTTP headers dict (`Referer`, `Cookie`, etc.) |
| `in_process_decoder` | `True` | Decode local audio/video in-process via PyAV |
| `url_cache_ttl` | `900.0` | TTL (seconds) for cached YouTube / JioSaavn resolved stream URLs |
| `prefetch_next` | `True` | Background pre-resolution for queued tracks |
| `ice_servers` | `()` | Optional STUN/TURN URLs (empty by default for Telegram ICE-lite SFU) |
| `connect_timeout` | `20.0` | Seconds before ICE/DTLS times out |
| `reuse_dtls_certificate` | `True` | Cache DTLS certificate across joins |
| `auto_join` | `True` | Calling `play()` automatically joins the call if disconnected |
| `auto_join_chat` | `True` | Auto-join missing group/channel via username or `bot` invite link |
| `auto_start` | `False` | Auto-create VC / channel live stream if none is active |
| `start_scheduled` | `False` | Automatically start scheduled calls when joining |
| `default_join_as` | `None` | Default `join_as` peer |
| `auto_leave` | `True` | Automatically leave VC after queue finishes |
| `auto_leave_delay` | `3.0` | Grace period (s) before auto-leaving after queue finishes |
| `download_dir` | `None` | Directory for downloaded Telegram voice/audio messages |
| `keepalive_interval` | `10.0` | Seconds between `phone.CheckGroupCall` pings |
| `join_muted` | `False` | Join call muted (`True` for listener mode) |
| `auto_reconnect` | `True` | Reconnect with exponential backoff if transport or SFU drops |
| `reconnect_max_attempts` | `8` | Max reconnect attempts |
| `reconnect_initial_delay` | `1.0` | Initial backoff seconds |
| `reconnect_max_delay` | `30.0` | Max backoff seconds |
| `reconnect_jitter` | `0.3` | Random jitter fraction for backoff |
| `debug_signaling` | `False` | Log raw JSON signaling payloads (`AYTGCALLS_DEBUG=1`) |
