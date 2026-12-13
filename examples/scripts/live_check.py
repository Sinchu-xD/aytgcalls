#!/usr/bin/env python3
"""End-to-end smoke test against a real Telegram group voice chat.

This is the only check that can prove the two things a build environment cannot:

1. Telegram accepts our ``phone.joinGroupCall`` payload.
2. The DTLS-SRTP handshake with Telegram's SFU completes and RTP actually flows.

Configure a user session and a running test voice chat::

    export API_ID=...            # my.telegram.org
    export API_HASH=...
    export STRING_SESSION=...    # a USER session, not a bot (examples/scripts/gen_session.py)
    export TEST_CHAT_ID=-1001234567890
    export TEST_AUDIO=/path/to/sample.mp3   # optional; a tone is generated otherwise

    python examples/scripts/live_check.py --require-live

With --require-live, exit code 0 means the probe ran and succeeded.
Missing credentials exit with code 2 in strict mode and skip with code 0 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from aytgcalls import CallConfig, GroupCall, TelegramCredentials, enable_debug  # noqa: E402
from aytgcalls.exceptions import AytgcallsError  # noqa: E402
from aytgcalls.media.opus import opus_available  # noqa: E402
from aytgcalls.telegram import build_user_client  # noqa: E402

REQUIRED = ("API_ID", "API_HASH", "STRING_SESSION", "TEST_CHAT_ID")


def _fail(message: str) -> None:
    print(f"❌ {message}")
    raise SystemExit(1)


def _preflight(*, require_live: bool = False) -> None:
    missing = [
        name for name in REQUIRED
        if not (
            os.environ.get(name)
            or (name == "STRING_SESSION" and os.environ.get("SESSION_STRING"))
        )
    ]
    if missing:
        print(f"⏭  SKIPPED — missing environment variables: {', '.join(missing)}")
        raise SystemExit(2 if require_live else 0)
    if shutil.which(os.environ.get("AYTGCALLS_FFMPEG", "ffmpeg")) is None:
        _fail("ffmpeg not found on PATH (apt install ffmpeg)")
    if not opus_available():
        _fail("libopus is not available through PyAV (apt install libopus0)")
    print("✅ preflight: ffmpeg and libopus")


def _sample_audio(directory: str, stream_seconds: float) -> str:
    path = os.environ.get("TEST_AUDIO")
    if path:
        if not os.path.exists(path):
            _fail(f"TEST_AUDIO does not exist: {path}")
        return path
    target = os.path.join(directory, "tone.wav")
    subprocess.run(
        [
            os.environ.get("AYTGCALLS_FFMPEG", "ffmpeg"),
            "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi",
            "-i", f"sine=frequency=440:duration={stream_seconds + 5:g}:sample_rate=48000",
            "-ac", "2", target,
        ],
        check=True,
    )
    print(f"ℹ️  generated a 440 Hz test tone at {target}")
    return target


async def main(*, require_live: bool = False) -> int:
    _preflight(require_live=require_live)
    try:
        stream_seconds = float(os.environ.get("TEST_STREAM_SECONDS", "12"))
    except ValueError:
        _fail("TEST_STREAM_SECONDS must be a positive finite number")
    if not math.isfinite(stream_seconds) or stream_seconds <= 0:
        _fail("TEST_STREAM_SECONDS must be a positive finite number")
    enable_debug()

    credentials = TelegramCredentials.from_env().require()
    chat_id_raw = os.environ["TEST_CHAT_ID"]
    chat_id: int | str = int(chat_id_raw) if chat_id_raw.lstrip("-").isdigit() else chat_id_raw
    with tempfile.TemporaryDirectory(prefix="aytgcalls-live-") as directory:
        audio = _sample_audio(directory, stream_seconds)
        return await _check_call(credentials, chat_id, audio, stream_seconds)


async def _check_call(
    credentials: TelegramCredentials, chat_id: int | str, audio: str, stream_seconds: float,
) -> int:
    client = build_user_client(credentials, name="aytgcalls_live_check")
    call = GroupCall(client, config=CallConfig.from_env())
    ended = asyncio.Event()

    @call.on_disconnect
    async def _(_call: GroupCall, reason) -> None:  # noqa: ANN001
        print(f"ℹ️  disconnect event: {reason.value}")
        ended.set()

    status = 0
    try:
        try:
            await client.start()
        except Exception as exc:
            _fail(
                f"Could not start the user session ({type(exc).__name__}: {exc}).\n"
                "   Regenerate STRING_SESSION with examples/scripts/gen_session.py and check API_ID/API_HASH."
            )
        me = await client.get_me()
        if me.is_bot:
            _fail("STRING_SESSION belongs to a bot. A bot cannot join a voice chat.")
        print(f"✅ user session: id={me.id} @{me.username or '-'}")

        print(f"→ discovering + joining the voice chat in {chat_id} …")
        await call.join(chat_id)
        print(f"✅ joined. ssrc={call.ssrc}")

        stats = await call.get_stats()
        print(f"✅ ICE={stats.ice_state}  DTLS={stats.dtls_state}")
        if stats.dtls_state != "connected":
            _fail("DTLS did not reach the connected state")

        print(f"→ streaming {audio} for {stream_seconds:g}s …")
        await call.play(audio)

        baseline = (await call.get_stats()).packets_sent
        try:
            await asyncio.wait_for(ended.wait(), timeout=stream_seconds)
        except asyncio.TimeoutError:
            pass
        else:
            _fail("the call disconnected during the streaming window")
        stats = await call.get_stats()
        sent = stats.packets_sent - baseline
        expected = max(1, int(stream_seconds * 1000 / 20 * 0.7))

        print(
            f"   packets_sent={stats.packets_sent} (+{sent})  bytes={stats.bytes_sent}  "
            f"frames={stats.frames_encoded} silence={stats.frames_silence} "
            f"underruns={stats.underruns}"
        )
        if sent < expected:
            _fail(f"only {sent} RTP packets in {stream_seconds:g}s, expected >= {expected}")
        print("✅ outbound RTP packet count met the minimum")
        if not call._track.started.is_set():  # noqa: SLF001
            _fail("no audio from the source reached the RTP track")
        print("✅ source audio reached the RTP track")
        print("\n" + call.debug_snapshot())
        print(
            "\n👂 Ask a participant whether they heard the tone. Packets leaving the host is "
            "necessary but not sufficient — audibility also depends on not being "
            "server-side muted."
        )
    except AytgcallsError as exc:
        print(f"❌ {type(exc).__name__}: {exc}")
        status = 1
    finally:
        print("→ leaving …")
        try:
            await call.leave()
        finally:
            if client.is_connected:
                await client.stop()
    print("✅ left cleanly" if status == 0 else "❌ live check failed")
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--require-live", action="store_true", help="Fail if test credentials are missing")
    raise SystemExit(asyncio.run(main(require_live=parser.parse_args().require_live)))
