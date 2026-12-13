#!/usr/bin/env python3
"""Compare local media preparation through the same decoded output boundary."""

import argparse
import asyncio
import contextlib
import hashlib
import http.server
import json
import os
import pathlib
import platform
import resource
import shlex
import statistics
import subprocess
import tempfile
import threading
import time

PCM_BYTES = 38_400
VIDEO_BYTES = 1280 * 720 * 3 // 2
DURATION = 30
FULL_PCM_BYTES = DURATION * 48_000 * 2 * 2


@contextlib.asynccontextmanager
async def decoder(command):
    process = await asyncio.create_subprocess_exec(
        *shlex.split(command),
        stdout=asyncio.subprocess.PIPE,
        stdin=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        yield process
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.communicate()


async def py_stream(source, *, video=False, auto_detect=False):
    from pytgcalls.methods.utilities.stream_params import StreamParams
    from pytgcalls.types import AudioQuality, MediaStream, VideoQuality

    return await StreamParams.get_stream_params(
        MediaStream(
            source,
            audio_parameters=AudioQuality.HIGH,
            video_parameters=VideoQuality.HD_720p,
            video_flags=MediaStream.Flags.AUTO_DETECT
            if video or auto_detect
            else MediaStream.Flags.IGNORE,
        )
    )


async def py_start(source, *, video=False, auto_detect=False):
    description = await py_stream(source, video=video, auto_detect=auto_detect)
    assert (description.microphone.sample_rate, description.microphone.channel_count) == (48000, 2)

    async def get_pcm():
        async with decoder(description.microphone.input) as process:
            pcm = await process.stdout.readexactly(PCM_BYTES)
            assert any(pcm)
            return time.perf_counter_ns()

    async def get_video():
        assert (description.camera.width, description.camera.height, description.camera.fps) == (
            1280,
            720,
            30,
        )
        async with decoder(description.camera.input) as process:
            await process.stdout.readexactly(VIDEO_BYTES)
            return time.perf_counter_ns()

    if video:
        return max(await asyncio.gather(get_pcm(), get_video()))
    return await get_pcm()


async def ay_start(source, *, video=False):
    from types import SimpleNamespace

    from aytgcalls import CallConfig, GroupCall, VideoQuality

    player = GroupCall(
        SimpleNamespace(name="benchmark", me=SimpleNamespace(is_bot=False)),
        -1001,
        config=CallConfig(prefetch_ms=200),
    ).player

    async def get_pcm():
        await player.play(source)
        assert await player._buffer.wait_primed(timeout=15)
        assert player._buffer.size >= 10
        pcm = b"".join(player._buffer.read_nowait() for _ in range(10))
        assert len(pcm) == PCM_BYTES and any(pcm)
        return time.perf_counter_ns()

    async def get_video():
        await player.play_video(source, quality=VideoQuality.HD_720p)
        frame = await player._video_process.read_frame()
        assert (frame.width, frame.height, frame.format.name) == (1280, 720, "yuv420p")
        return time.perf_counter_ns()

    try:
        if video:
            return max(await asyncio.gather(get_pcm(), get_video()))
        return await get_pcm()
    finally:
        await player.close()


def cpu_seconds():
    return sum(
        resource.getrusage(scope).ru_utime + resource.getrusage(scope).ru_stime
        for scope in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    )


async def full_decode(source, engine):
    digest = hashlib.sha256()
    size = 0
    if engine == "ay":
        from aytgcalls.media.av_decoder import PyAVDecoder
        from aytgcalls.types import AudioSource

        reader = PyAVDecoder(AudioSource.from_any(source))
        begin = time.perf_counter_ns()
        cpu_begin = cpu_seconds()
        try:
            await reader.start()
            while pcm := await reader.read(3840):
                digest.update(pcm)
                size += len(pcm)
        finally:
            await reader.stop()
    else:
        description = await py_stream(source)
        begin = time.perf_counter_ns()
        cpu_begin = cpu_seconds()
        async with decoder(description.microphone.input) as process:
            while pcm := await process.stdout.read(3840):
                digest.update(pcm)
                size += len(pcm)
            assert await process.wait() == 0
    elapsed = (time.perf_counter_ns() - begin) / 1e6
    assert size == FULL_PCM_BYTES, (size, FULL_PCM_BYTES)
    return {
        "wall_ms": elapsed,
        "cpu_ms": (cpu_seconds() - cpu_begin) * 1000,
        "pcm_bytes": size,
        "sha256": digest.hexdigest(),
    }


async def sample(engine, case, source):
    start = ay_start if engine == "ay" else py_start
    if case == "full_decode_mp3":
        return await full_decode(source, engine)

    begin = time.perf_counter_ns()
    if case == "10_parallel_local_mp3":
        finish = max(await asyncio.gather(*(start(source) for _ in range(10))))
    elif case == "local_mp3_pytgcalls_auto_detect":
        finish = await py_start(source, auto_detect=True)
    else:
        finish = await start(source, video=case == "local_mp4_audio_video")
    return {"wall_ms": (finish - begin) / 1e6}


async def worker(engine, case, source, runs):
    values = []
    for index in range(runs + 2):
        value = await asyncio.wait_for(sample(engine, case, source), timeout=30)
        if index >= 2:
            values.append(value)
    return values


class QuietMediaHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def copyfile(self, source, outputfile):
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            super().copyfile(source, outputfile)


def run_child(python, code, *args):
    result = subprocess.run(
        [python, "-c", code, *args], capture_output=True, text=True, check=True, timeout=180
    )
    return json.loads(result.stdout)


def generate_fixtures(directory):
    mp3, wav, mp4 = [str(directory / name) for name in ("tone.mp3", "tone.wav", "sample.mp4")]
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={DURATION}",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-b:a",
            "128k",
            mp3,
            "-ar",
            "48000",
            "-ac",
            "2",
            wav,
        ],
        check=True,
        timeout=45,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1280x720:rate=30:duration=5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=5",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            mp4,
        ],
        check=True,
        timeout=45,
    )
    return mp3, wav, mp4


def summarize(values):
    walls = sorted(row["wall_ms"] for row in values)
    # Nearest rank, measured samples only.
    rank = (95 * len(walls) + 99) // 100
    result = {"median_ms": statistics.median(walls), "p95_ms": walls[rank - 1]}
    for key in ("peak_rss_mib", "cpu_ms"):
        if key in values[0]:
            result[f"median_{key}"] = statistics.median(row[key] for row in values)
    if "sha256" in values[0]:
        assert len({row["sha256"] for row in values}) == 1
        result.update({key: values[0][key] for key in ("pcm_bytes", "sha256")})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ay-python", required=True)
    parser.add_argument("--py-python", required=True)
    parser.add_argument("--runs", type=int, default=25)
    parser.add_argument("--output", type=pathlib.Path, help="Write summaries and raw samples as JSON")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")

    environments = {"ay": args.ay_python, "py": args.py_python}
    packages = {"ay": ["aytgcalls", "av", "aiortc"], "py": ["py-tgcalls", "ntgcalls"]}
    results = {
        "system": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "ffmpeg": subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0],
        "environments": {},
        "runs": args.runs,
        "warmups_per_case": 2,
        "cases": {},
    }
    cold = {}
    for engine, python in environments.items():
        library = "aytgcalls" if engine == "ay" else "pytgcalls"
        info = """
import importlib.metadata as metadata, json, platform, sys
print(json.dumps({"python": platform.python_version(), **{
    package: metadata.version(package) for package in sys.argv[1:]}}))
"""
        results["environments"][engine] = run_child(
            python,
            info,
            *packages[engine],
            "kurigram",
            "uvloop",
            "tgcrypto",
        )
        cold[engine] = []

    for index in range(args.runs):
        for engine in environments if index % 2 == 0 else reversed(environments):
            library = "aytgcalls" if engine == "ay" else "pytgcalls"
            cold[engine].append(
                run_child(
                    environments[engine],
                    f"""
import json, resource, time
begin = time.perf_counter_ns()
import pyrogram, {library}
elapsed = (time.perf_counter_ns() - begin) / 1e6
print(json.dumps({{"wall_ms": elapsed,
                   "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}}))
""",
                )
            )
    results["cases"]["cold_import"] = {
        engine: {"summary": summarize(values), "samples": values} for engine, values in cold.items()
    }

    runner = """
import json, runpy, sys, uvloop
module = runpy.run_path(sys.argv[1])
print(json.dumps(uvloop.run(module["worker"](sys.argv[2], sys.argv[3],
                                             sys.argv[4], int(sys.argv[5])))))
"""
    with tempfile.TemporaryDirectory(prefix="aycalls-benchmark-") as temporary:
        directory = pathlib.Path(temporary)
        mp3, wav, mp4 = generate_fixtures(directory)

        def handle(*args, **kwargs):
            return QuietMediaHandler(*args, directory=directory, **kwargs)

        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handle) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/tone.mp3"
                for index, (case, source) in enumerate(
                    {
                        "local_mp3": mp3,
                        "local_wav": wav,
                        "loopback_http_mp3": url,
                        "local_mp4_audio_video": mp4,
                        "10_parallel_local_mp3": mp3,
                        "full_decode_mp3": mp3,
                        "local_mp3_pytgcalls_auto_detect": mp3,
                    }.items()
                ):
                    case_results = {}
                    order = list(environments) if index % 2 == 0 else list(reversed(environments))
                    if case == "local_mp3_pytgcalls_auto_detect":
                        order = ["py"]
                    for engine in order:
                        samples = run_child(
                            environments[engine],
                            runner,
                            str(pathlib.Path(__file__).resolve()),
                            engine,
                            case,
                            source,
                            str(args.runs),
                        )
                        case_results[engine] = {"summary": summarize(samples), "samples": samples}
                    results["cases"][case] = case_results
                    print(
                        case,
                        {name: data["summary"] for name, data in case_results.items()},
                        flush=True,
                    )
            finally:
                server.shutdown()
                thread.join()
    if args.output is not None:
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
