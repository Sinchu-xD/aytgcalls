# Audio Streaming

`aytgcalls` handles every kind of audio input transparently through a single `.play()` call — decoding to Telegram's native **48 kHz stereo 16-bit PCM (20 ms frames = 3,840 bytes)** before encoding Opus at your configured bitrate.

---

## Supported Source Types

| Input | Example | How It Works |
|---|---|---|
| **Local file** | `"song.mp3"`, `Path("track.flac")` | Decoded in-process by **`PyAVDecoder`** (`~2.2 ms` first frame, zero FFmpeg spawn). |
| **HTTP / HTTPS URL** | `"https://cdn.example.com/song.mp4"` | Streamed through pooled IPv4 `aiohttp` into FFmpeg (`~35.6 ms` first frame) with resumable `Range` retries. |
| **YouTube query** | `"yt:Alone Alan Walker"`, `"youtube:Kesariya"` | Searched & resolved via `yt_fast` (Innertube + warm Node solver) with `aytube` & `yt-dlp` fallbacks. |
| **YouTube URL** | `"https://youtu.be/1-xGerv5FOk"` | Direct audio (`itag=251` Opus / `140` AAC) resolved in `~199–330 ms` using `cookies.txt`. |
| **JioSaavn query / URL** | `"saavn:Kesariya"`, `"https://jiosaavn.com/..."` | Resolved via `SaavnAPI` to 320 kbps `.mp4` streams in `~100 ms`. |
| **Plain song query** | `"Kesariya"` *(no file on disk)* | Automatically tries YouTube (`yt:Kesariya`) then JioSaavn (`saavn:Kesariya`). |
| **Telegram Message** | Pyrogram `Message` (voice, audio, video, document) | Downloaded via `TelegramDownloader` cleanly into temporary storage. |
| **Raw PCM** | `AudioSource(uri="-", kind=SourceKind.RAW_PCM)` + `send_frame()` | Push raw 48 kHz stereo s16le chunks directly without decoding. |

---

## Using `yt_fast`, `aytube`, and YouTube Cookies

For server IPs where YouTube asks for bot verification, provide Netscape `cookies.txt` via environment variable or file:

- `AYTUBE_COOKIES_FILE=/path/to/cookies.txt` (also checks `AYTG_COOKIES_FILE`, `YOUTUBE_COOKIES_FILE`, `./cookies.txt`, `~/.config/aytube/cookies.txt`).

Resolution pipeline:

1. **TTL Cache (`url_cache_ttl=900.0`s):** Instant `<0.1 ms` hit on repeated URLs/queries.
2. **`yt_fast` (`TVHTML5` + `SAPISIDHASH` + Warm Node Solver):** `~199 ms` per YouTube URL, `~360–564 ms` search+extract.
3. **`aytube` fallback:** Pure-Python extractor (`aytube>=2.1.2`).
4. **`yt-dlp` / `YouTubeMusic` fallback:** For non-YouTube sites (SoundCloud, Twitch, Vimeo, TikTok, etc.).

GoogleVideo CDN (`googlevideo.com`) may return temporary `403` responses for ~5 seconds on ad-monetized streams until token activation; [`HttpStreamReader`](../api/exceptions.md) automatically waits (`2.8s` -> `2.6s`) and resumes cleanly without failing the track.

---

## Seeking & Raw PCM Frames

```python title="seek_and_raw_pcm.py" linenums="1"
from aytgcalls import AudioSource, SourceKind

# Seek / jump during playback (local files AND HTTP URLs via Range)
await client.seek(chat_id, 75.0)
await client.forward(chat_id, 15.0)
await client.rewind(chat_id, 10.0)
await client.replay(chat_id)

# Push custom 48 kHz stereo s16le PCM bytes directly
await client.play(chat_id, AudioSource(uri="raw", kind=SourceKind.RAW_PCM))
await client.send_frame(chat_id, pcm_bytes_48khz_stereo_s16le)
```
