"""Ultra-fast pure-Python + persistent Node YouTube search & stream extractor.

Bypasses multi-second ``yt-dlp`` subprocess startup and multi-client probing by:

1. Querying YouTube Innertube ``youtubei/v1/search`` & ``TVHTML5`` ``youtubei/v1/player``
   over a persistent IPv4 ``aiohttp`` TLS pool with ``SAPISIDHASH`` cookie auth.
2. Caching the preprocessed player cipher/n-challenge solver to disk once per player
   revision (via ``yt-dlp-ejs`` or cached ``challenge-solver`` assets).
3. Evaluating ``sig`` and ``n`` challenges in ~0.5 ms through a warm persistent Node
   worker instead of re-parsing a 2.6 MB player AST on every track.
"""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import hashlib
import http.cookiejar
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

logger = logging.getLogger("media.yt_fast")

__all__ = [
    "close_fast_yt_resources",
    "extract_video_id",
    "fast_youtube_extract",
    "fast_youtube_search",
]

_YT_ORIGIN = "https://www.youtube.com"
_TV_USER_AGENT = (
    "Mozilla/5.0 (SMART-TV; Linux; Tizen 2.4.0) AppleWebKit/538.1 "
    "(KHTML, like Gecko) Version/2.4.0 TV Safari/538.1"
)
_WEB_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
)
_TV_CLIENT_VERSION = "5.20260707"
_WEB_CLIENT_VERSION = "2.20260708.00.00"
_PLAYER_CACHE_TTL = 6 * 3600.0
_CACHE_DIR = Path(os.path.expanduser("~/.cache/aytgcalls"))
_VIDEO_ID_RE = re.compile(
    r"(?:v=|/shorts/|/live/|/embed/|youtu\.be/)([A-Za-z0-9_-]{11})"
)

# Per-loop HTTP session cache so multi-loop test suites never reuse a closed loop's session.
_HTTP_SESSIONS: dict[int, tuple[Any, Any]] = {}
_COOKIE_CACHE: dict[str, tuple[int, str, str, str | None]] = {}
_PLAYER_MEM_CACHE: dict[str, Any] | None = None
_NODE_SOLVER_LOCK = threading.Lock()
_NODE_WORKER: tuple[subprocess.Popen[bytes], str, str] | None = None  # (proc, prep_hash, prep_path)


def _ensure_cache_dir() -> str:
    os.makedirs(_CACHE_DIR, exist_ok=True)
    return str(_CACHE_DIR)


def _read_disk_player_cache(cache_file: Path, now: float) -> dict[str, Any] | None:
    if not os.path.isfile(cache_file):
        return None
    try:
        with open(cache_file, encoding="utf-8") as fp:
            disk: dict[str, Any] = json.load(fp)
        if (
            now - float(disk.get("saved_at", 0.0)) < _PLAYER_CACHE_TTL
            and disk.get("preprocessed_player")
            and disk.get("sts")
        ):
            return disk
    except Exception:
        pass
    return None


def _write_disk_player_cache(cache_file: Path, record: dict[str, Any]) -> None:
    try:
        _ensure_cache_dir()
        tmp_cache = f"{cache_file}.tmp"
        with open(tmp_cache, "w", encoding="utf-8") as fp:
            json.dump(record, fp)
        os.replace(tmp_cache, cache_file)
    except Exception as exc:
        logger.debug("Could not persist TV player cache: %s", exc)


def _write_prep_js_file(prep_hash: str, preprocessed_player: str) -> str:
    cache_dir = _ensure_cache_dir()
    prep_file = os.path.join(cache_dir, f"prep_{prep_hash}.js")
    if not os.path.isfile(prep_file):
        with open(prep_file, "w", encoding="utf-8") as fp:
            fp.write(preprocessed_player)
    return prep_file


def _stop_node_worker(*, remove_file: bool = False) -> None:
    global _NODE_WORKER
    if _NODE_WORKER is None:
        return
    proc, _, prep_path = _NODE_WORKER
    _NODE_WORKER = None
    with contextlib.suppress(Exception):
        if proc.stdin is not None:
            proc.stdin.close()
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=1.0)
    if remove_file:
        with contextlib.suppress(OSError):
            os.unlink(prep_path)


async def close_fast_yt_resources() -> None:
    """Close cached HTTP sessions and any warm Node solver."""
    loop = asyncio.get_running_loop()
    loop_id = id(loop)
    entry = _HTTP_SESSIONS.pop(loop_id, None)
    if entry is not None:
        _, session = entry
        if not session.closed:
            with contextlib.suppress(Exception):
                await session.close()
    with _NODE_SOLVER_LOCK:
        _stop_node_worker()


def _atexit_cleanup() -> None:
    with _NODE_SOLVER_LOCK:
        _stop_node_worker()


atexit.register(_atexit_cleanup)


def extract_video_id(url: str) -> str | None:
    """Extract an 11-character YouTube video ID from ``url``."""
    match = _VIDEO_ID_RE.search(url)
    if match:
        return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url.strip()):
        return url.strip()
    return None


async def _get_session() -> Any:
    import aiohttp

    loop = asyncio.get_running_loop()
    loop_id = id(loop)
    entry = _HTTP_SESSIONS.get(loop_id)
    if entry is not None:
        cached_loop, session = entry
        if not session.closed and cached_loop is loop:
            return session
    connector = aiohttp.TCPConnector(family=socket.AF_INET, limit=32, ttl_dns_cache=300)
    timeout = aiohttp.ClientTimeout(total=15.0, connect=8.0)
    session = aiohttp.ClientSession(connector=connector, timeout=timeout)
    _HTTP_SESSIONS[loop_id] = (loop, session)
    return session


def _load_cookies(cookies_file: str | None) -> tuple[str, str, str | None]:
    """Return ``(cookie_header, sapisid, visitor_id)`` from Netscape ``cookies_file``."""
    if not cookies_file or not os.path.isfile(cookies_file):
        return "", "", None
    try:
        mtime_ns = os.stat(cookies_file).st_mtime_ns
    except OSError:
        return "", "", None
    cached = _COOKIE_CACHE.get(cookies_file)
    if cached is not None and cached[0] == mtime_ns:
        return cached[1], cached[2], cached[3]

    cj = http.cookiejar.MozillaCookieJar()
    try:
        cj.load(cookies_file, ignore_discard=True, ignore_expires=True)
    except Exception as exc:
        logger.debug("Could not load cookies from %s: %s", cookies_file, exc)
        return "", "", None

    pairs: list[str] = []
    cmap: dict[str, str] = {}
    for cookie in cj:
        if cookie.value:
            cmap[cookie.name] = cookie.value
            pairs.append(f"{cookie.name}={cookie.value}")

    cookie_hdr = "; ".join(pairs)
    sapisid = (
        cmap.get("SAPISID")
        or cmap.get("__Secure-3PAPISID")
        or cmap.get("__Secure-1PAPISID")
        or ""
    )
    visitor_id = cmap.get("VISITOR_INFO1_LIVE")
    _COOKIE_CACHE[cookies_file] = (mtime_ns, cookie_hdr, sapisid, visitor_id)
    return cookie_hdr, sapisid, visitor_id


def _build_sapisidhash(sapisid: str) -> str:
    if not sapisid:
        return ""
    ts = str(int(time.time()))
    digest = hashlib.sha1(f"{ts} {sapisid} {_YT_ORIGIN}".encode()).hexdigest()
    return f"SAPISIDHASH {ts}_{digest}"


def _load_ejs_bundle() -> tuple[str, str] | None:
    """Load ``(lib_js, core_js)`` from ``yt_dlp_ejs`` or cached challenge-solver files."""
    try:
        import yt_dlp_ejs.yt.solver as ejs_solver

        return str(ejs_solver.lib()), str(ejs_solver.core())
    except Exception:
        pass

    lib_path = Path(os.path.expanduser("~/.cache/yt-dlp/challenge-solver/lib.json"))
    if not lib_path.is_file():
        return None
    try:
        import importlib.util

        spec = importlib.util.find_spec("yt_dlp")
        if spec is None or spec.origin is None:
            return None
        core_path = (
            Path(spec.origin).parent
            / "extractor"
            / "youtube"
            / "jsc"
            / "_builtin"
            / "vendor"
            / "yt.solver.core.js"
        )
        if not core_path.is_file():
            return None
        lib_data = json.loads(lib_path.read_text("utf-8"))
        lib_js = str(lib_data["data"]["code"])
        core_js = core_path.read_text("utf-8")
        return lib_js, core_js
    except Exception as exc:
        logger.debug("Could not load fallback EJS bundle: %s", exc)
        return None


async def _ensure_preprocessed_player(
    session: Any,
    *,
    cookie_hdr: str,
    force_refresh: bool = False,
) -> dict[str, Any] | None:
    """Return ``{js_path, sts, preprocessed_player, prep_hash}`` using memory/disk cache."""
    global _PLAYER_MEM_CACHE
    now = time.time()
    cache_file = _CACHE_DIR / "yt_tv_solver.json"

    if not force_refresh and _PLAYER_MEM_CACHE is not None:
        if now - float(_PLAYER_MEM_CACHE.get("saved_at", 0.0)) < _PLAYER_CACHE_TTL:
            return _PLAYER_MEM_CACHE

    if not force_refresh:
        disk = _read_disk_player_cache(cache_file, now)
        if disk is not None:
            _PLAYER_MEM_CACHE = disk
            return disk

    node_bin = shutil.which("node")
    bundle = _load_ejs_bundle()
    if node_bin is None or bundle is None:
        return None
    lib_js, core_js = bundle

    hdrs: dict[str, str] = {"User-Agent": _TV_USER_AGENT}
    if cookie_hdr:
        hdrs["Cookie"] = cookie_hdr
    async with session.get(f"{_YT_ORIGIN}/tv", headers=hdrs) as resp:
        if resp.status != 200:
            return None
        html = await resp.text()
    match_js = re.search(r'"jsUrl"\s*:\s*"([^"]+)"', html)
    if not match_js:
        return None
    js_path = match_js.group(1)

    async with session.get(f"{_YT_ORIGIN}{js_path}", headers={"User-Agent": _TV_USER_AGENT}) as resp:
        if resp.status != 200:
            return None
        player_js = await resp.text()
    match_sts = re.search(r"signatureTimestamp:(\d+)", player_js)
    if not match_sts:
        return None
    sts = int(match_sts.group(1))

    script_code = (
        f"{lib_js}\n"
        "const _deps = (lib && lib.lib) || lib;\n"
        "Object.assign(globalThis, _deps);\n"
        'const _M = require("module"), _origLoad = _M._load;\n'
        '_M._load = function(req, ...rest) { if (req === "meriyah" || req === "astring") return _deps[req]; return _origLoad.call(this, req, ...rest); };\n'
        f"{core_js}\n"
        'const _fs = require("fs");'
        'const _inp = JSON.parse(_fs.readFileSync(0, "utf8"));'
        'const _fn = typeof jsc === "function" ? jsc : jsc.default;'
        "process.stdout.write(JSON.stringify(_fn(_inp)));"
    )
    payload = json.dumps(
        {"type": "player", "player": player_js, "requests": [], "output_preprocessed": True}
    ).encode("utf-8")

    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(script_code)
        tf_path = tf.name
    try:
        proc = await asyncio.create_subprocess_exec(
            node_bin,
            tf_path,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(payload), timeout=15.0)
        if proc.returncode != 0 or not stdout:
            logger.debug("Node preprocess failed: %s", stderr.decode("utf-8", "replace")[:200])
            return None
        parsed = json.loads(stdout.decode("utf-8"))
        preprocessed = parsed.get("preprocessed_player")
        if not preprocessed:
            return None
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tf_path)

    prep_hash = hashlib.sha256(preprocessed.encode("utf-8")).hexdigest()[:16]
    record: dict[str, Any] = {
        "js_path": js_path,
        "sts": sts,
        "preprocessed_player": preprocessed,
        "prep_hash": prep_hash,
        "saved_at": now,
    }
    _PLAYER_MEM_CACHE = record
    _write_disk_player_cache(cache_file, record)
    return record


def _solve_challenges_sync(
    node_bin: str,
    preprocessed_player: str,
    prep_hash: str,
    sig: str | None,
    n_val: str | None,
) -> tuple[str | None, str | None] | None:
    global _NODE_WORKER
    with _NODE_SOLVER_LOCK:
        if _NODE_WORKER is not None:
            proc, cached_hash, _ = _NODE_WORKER
            if proc.poll() is not None or cached_hash != prep_hash:
                _stop_node_worker(remove_file=(cached_hash != prep_hash))

        if _NODE_WORKER is None:
            prep_file = _write_prep_js_file(prep_hash, preprocessed_player)
            worker_js = (
                'const fs=require("fs"),rl=require("readline");'
                'const _r={n:null,sig:null};'
                'Function("_result",fs.readFileSync(process.argv[1],"utf8"))(_r);'
                'rl.createInterface({input:process.stdin}).on("line",line=>{'
                "try{const i=JSON.parse(line);"
                "process.stdout.write(JSON.stringify({sig:i.s&&_r.sig?_r.sig(i.s):null,"
                'n:i.n&&_r.n?_r.n(i.n):null})+"\\n");}'
                'catch(e){process.stdout.write(JSON.stringify({err:String(e)})+"\\n");}'
                "});"
            )
            proc = subprocess.Popen(
                [node_bin, "-e", worker_js, prep_file],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            _NODE_WORKER = (proc, prep_hash, prep_file)

        proc, _, _ = _NODE_WORKER
        assert proc.stdin is not None and proc.stdout is not None
        req_line = (json.dumps({"s": sig, "n": n_val}) + "\n").encode("utf-8")
        try:
            proc.stdin.write(req_line)
            proc.stdin.flush()
            raw_line = proc.stdout.readline()
            if not raw_line:
                _stop_node_worker()
                return None
            out = json.loads(raw_line.decode("utf-8"))
            if "err" in out:
                logger.debug("Node solver error: %s", out["err"])
                return None
            return out.get("sig"), out.get("n")
        except Exception as exc:
            logger.debug("Node solver I/O error: %s", exc)
            _stop_node_worker()
            return None


async def _solve_challenges(
    preprocessed_player: str,
    prep_hash: str,
    sig: str | None,
    n_val: str | None,
) -> tuple[str | None, str | None] | None:
    """Evaluate ``(sig, n)`` in a warm loop-independent Node worker (~0.5 ms per call)."""
    if sig is None and n_val is None:
        return None, None
    node_bin = shutil.which("node")
    if node_bin is None:
        return None
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None, _solve_challenges_sync, node_bin, preprocessed_player, prep_hash, sig, n_val
    )


def _select_format(formats: list[dict[str, Any]], *, audio_only: bool) -> dict[str, Any] | None:
    playable = [
        fmt
        for fmt in formats
        if fmt.get("url") or fmt.get("signatureCipher") or fmt.get("cipher")
    ]
    if not playable:
        return None
    if audio_only:
        audio_only_fmts = [
            fmt for fmt in playable if str(fmt.get("mimeType", "")).startswith("audio/")
        ]
        if audio_only_fmts:
            def _audio_score(fmt: dict[str, Any]) -> tuple[int, int]:
                mime = str(fmt.get("mimeType", ""))
                is_opus = 1 if "opus" in mime else 0
                return (is_opus, int(fmt.get("bitrate") or 0))

            return max(audio_only_fmts, key=_audio_score)
        return max(playable, key=lambda f: int(f.get("bitrate") or 0))

    # For video playback, prefer muxed progressive streams (has both video and audio), else highest bitrate.
    muxed = [
        fmt
        for fmt in playable
        if str(fmt.get("mimeType", "")).startswith("video/")
        and ("mp4a" in str(fmt.get("mimeType", "")) or fmt.get("audioQuality"))
    ]
    pool = muxed or playable
    return max(pool, key=lambda f: (int(f.get("height") or 0), int(f.get("bitrate") or 0)))


async def _fetch_oembed_title(session: Any, video_id: str) -> str | None:
    try:
        async with session.get(
            f"{_YT_ORIGIN}/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json",
            headers={"User-Agent": _WEB_USER_AGENT},
        ) as resp:
            if resp.status == 200:
                meta = await resp.json()
                title = meta.get("title")
                return str(title) if title else None
    except Exception:
        pass
    return None


async def fast_youtube_extract(
    url_or_id: str,
    *,
    audio_only: bool = True,
    cookies_file: str | None = None,
    include_title: bool = True,
) -> tuple[str, str | None] | None:
    """Resolve ``(direct_stream_url, title)`` via ``TVHTML5`` + persistent Node solver."""
    video_id = extract_video_id(url_or_id)
    if not video_id:
        return None
    if shutil.which("node") is None or _load_ejs_bundle() is None:
        return None

    session = await _get_session()
    cookie_hdr, sapisid, visitor_id = _load_cookies(cookies_file)
    auth = _build_sapisidhash(sapisid)
    title_task: asyncio.Task[str | None] | None = (
        asyncio.create_task(_fetch_oembed_title(session, video_id))
        if include_title
        else None
    )

    try:
        for attempt in range(2):
            player_meta = await _ensure_preprocessed_player(
                session, cookie_hdr=cookie_hdr, force_refresh=(attempt > 0)
            )
            if player_meta is None:
                return None

            sts = int(player_meta["sts"])
            body: dict[str, Any] = {
                "context": {
                    "client": {
                        "clientName": "TVHTML5",
                        "clientVersion": _TV_CLIENT_VERSION,
                        "deviceMake": "Samsung",
                        "deviceModel": "UKS9800",
                        "userAgent": _TV_USER_AGENT,
                        "osName": "Tizen",
                        "osVersion": "2.4.0",
                        "hl": "en",
                        "timeZone": "UTC",
                        "utcOffsetMinutes": 0,
                    }
                },
                "videoId": video_id,
                "playbackContext": {
                    "contentPlaybackContext": {
                        "html5Preference": "HTML5_PREF_WANTS",
                        "signatureTimestamp": sts,
                    }
                },
                "contentCheckOk": True,
                "racyCheckOk": True,
            }
            headers: dict[str, str] = {
                "User-Agent": _TV_USER_AGENT,
                "Origin": _YT_ORIGIN,
                "X-Origin": _YT_ORIGIN,
                "X-Youtube-Client-Name": "7",
                "X-Youtube-Client-Version": _TV_CLIENT_VERSION,
                "X-Goog-Authuser": "0",
            }
            if cookie_hdr:
                headers["Cookie"] = cookie_hdr
            if auth:
                headers["Authorization"] = auth
            if visitor_id:
                headers["X-Goog-Visitor-Id"] = visitor_id

            try:
                async with session.post(
                    f"{_YT_ORIGIN}/youtubei/v1/player?prettyPrint=false",
                    json=body,
                    headers=headers,
                ) as resp:
                    if resp.status != 200:
                        return None
                    data = await resp.json()
            except Exception as exc:
                logger.debug("fast TVHTML5 player request failed: %s", exc)
                return None

            playability = data.get("playabilityStatus", {})
            if playability.get("status") != "OK":
                if attempt == 0:
                    continue
                return None

            streaming = data.get("streamingData", {})
            all_formats = list(streaming.get("formats", [])) + list(
                streaming.get("adaptiveFormats", [])
            )
            best = _select_format(all_formats, audio_only=audio_only)
            if best is None:
                if attempt == 0:
                    continue
                return None

            cipher_raw = best.get("signatureCipher") or best.get("cipher")
            if cipher_raw:
                parts = urllib.parse.parse_qs(cipher_raw)
                base_url = parts.get("url", [""])[0]
                sig_in: str | None = parts.get("s", [None])[0]
                sp = parts.get("sp", ["sig"])[0]
            else:
                base_url = str(best.get("url") or "")
                sig_in = None
                sp = "sig"

            if not base_url:
                return None

            query_params = urllib.parse.parse_qs(urllib.parse.urlparse(base_url).query)
            n_in = query_params.get("n", [None])[0]
            solved = await _solve_challenges(
                player_meta["preprocessed_player"],
                player_meta["prep_hash"],
                sig_in,
                n_in,
            )
            if solved is None:
                return None
            solved_sig, solved_n = solved

            final_url = base_url
            if sig_in is not None:
                if not solved_sig:
                    if attempt == 0:
                        continue
                    return None
                sep = "&" if "?" in final_url else "?"
                final_url = f"{final_url}{sep}{sp}={urllib.parse.quote(solved_sig, safe='')}"
            if solved_n:
                encoded_n = urllib.parse.quote(solved_n, safe="")
                if re.search(r"([?&])n=[^&]+", final_url):
                    final_url = re.sub(r"([?&])n=[^&]+", rf"\g<1>n={encoded_n}", final_url)
                else:
                    sep = "&" if "?" in final_url else "?"
                    final_url = f"{final_url}{sep}n={encoded_n}"

            title = data.get("videoDetails", {}).get("title") or None
            if not title and title_task is not None:
                title = await title_task
            return final_url, title
        return None
    finally:
        if title_task is not None and not title_task.done():
            title_task.cancel()
            with contextlib.suppress(BaseException):
                await title_task


async def fast_youtube_search(query: str) -> tuple[str, str, str | None] | None:
    """Search YouTube via Innertube ``youtubei/v1/search`` -> ``(video_id, url, title)``."""
    session = await _get_session()
    body = {
        "query": query,
        "params": "EgIQAQ%3D%3D",
        "context": {
            "client": {
                "clientName": "WEB",
                "clientVersion": _WEB_CLIENT_VERSION,
                "hl": "en",
                "gl": "US",
            }
        },
    }
    try:
        async with session.post(
            f"{_YT_ORIGIN}/youtubei/v1/search?prettyPrint=false",
            json=body,
            headers={"User-Agent": _WEB_USER_AGENT},
        ) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
    except Exception as exc:
        logger.debug("fast YouTube search failed for %r: %s", query, exc)
        return None

    stack: list[Any] = [data]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if "videoRenderer" in cur:
                vr = cur["videoRenderer"]
                vid = vr.get("videoId")
                if isinstance(vid, str) and len(vid) == 11:
                    runs = vr.get("title", {}).get("runs", [])
                    title = runs[0].get("text") if runs else None
                    return vid, f"https://www.youtube.com/watch?v={vid}", title
            stack.extend(reversed(list(cur.values())))
        elif isinstance(cur, list):
            stack.extend(reversed(cur))
    return None
