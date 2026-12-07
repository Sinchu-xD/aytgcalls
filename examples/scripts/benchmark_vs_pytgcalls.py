#!/usr/bin/env python3
"""Reproducible local benchmark suite: aytgcalls v0.7.0 vs py-tgcalls 3.0.1.

Generates temporary 30s MP3/WAV and 10s 720p MP4 test media, starts a local
Range-capable HTTP server, and runs both libraries in separate Python interpreters
(isolated virtual environments, since Kurigram and Pyrogram share the ``pyrogram``
import namespace).

Usage:
    python examples/scripts/benchmark_vs_pytgcalls.py \\
        --ay-python /path/to/venv_ay/bin/python \\
        --py-python /path/to/venv_py/bin/python
"""

from __future__ import annotations

import argparse
import http.server
import os
import shutil
import socketserver
import statistics
import subprocess
import tempfile
import threading


class _RangeHandler(http.server.SimpleHTTPRequestHandler):
    media_dir: str = "."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=self.media_dir, **kwargs)

    def log_message(self, format, *args):
        pass

    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.isfile(path):
            return super().send_head()
        size = os.path.getsize(path)
        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            start_str, end_str = range_hdr[6:].split("-", 1)
            start = int(start_str) if start_str else 0
            end = min(int(end_str) if end_str else size - 1, size - 1)
            length = end - start + 1
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(length))
            self.end_headers()
            f = open(path, "rb")
            f.seek(start)
            self._range_len = length
            return f
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        self._range_len = None
        return open(path, "rb")

    def copyfile(self, source, outputfile):
        if getattr(self, "_range_len", None) is not None:
            remaining = self._range_len
            while remaining > 0:
                chunk = source.read(min(65536, remaining))
                if not chunk:
                    break
                outputfile.write(chunk)
                remaining -= len(chunk)
        else:
            super().copyfile(source, outputfile)


class _TCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _run_sub(py_bin: str, code: str) -> str:
    res = subprocess.run([py_bin, "-c", code], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"Subprocess failed ({res.returncode}):\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res.stdout.strip()


def _bench_import(py_bin: str, imports: str, runs: int = 5) -> dict[str, float]:
    times: list[float] = []
    rss_vals: list[float] = []
    code = f"""
import resource, time
t0 = time.perf_counter()
{imports}
t1 = time.perf_counter()
rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
print(f"{{(t1 - t0):.4f}},{{rss_mb:.2f}}")
"""
    for _ in range(runs):
        s_val, rss = map(float, _run_sub(py_bin, code).split(","))
        times.append(s_val)
        rss_vals.append(rss)
    return {
        "median_s": round(statistics.median(times), 4),
        "rss_mb": round(statistics.median(rss_vals), 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark aytgcalls vs py-tgcalls")
    parser.add_argument("--ay-python", required=True, help="Python binary with aytgcalls installed")
    parser.add_argument("--py-python", required=True, help="Python binary with py-tgcalls installed")
    args = parser.parse_args()

    ay_py = args.ay_python
    py_py = args.py_python

    tmpdir = tempfile.mkdtemp(prefix="ay_bench_")
    mp3 = os.path.join(tmpdir, "test_30s.mp3")
    wav = os.path.join(tmpdir, "test_30s.wav")
    mp4 = os.path.join(tmpdir, "test_10s.mp4")

    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=30",
                "-ar", "48000", "-ac", "2", "-b:a", "128k", mp3,
                "-ar", "48000", "-ac", "2", wav, "-loglevel", "error",
            ],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=10",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", mp4, "-loglevel", "error",
            ],
            check=True,
        )

        _RangeHandler.media_dir = tmpdir
        srv = _TCPServer(("127.0.0.1", 0), _RangeHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        http_mp3 = f"http://127.0.0.1:{port}/test_30s.mp3"

        try:
            print("=== 1. Cold Import & Memory ===")
            print("  aytgcalls:", _bench_import(ay_py, "import pyrogram, aytgcalls"))
            print("  pytgcalls:", _bench_import(py_py, "import pyrogram, pytgcalls"))

            print("\n=== 2. Media Probe / Stream Validation (MP3, 5 runs) ===")
            print("  aytgcalls:", _run_sub(ay_py, f"""
import asyncio, statistics, time
from aytgcalls.media.source import probe_source, validate_source
from aytgcalls.media.metadata import probe_media_info

async def main():
    vals = []
    for _ in range(5):
        t0 = time.perf_counter()
        src = validate_source({mp3!r})
        await probe_media_info(src)
        await probe_source(src)
        vals.append(time.perf_counter() - t0)
    print(f"probe_total_s={{statistics.median(vals):.4f}}")
asyncio.run(main())
"""))
            print("  pytgcalls:", _run_sub(py_py, f"""
import asyncio, statistics, time
from pytgcalls.types import MediaStream
from pytgcalls.types.raw import Stream, AudioStream, AudioParameters
from pytgcalls.methods.utilities.stream_params import StreamParams
from ntgcalls import MediaSource

async def main():
    d_vals, i_vals, r_vals = [], [], []
    for _ in range(5):
        t0 = time.perf_counter()
        await MediaStream({mp3!r}).check_stream()
        t1 = time.perf_counter()
        await MediaStream({mp3!r}, video_flags=MediaStream.Flags.IGNORE).check_stream()
        t2 = time.perf_counter()
        await StreamParams.get_stream_params(Stream(microphone=AudioStream(MediaSource.FILE, {wav!r}, AudioParameters())))
        t3 = time.perf_counter()
        d_vals.append(t1 - t0); i_vals.append(t2 - t1); r_vals.append(t3 - t2)
    print(f"default_s={{statistics.median(d_vals):.4f}} | video_ignore_s={{statistics.median(i_vals):.4f}} | raw_wav_s={{statistics.median(r_vals):.4f}}")
asyncio.run(main())
"""))

            print("\n=== 3. Cold Play MP3 (Join Prep + Play + First 200ms Audio Ready, 5 runs) ===")
            print("  aytgcalls:", _run_sub(ay_py, f"""
import asyncio, statistics, time
from types import SimpleNamespace
from aytgcalls import GroupCall, install_fast_loop
from aytgcalls.transport.webrtc import TelegramTransport
install_fast_loop()

async def main():
    ret_s, first_s = [], []
    mock = SimpleNamespace(name="m", me=SimpleNamespace(is_bot=False))
    for _ in range(5):
        gc = GroupCall(mock, -1001234567890)
        tr = TelegramTransport(gc._track, reuse_certificate=gc.config.reuse_dtls_certificate)
        t0 = time.perf_counter()
        await tr.prepare()
        await gc.player.play({mp3!r})
        t_ret = time.perf_counter()
        await gc.player._buffer._primed.wait()
        t_first = time.perf_counter()
        ret_s.append(t_ret - t0)
        first_s.append(t_first - t0)
        await gc.player.stop(); await gc.player.close(); await tr.close()
    print(f"play_return_s={{statistics.median(ret_s):.4f}} | first_200ms_audio_s={{statistics.median(first_s):.4f}}")
asyncio.run(main())
"""))
            print("  pytgcalls:", _run_sub(py_py, f"""
import asyncio, inspect, shlex, statistics, time, ntgcalls
from pytgcalls.types import MediaStream
from pytgcalls.methods.utilities.stream_params import StreamParams

async def maybe_await(v):
    return await v if inspect.isawaitable(v) else v

async def read_first_200ms(cmd):
    proc = await asyncio.create_subprocess_exec(
        *shlex.split(cmd), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    got = 0
    while got < 38400:
        c = await proc.stdout.read(38400 - got)
        if not c: break
        got += len(c)
    proc.kill(); await proc.wait()

async def run_case(ignore_video, label):
    prep, total = [], []
    for i in range(5):
        ntg = ntgcalls.NTgCalls(); cid = -1001234560000 - i
        t0 = time.perf_counter()
        ms = MediaStream({mp3!r}, video_flags=MediaStream.Flags.IGNORE) if ignore_video else MediaStream({mp3!r})
        desc = await StreamParams.get_stream_params(ms)
        await maybe_await(ntg.create_call(cid))
        await maybe_await(ntg.set_stream_sources(cid, ntgcalls.StreamMode.CAPTURE, desc))
        t_p = time.perf_counter()
        await read_first_200ms(desc.microphone.input)
        t_f = time.perf_counter()
        prep.append(t_p - t0); total.append(t_f - t0)
        await maybe_await(ntg.stop(cid))
    print(f"{{label}}: prep_s={{statistics.median(prep):.4f}} | first_200ms_audio_s={{statistics.median(total):.4f}}")

async def main():
    await run_case(False, "default")
    await run_case(True, "video_IGNORE")
asyncio.run(main())
"""))

            print("\n=== 4. Local MP4 Video+Audio Start (10s 720p, 3 runs) ===")
            print("  aytgcalls:", _run_sub(ay_py, f"""
import asyncio, statistics, time
from types import SimpleNamespace
from aytgcalls import GroupCall, install_fast_loop
install_fast_loop()

async def main():
    ret_s, first_s = [], []
    mock = SimpleNamespace(name="m", me=SimpleNamespace(is_bot=False))
    for _ in range(3):
        gc = GroupCall(mock, -1001234567890)
        t0 = time.perf_counter()
        await gc.player.play({mp4!r})
        await gc.player.play_video({mp4!r})
        t_r = time.perf_counter()
        await gc.player._buffer._primed.wait()
        vproc = gc.player._video_process
        vframe = await vproc.read_frame() if hasattr(vproc, "read_frame") else await vproc.read_nalu()
        assert vframe is not None
        t_f = time.perf_counter()
        ret_s.append(t_r - t0); first_s.append(t_f - t0)
        await gc.player.stop(); await gc.player.close()
    print(f"play_return_s={{statistics.median(ret_s):.4f}} | audio_plus_video_ready_s={{statistics.median(first_s):.4f}}")
asyncio.run(main())
"""))
            print("  pytgcalls:", _run_sub(py_py, f"""
import asyncio, inspect, shlex, statistics, time, ntgcalls
from pytgcalls.types import MediaStream
from pytgcalls.methods.utilities.stream_params import StreamParams

async def maybe_await(v):
    return await v if inspect.isawaitable(v) else v

async def read_first(cmd, need):
    proc = await asyncio.create_subprocess_exec(
        *shlex.split(cmd), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    got = 0
    while got < need:
        c = await proc.stdout.read(need - got)
        if not c: break
        got += len(c)
    proc.kill(); await proc.wait()

async def main():
    prep, total = [], []
    for i in range(3):
        ntg = ntgcalls.NTgCalls(); cid = -1001234561000 - i
        t0 = time.perf_counter()
        desc = await StreamParams.get_stream_params(MediaStream({mp4!r}))
        await maybe_await(ntg.create_call(cid))
        await maybe_await(ntg.set_stream_sources(cid, ntgcalls.StreamMode.CAPTURE, desc))
        t_p = time.perf_counter()
        await asyncio.gather(
            read_first(desc.microphone.input, 38400),
            read_first(desc.camera.input, 1280 * 720 * 3 // 2),
        )
        t_f = time.perf_counter()
        prep.append(t_p - t0); total.append(t_f - t0)
        await maybe_await(ntg.stop(cid))
    print(f"prep_s={{statistics.median(prep):.4f}} | audio_plus_video_ready_s={{statistics.median(total):.4f}}")
asyncio.run(main())
"""))

            print("\n=== 5. HTTP URL Stream + Switch/Skip/Seek(15s) ===")
            print("  aytgcalls:", _run_sub(ay_py, f"""
import asyncio, statistics, time
from types import SimpleNamespace
from aytgcalls import GroupCall, install_fast_loop
install_fast_loop()

async def main():
    mock = SimpleNamespace(name="m", me=SimpleNamespace(is_bot=False))
    gc = GroupCall(mock, -1001234567890)
    t0 = time.perf_counter()
    await gc.player.play({http_mp3!r})
    await gc.player._buffer._primed.wait()
    http_first_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    await gc.player.play({mp3!r}, replace=True)
    await gc.player._buffer._primed.wait()
    switch_s = time.perf_counter() - t1

    t2 = time.perf_counter()
    await gc.player.seek(15.0)
    await gc.player._buffer._primed.wait()
    seek_local_s = time.perf_counter() - t2

    await gc.player.play({mp3!r}, replace=False)
    t3 = time.perf_counter()
    await gc.player.skip()
    await gc.player._buffer._primed.wait()
    skip_s = time.perf_counter() - t3

    await gc.player.stop(); await gc.player.close()
    print(f"http_first_s={{http_first_s:.4f}} | switch_s={{switch_s:.4f}} | skip_s={{skip_s:.4f}} | seek_15s={{seek_local_s:.4f}}")
asyncio.run(main())
"""))
            print("  pytgcalls:", _run_sub(py_py, f"""
import asyncio, inspect, shlex, time, ntgcalls
from pytgcalls.types import MediaStream
from pytgcalls.methods.utilities.stream_params import StreamParams

async def maybe_await(v):
    return await v if inspect.isawaitable(v) else v

async def read_first(cmd):
    proc = await asyncio.create_subprocess_exec(
        *shlex.split(cmd), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    got = 0
    while got < 38400:
        c = await proc.stdout.read(38400 - got)
        if not c: break
        got += len(c)
    proc.kill(); await proc.wait()

async def main():
    ntg = ntgcalls.NTgCalls(); cid = -1001234562000
    await maybe_await(ntg.create_call(cid))

    t0 = time.perf_counter()
    d_url = await StreamParams.get_stream_params(MediaStream({http_mp3!r}, video_flags=MediaStream.Flags.IGNORE))
    await maybe_await(ntg.set_stream_sources(cid, ntgcalls.StreamMode.CAPTURE, d_url))
    await read_first(d_url.microphone.input)
    http_first_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    d_sw = await StreamParams.get_stream_params(MediaStream({mp3!r}, video_flags=MediaStream.Flags.IGNORE))
    await maybe_await(ntg.set_stream_sources(cid, ntgcalls.StreamMode.CAPTURE, d_sw))
    await read_first(d_sw.microphone.input)
    switch_s = time.perf_counter() - t1

    t2 = time.perf_counter()
    d_sk = await StreamParams.get_stream_params(MediaStream({mp3!r}, video_flags=MediaStream.Flags.IGNORE, ffmpeg_parameters="-ss 15"))
    await maybe_await(ntg.set_stream_sources(cid, ntgcalls.StreamMode.CAPTURE, d_sk))
    await read_first(d_sk.microphone.input)
    seek_s = time.perf_counter() - t2

    await maybe_await(ntg.stop(cid))
    print(f"http_first_s={{http_first_s:.4f}} | switch_s={{switch_s:.4f}} | seek_15s={{seek_s:.4f}}")
asyncio.run(main())
"""))

            print("\n=== 6. Full 30s Pipeline (1,500 frames Decode + Gain + Encode/Push) ===")
            print("  aytgcalls:", _run_sub(ay_py, f"""
import asyncio, time
from aytgcalls import install_fast_loop
from aytgcalls.media.av_decoder import PyAVDecoder
from aytgcalls.media.volume import apply_gain
from aytgcalls.transport.track import PcmStreamTrack
from aytgcalls.types import AudioSource, BYTES_PER_FRAME
from aiortc.codecs import get_encoder
from aiortc.rtcrtpparameters import RTCRtpCodecParameters
install_fast_loop()

async def run_pipe(vol_gain):
    dec = PyAVDecoder(AudioSource.from_any({mp3!r}))
    track = PcmStreamTrack()
    enc = get_encoder(RTCRtpCodecParameters(mimeType="audio/opus", clockRate=48000, channels=2, payloadType=111))
    t0 = time.perf_counter(); c0 = time.process_time()
    await dec.start()
    frames = 0
    while True:
        chunk = await dec.read(BYTES_PER_FRAME)
        if not chunk: break
        if len(chunk) < BYTES_PER_FRAME:
            chunk += b"\\x00" * (BYTES_PER_FRAME - len(chunk))
        if vol_gain != 1.0:
            chunk = apply_gain(chunk, vol_gain)
        _ = enc.encode(track._build_frame(chunk))
        frames += 1
    await dec.stop()
    return time.perf_counter() - t0, time.process_time() - c0, frames

async def main():
    w1, c1, f1 = await run_pipe(1.0)
    w2, c2, f2 = await run_pipe(0.8)
    print(f"vol_100pct: wall={{w1:.4f}}s, py_cpu={{c1:.4f}}s ({{f1}}f) | vol_80pct(numpy): wall={{w2:.4f}}s, py_cpu={{c2:.4f}}s ({{f2}}f)")
asyncio.run(main())
"""))
            print("  pytgcalls:", _run_sub(py_py, f"""
import asyncio, inspect, shlex, time, ntgcalls
from pytgcalls.types import MediaStream
from pytgcalls.methods.utilities.stream_params import StreamParams

async def maybe_await(v):
    return await v if inspect.isawaitable(v) else v

async def main():
    desc = await StreamParams.get_stream_params(MediaStream({mp3!r}, video_flags=MediaStream.Flags.IGNORE))
    cmd = desc.microphone.input
    ntg = ntgcalls.NTgCalls(); cid = -1001234563000
    await maybe_await(ntg.create_call(cid))
    ext = ntgcalls.MediaDescription(
        microphone=ntgcalls.AudioDescription(
            media_source=ntgcalls.MediaSource.EXTERNAL, input="", sample_rate=48000, channel_count=2, keep_open=False,
        ),
        speaker=None, camera=None, screen=None,
    )
    await maybe_await(ntg.set_stream_sources(cid, ntgcalls.StreamMode.CAPTURE, ext))

    t0 = time.perf_counter(); c0 = time.process_time()
    proc = await asyncio.create_subprocess_exec(
        *shlex.split(cmd), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    fd = ntgcalls.FrameData(); frames = 0
    while True:
        try:
            chunk = await proc.stdout.readexactly(3840)
        except asyncio.IncompleteReadError as e:
            if not e.partial: break
            chunk = e.partial + b"\\x00" * (3840 - len(e.partial))
            await maybe_await(ntg.send_external_frame(cid, ntgcalls.StreamDevice.MICROPHONE, chunk, fd))
            frames += 1; break
        await maybe_await(ntg.send_external_frame(cid, ntgcalls.StreamDevice.MICROPHONE, chunk, fd))
        frames += 1
    await proc.wait()
    w = time.perf_counter() - t0; c = time.process_time() - c0
    await maybe_await(ntg.stop(cid))
    print(f"ffmpeg_to_ntgcalls: wall={{w:.4f}}s, py_cpu={{c:.4f}}s ({{frames}}f)")
asyncio.run(main())
"""))

            print("\n=== 7. 10 Concurrent Play Calls (Startup + First 200ms Audio + Peak RSS) ===")
            print("  aytgcalls:", _run_sub(ay_py, f"""
import asyncio, resource, time
from types import SimpleNamespace
from aytgcalls import GroupCall, install_fast_loop
from aytgcalls.transport.webrtc import TelegramTransport
install_fast_loop()

async def one_call(idx):
    mock = SimpleNamespace(name=f"m{{idx}}", me=SimpleNamespace(is_bot=False))
    gc = GroupCall(mock, -1001234560000 - idx)
    tr = TelegramTransport(gc._track, reuse_certificate=gc.config.reuse_dtls_certificate)
    await tr.prepare()
    await gc.player.play({mp3!r})
    await gc.player._buffer._primed.wait()
    return gc, tr

async def main():
    t0 = time.perf_counter(); c0 = time.process_time()
    pairs = await asyncio.gather(*(one_call(i) for i in range(10)))
    wall_s = time.perf_counter() - t0; cpu_s = time.process_time() - c0
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    for gc, tr in pairs:
        await gc.player.stop(); await gc.player.close(); await tr.close()
    print(f"wall_s={{wall_s:.4f}} | py_cpu_s={{cpu_s:.4f}} | peak_rss_mb={{rss_mb:.2f}}")
asyncio.run(main())
"""))
            print("  pytgcalls:", _run_sub(py_py, f"""
import asyncio, inspect, resource, time, ntgcalls
from pyrogram import Client
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream
from pytgcalls.methods.utilities.stream_params import StreamParams

async def maybe_await(v):
    return await v if inspect.isawaitable(v) else v

async def one_call(ntg, idx, ignore_video):
    cid = -1001234560000 - idx
    ms = MediaStream({mp3!r}, video_flags=MediaStream.Flags.IGNORE) if ignore_video else MediaStream({mp3!r})
    desc = await StreamParams.get_stream_params(ms)
    await maybe_await(ntg.create_call(cid))
    await maybe_await(ntg.set_stream_sources(cid, ntgcalls.StreamMode.CAPTURE, desc))
    return cid

async def main():
    app = Client("dummy", api_id=1, api_hash="x", in_memory=True)
    pt = PyTgCalls(app); ntg = pt._binding
    t0 = time.perf_counter(); c0 = time.process_time()
    cids = await asyncio.gather(*(one_call(ntg, i, False) for i in range(10)))
    wall_s = time.perf_counter() - t0; cpu_s = time.process_time() - c0
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    for cid in cids:
        await maybe_await(ntg.stop(cid))
    print(f"default_MediaStream: wall_s={{wall_s:.4f}} | py_cpu_s={{cpu_s:.4f}} | peak_rss_mb={{rss_mb:.2f}}")
asyncio.run(main())
"""))
        finally:
            srv.shutdown()
            srv.server_close()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()
