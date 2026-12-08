# Types, Enums & Constants

All public types are exported cleanly from `aytgcalls` (with concise `Ay*` aliases included).

---

## Constants

| Name | Value | Notes |
|---|---|---|
| `SAMPLE_RATE` | `48_000` | 48 kHz Opus / PCM sample rate |
| `CHANNELS` | `2` | Stereo audio |
| `SAMPLE_WIDTH` | `2` | 16-bit signed little-endian (`s16le`) |
| `FRAME_MS` | `20` | 20 ms per audio frame |
| `SAMPLES_PER_FRAME` | `960` | Samples per channel per frame |
| `BYTES_PER_FRAME` | `3_840` | Raw PCM bytes per 20 ms stereo frame |

---

## Enums

### `AudioQuality` (`AyAudioQuality`)
- `LOW` = `48_000` bps
- `MEDIUM` = `64_000` bps
- `HIGH` = `96_000` bps *(default)*
- `STUDIO` = `128_000` bps
- Helper: `AudioQuality.from_any(value)`

### `VideoQuality` (`AyVideoQuality`)
- `LOW_360p` = `(640, 360, 24)`
- `SD_480p` = `(854, 480, 30)`
- `HD_720p` = `(1280, 720, 30)` *(default)*
- `FHD_1080p` = `(1920, 1080, 30)`
- `SOURCE` = `(0, 0, 0)` *(original resolution passthrough)*
- Properties: `.width`, `.height`, `.fps`, `.scale_str`
- Helper: `VideoQuality.from_any(value)` (`"720p"`, `"1080p"`, `"source"`, ...)

### `AudioFilter` (`AyFilter`)
- `NONE`, `BASS_BOOST`, `TREBLE_BOOST`, `EIGHT_D`, `KARAOKE`, `SOFT`, `NIGHTCORE`
- Helper: `AudioFilter.from_any(value)`

### `LoopMode` (`AyLoop`)
- `OFF` (`"off"`), `TRACK` (`"track"`), `QUEUE` (`"queue"`), `TIMES` (`"times"`)
- Helper: `LoopMode.from_any(value)` (accepts strings, bools, or integer repeat counts)

### `PlaybackState` (`AyState`)
- `IDLE`, `PLAYING`, `PAUSED`, `STOPPED`

### `SourceKind` (`AyKind`)
- `FILE`, `URL`, `RAW_PCM`

### `StreamEndReason` (`AyEndReason`)
- `COMPLETED`, `SKIPPED`, `STOPPED`, `ERROR`

### `DisconnectReason` (`AyDisconnectReason`)
- `REQUESTED`, `QUEUE_FINISHED`, `CALL_ENDED`, `KICKED`, `TRANSPORT_FAILED`, `SFU_TIMEOUT`

---

## Dataclasses

### `AudioSource` (`AySource`)
Frozen dataclass representing a validated playback item (`uri`, `kind`, `title`, `ffmpeg_input_args`, `start_at`, `byte_offset`, `id`, `.display_name`, `.from_any(value)`).

### `TrackInfo` (`AyTrack`)
Snapshot returned by `now_playing(chat_id)`:
- Fields: `source`, `state`, `position`, `duration`, `volume`, `loop`, `queued`, `is_live`
- Properties & helpers: `.title`, `.progress`, `.format_time(seconds)`, `.progress_bar(width=20)`, `str(info)`

### `CallStats` (`AyStats`)
Telemetry snapshot returned by `await get_stats(chat_id)`:
- Fields: `packets_sent`, `bytes_sent`, `frames_encoded`, `frames_silence`, `underruns`, `ice_state`, `dtls_state`, `join_ms`, `first_audio_ms`
- Method: `.as_dict()`

### `TelegramCredentials` (`AyCreds`)
`api_id`, `api_hash`, `session_string`, `bot_token`, `.from_env(prefix="")`, `.is_complete`, `.require()`
