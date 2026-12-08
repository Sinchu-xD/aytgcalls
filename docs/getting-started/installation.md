---
title: Installation
---

<div class="ay-subhero">
<div class="ay-subhero-pill"><span class="ay-vc-live-dot"></span> Getting Started · Pure Python Wheels · No C++ Build Required</div>
<h1 class="ay-subhero-title">Install <span class="ay-gradient-text">aytgcalls</span> in 60 Seconds</h1>
<p class="ay-subhero-desc">
Zero CMake/compiler pain. Prebuilt <code>PyAV</code>, <code>NumPy</code>, and <code>aiortc</code> wheels run straight out of the box on Linux, macOS, and Windows (Python 3.10+).
</p>
<button type="button" class="ay-install-pill" data-ay-copy='pip install -U "aytgcalls[all]"'>
<span>$ pip install -U "aytgcalls[all]"</span>
<span class="ay-copy-tag" data-ay-copy-label>Copy</span>
</button>
</div>

---

## <span class="ay-step-badge">1</span> System Dependencies

`aytgcalls` requires **FFmpeg** (for network URL streaming & fallback decoding), **libopus**, and optionally **Node.js** (for ultra-fast YouTube `yt_fast` challenge solving):

<div class="grid cards" markdown>

-   :material-waveform:{ .lg .middle } **FFmpeg**

    Used for HTTPS piping, video muxing fallback, and stream seek/transcode paths.

-   :material-speaker-wireless:{ .lg .middle } **libopus**

    Hardware/native Opus codec library powering 48 kHz stereo Telegram audio frames.

-   :material-nodejs:{ .lg .middle } **Node.js *(Optional)***

    Runs the warm persistent YouTube `yt_fast` challenge solver (`~0.5 ms` per track).

</div>

=== "Ubuntu / Debian"

    ```bash
    sudo apt update
    sudo apt install -y ffmpeg libopus0 nodejs
    ```

=== "Fedora / RHEL"

    ```bash
    sudo dnf install -y ffmpeg opus nodejs
    ```

=== "macOS (Homebrew)"

    ```bash
    brew install ffmpeg opus node
    ```

---

## <span class="ay-step-badge">2</span> Python Package Installation

Recommended clean install (removes conflicting Pyrogram forks automatically):

```bash title="install.sh" linenums="1"
pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls
pip install -U "aytgcalls[all]"
```

### Choose Your Extra Bundle

| Command | Includes |
|---|---|
| `pip install aytgcalls` | Core engine (`kurigram`, `aiortc`, `av`, `aiohttp`, `numpy`) |
| `pip install "aytgcalls[fast]"` | Adds `tgcrypto` AES acceleration + `uvloop` (Linux/macOS) |
| `pip install "aytgcalls[aytube]"` | Adds `aytube` + `yt-dlp-ejs` for fast native YouTube streaming |
| `pip install "aytgcalls[saavn]"` | Adds `SaavnAPI` for `saavn:` 320 kbps JioSaavn search & streams |
| `pip install "aytgcalls[all]"` | Installs all of the above + `YouTubeMusic` fallback |

---

## <span class="ay-step-badge">3</span> Verify Your Environment

```python title="verify_install.py" linenums="1"
import aytgcalls
from aytgcalls import install_fast_loop

print("aytgcalls:", aytgcalls.__version__)
print("uvloop enabled:", install_fast_loop())
```

---

## Next Steps

<div class="grid cards" markdown>

-   :material-key-variant:{ .lg .middle } **Session & Authentication**

    Generate your assistant `STRING_SESSION` safely and configure `AyCreds.from_env()`.

    [:octicons-arrow-right-24: Configure Session & Auth](session-and-auth.md)

-   :material-music-circle:{ .lg .middle } **Audio Streaming Guide**

    Play local files, YouTube (`yt_fast`), JioSaavn, HTTPS URLs, and raw PCM frames.

    [:octicons-arrow-right-24: Start Streaming Audio](../guides/audio-streaming.md)

</div>
