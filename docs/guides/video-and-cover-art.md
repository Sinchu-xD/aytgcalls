# Video & Cover Art Streaming

`aytgcalls` supports **synced H.264 video** alongside voice chat audio **and** **static image (PNG/JPG/WebP/BMP) cover-art streaming** — ideal for music bots displaying album art or radio banners directly inside Telegram VCs.

---

## Quick Usage

### 1. Audio + Video Together

```python title="play_video.py" linenums="1"
from aytgcalls import VideoQuality

await client.play(
    chat_id,
    "movie.mp4",
    video=True,
    video_quality=VideoQuality.HD_720p,  # or "720p", "1080p", "480p", "360p", "source"
)
```

### 2. Independent Video / Cover Art Overlay

Play audio separately (e.g. `saavn:Kesariya` or `yt:Alone`) while streaming a local MP4 or cover image:

```python title="cover_art_stream.py" linenums="1"
await client.play(chat_id, "saavn:Kesariya")
await client.play_video(chat_id, "album_art.jpg", quality=VideoQuality.HD_720p)

await client.pause_video(chat_id)
await client.resume_video(chat_id)
await client.stop_video(chat_id)  # stops video while audio keeps playing
```

---

## `VideoQuality` Presets

| Preset | Aliases | Resolution & FPS |
|---|---|---|
| `VideoQuality.LOW_360p` | `"360p"`, `"360"`, `"low"` | `640 × 360 @ 24 fps` |
| `VideoQuality.SD_480p` | `"480p"`, `"480"`, `"sd"` | `854 × 480 @ 30 fps` |
| `VideoQuality.HD_720p` | `"720p"`, `"720"`, `"hd"` *(default)* | `1280 × 720 @ 30 fps` |
| `VideoQuality.FHD_1080p` | `"1080p"`, `"1080"`, `"fhd"` | `1920 × 1080 @ 30 fps` |
| `VideoQuality.SOURCE` | `"source"`, `"original"`, `"max"` | Original source width/height/fps |

---

## How Telegram Video Negotiation & Bitrate Work

- **Dynamic H.264 Payload Type:** `aytgcalls` parses the exact `video/H264` RTP payload type returned by Telegram's SFU (`phone.joinGroupCall`, e.g., PT `104` vs `102`) rather than hardcoding a single PT.
- **In-Process `PyAVVideoDecoder`:** Decodes & scales to `yuv420p` without FFmpeg subprocess overhead, falling back to `FFmpegVideoProcess` if needed.
- **SFU Bitrate / Resolution Behaviour:** `aiortc`'s H.264 encoder operates between `500 kbps` and `3 Mbps` (`1 Mbps` default) and responds dynamically to Telegram SFU **RTCP REMB** congestion feedback. Additionally, YouTube's single-stream progressive formats (`itag=18` / `22`) cap at `360p`–`720p` (`1080p` on YouTube is video-only without embedded audio). For crispest results on Telegram VCs, `720p` (`HD_720p`) is the reliability sweet spot.
