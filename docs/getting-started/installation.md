# Installation

## System Dependencies

`aytgcalls` requires **FFmpeg** (for network URL streaming & fallback decoding), **libopus**, and optionally **Node.js** (for ultra-fast YouTube `yt_fast` challenge solving):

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

## Python Package Installation

Recommended clean install (removes conflicting Pyrogram forks automatically):

```bash
pip uninstall -y pyrogram pyrofork tgcalls py-tgcalls pytgcalls
pip install -U "aytgcalls[all]"
```

### Optional Extras

| Command | Includes |
|---|---|
| `pip install aytgcalls` | Core engine (`kurigram`, `aiortc`, `av`, `aiohttp`, `numpy`) |
| `pip install "aytgcalls[fast]"` | Adds `tgcrypto` AES acceleration + `uvloop` (Linux/macOS) |
| `pip install "aytgcalls[aytube]"` | Adds `aytube` + `yt-dlp-ejs` for fast native YouTube streaming |
| `pip install "aytgcalls[saavn]"` | Adds `SaavnAPI` for `saavn:` 320 kbps JioSaavn search & streams |
| `pip install "aytgcalls[all]"` | Installs all of the above + `YouTubeMusic` fallback |

---

## Verify Your Environment

```python
import aytgcalls
from aytgcalls import install_fast_loop

print("aytgcalls:", aytgcalls.__version__)
print("uvloop enabled:", install_fast_loop())
```
