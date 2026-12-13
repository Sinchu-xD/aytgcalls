# AyCalls audit and PyTgCalls speed comparison

Audited December 11, 2026. AyCalls 0.7.0 from the working tree over commit `302ec92`, including the uncommitted engine upgrade. Comparison target was stable PyTgCalls 3.0.1 with NTgCalls 3.0.7. [PyTgCalls 3.0.1](https://pypi.org/project/py-tgcalls/3.0.1/) · [NTgCalls 3.0.7](https://pypi.org/project/ntgcalls/3.0.7/)

AyCalls had lower median local media startup latency in every matched case. The largest difference was local MP3 preparation, where it delivered the same amount of decoded PCM 104.9× faster. Full MP3 decoding was 2.86× faster and produced byte-identical output. Ten targeted checks reproduced defects, including silent short clips, call slots retained after a failed join, and Hydrogram discovery rejecting its own peer type.

> The findings and original measurements below record the pre-fix state. The current checkout includes fixes for all ten findings.

## Follow-up verification

- All ten audit regression checks passed. The final Kurigram suite passed 323 tests with three live provider tests skipped. The Pyrofork suite passed in a separate environment, including the follow-up explicit-video-query regression. The SDK integration checks also passed with Hydrogram and Telethon alongside PTB and no `pyrogram` distribution installed, and with vanilla Pyrogram in another environment. The CI matrix now runs these combinations. [SDK integration tests](../examples/tests/test_client_compatibility.py) · [Regression tests](test_audit_findings.py) · [CI matrix](../.github/workflows/tests.yml)
- The matched benchmark replaced the original harness. A post-fix run used eight samples per case from a fresh wheel install. Median local MP3 readiness was **1.64 ms vs 119.97 ms**, loopback HTTP readiness was **1.91 ms vs 121.65 ms**, and full decode was **45.00 ms vs 96.24 ms** with identical PCM hashes. [Benchmark](../examples/scripts/benchmark_vs_pytgcalls.py) · [Post-fix samples](post-fix-results.json)
- The first complete-extras scan found that the optional YouTubeMusic package installed an `orjson` release with open advisories. The default bundle now uses AyTube and yt-dlp. A new environment installed with updated pip returned **zero known advisories across 59 distributions**, including test tools. [PyPI scan](post-fix-dependencies.json) · [orjson advisory](https://osv.dev/vulnerability/PYSEC-2026-4404)
- The live wrapper now invokes the actual Telegram check. A live Telegram session is still required. In the opt-in provider run, JioSaavn passed and two YouTube tests encountered the sign-in challenge. [Check output](checks.txt)

### Reconnect and Python runtime verification

- The local WebRTC integration tests replaced an SFU after both an SFU source timeout and a DTLS close. They verified audible RTP on the replacement transport, a fresh SSRC, and retention of the factory call and current track. Exhausted retries and an explicit leave during backoff also released the player and update handlers. [Reconnect tests](../examples/tests/test_integration.py)
- The full suite passed **327 tests with 3 live provider checks skipped** on CPython **3.10.22, 3.11.18, and 3.12.3**. A separate Python 3.12.3 Pyrofork run reported the same result. Decoder shutdown now preserves cancellation when a read completes as playback stops. [Check output](checks.txt)
- Python 3.10 resolves an aiortc release that times out during DTLS with cryptography 51. The package uses a conditional dependency bound on that runtime and aiortc 1.17.1 or newer on Python 3.11+. Its Python 3.10 dependency scan still flags two dnspython advisories. The fixed version requires Python 3.11 or newer and is required on those runtimes. [aiortc changelog](https://aiortc.readthedocs.io/en/stable/changelog.html) · [dnspython requirements](https://pypi.org/project/dnspython/2.9.2/) · [CVE-2026-114605](https://osv.dev/vulnerability/CVE-2026-114605) · [CVE-2026-128089](https://osv.dev/vulnerability/CVE-2026-128089)

- A fresh final wheel was run against PyTgCalls with eight samples per case. Median local MP3 readiness was **1.37 ms vs 121.74 ms**. Complete 30-second MP3 decode took **28.59 ms vs 59.19 ms**, with identical PCM hashes. [Final-wheel samples](reconnect-benchmark.json)

### SDK playback and live-check verification

- The public `AyClient.play()` path reached a local WebRTC receiver with nonzero decoded 48 kHz audio using Kurigram, Pyrofork, Pyrogram, Hydrogram and Telethon. The tests serialized SDK-owned Telegram requests, checked the leave SSRC and removed the factory entry. The PTB helper also passed its invite, linked-chat and media checks. [SDK tests](../examples/tests/test_client_compatibility.py)
- The full suite passed **332 tests with three live provider checks skipped** on Python 3.10, 3.11 and 3.12, and in the separate Pyrofork environment. [Check output](checks.txt)
- The live probe now checks for source audio, fails on a mid-stream disconnect, and keeps its generated tone in a temporary directory. `./run_live_test.sh --require-live` exits with code 2 when the environment lacks test credentials, as it did here. The probe ran through cleanup against the local SFU. [Live probe](../examples/scripts/live_check.py)

### python-telegram-bot command verification

- A real PTB `Application` routed `/play` and its replied-to audio through `getFile`, file download, `AyClient.play()`, decoded 48 kHz RTP, and the bot's reply. The test used a simulated Bot API and SFU. It also checked the leave SSRC and removal of the downloaded file. [Integration tests](../examples/tests/test_client_compatibility.py)
- This path passed with PTB **22.8** alongside Kurigram, Pyrofork, Pyrogram, Hydrogram and Telethon. PTB **20.0** passed with Hydrogram and Telethon in a separate environment. The final Python 3.12 suite passed **335 tests**, with three live provider tests skipped. [Check output](checks.txt)

### 25-sample benchmark repeat

This repeat used an installed AyCalls wheel with all ten audit fixes and the same PyTgCalls 3.0.1 and NTgCalls 3.0.7 versions. The wheel predates the final changes to Telegram update callback dispatch and explicit video query handling. Times are milliseconds. [Raw samples and versions](post-fix-25-run-results.json)

| Operation | AyCalls median / p95 | PyTgCalls median / p95 | Median speed ratio |
|---|---:|---:|---:|
| Fresh process imports Kurigram and the call library | 440.43 / 5252.97 | 485.20 / 2816.63 | 1.10× |
| Local MP3, first 200 ms of PCM | 1.11 / 1.55 | 120.88 / 127.11 | 108.66× |
| Local WAV, first 200 ms of PCM | 20.64 / 25.23 | 128.90 / 131.96 | 6.24× |
| Loopback HTTP MP3, first 200 ms of PCM | 2.05 / 2.43 | 124.23 / 130.40 | 60.54× |
| Local 720p MP4, first video frame and 200 ms of PCM | 7.56 / 9.82 | 243.48 / 294.22 | 32.19× |
| Ten parallel local MP3 starts, all ten with 200 ms of PCM | 30.86 / 47.41 | 579.21 / 694.56 | 18.77× |
| Complete 30-second MP3 decode to PCM | 30.11 / 37.50 | 61.27 / 68.35 | 2.03× |

Each complete decode produced 5,760,000 bytes of PCM with matching SHA-256 hashes. The benchmark covers local media preparation and decoding. Live Telegram join and remote playout remain unverified.

## Speed and elapsed time

Lower is better. All times are milliseconds. The speed ratio divides the PyTgCalls median by the AyCalls median.

| Operation and completion point | AyCalls median / p95 | PyTgCalls median / p95 | Median speed ratio |
|---|---:|---:|---:|
| Fresh process imports Kurigram and the call library | 376.28 / 2344.69 | 459.28 / 2228.68 | 1.22× |
| Local MP3, first 200 ms of PCM | 1.14 / 1.58 | 119.44 / 122.69 | 104.9× |
| Local WAV, first 200 ms of PCM | 16.06 / 24.73 | 127.87 / 130.67 | 8.0× |
| Loopback HTTP MP3, first 200 ms of PCM | 2.06 / 2.49 | 121.91 / 124.94 | 59.1× |
| Local 720p MP4, first video frame and 200 ms of PCM | 6.23 / 7.13 | 241.99 / 270.20 | 38.8× |
| Ten parallel local MP3 starts, all ten with 200 ms of PCM | 20.23 / 24.96 | 773.56 / 967.65 | 38.2× |
| Complete 30-second MP3 decode to PCM | 30.00 / 36.95 | 85.82 / 139.16 | 2.86× |

- The complete decode produced **5,760,000 bytes** of 48 kHz stereo signed 16-bit PCM on each side, with identical SHA-256 hashes across all samples. Median CPU time including subprocesses was **40.33 ms vs 88.49 ms**. That is about **1,000× vs 350× real-time** for offline decoding of this fixture.
- PyTgCalls took **174.62 ms** median for local MP3 startup with its default video auto-detection. Audio-only rows use its explicit video-ignore option to match the AyCalls workload.
- Cold-import samples varied sharply on this host. Median import peak RSS was **90.10 MiB for AyCalls** and **91.02 MiB for PyTgCalls**, with the higher p95 elapsed time on AyCalls.
- The published README table describes live Telegram results. This audit measured local media preparation, with no Telegram signaling, native sender queue, RTP encoding, network transport, or remote playout in the timing boundary. The repo's **117× faster `play()`** package description remains unverified as a general claim. [README table](../README.md#L63) · [Package metadata](../pyproject.toml#L8)

### Method

Linux x86-64 VM with four logical AMD EPYC 9J45 CPUs, CPython 3.12.3, system FFmpeg 6.1.1, Kurigram 2.2.28, tgcrypto 1.2.5, and uvloop 0.24.0 on both sides. AyCalls used PyAV 19.0.2 and aiortc 1.17.2. The two libraries were installed in isolated environments. The fixtures were a generated 30-second tone in MP3 and WAV and a five-second H.264/AAC MP4 at 1280×720, 30 fps. The HTTP case served the same MP3 over IPv4 loopback. Local audio settings were 48 kHz stereo signed 16-bit PCM on both sides.

Each reported case used 25 measured samples and two warmups, with 25 independently spawned processes per library for the fresh-import row. The benchmark alternated which library ran first across media cases and interleaved cold import runs. P95 is nearest rank. AyCalls used the player’s 200 ms prefetch and verified all ten PCM frames were buffered. PyTgCalls used its `MediaStream` preparation path and ran the FFmpeg command it generated, reading the same 38,400 bytes. Video readiness required a full 720p YUV420P frame. Complete decode used the underlying decoders and excluded stream probing for both. Timed results end at media readiness for startup and after decoder cleanup for complete decode. [Benchmark script](benchmark.py) · [Raw samples and versions](results.json)

### Existing benchmark review

The checked-in benchmark ran to completion. Its AyCalls startup rows wait on the default **100 ms** prefetch while the PyTgCalls audio path reads **200 ms**, and the concurrent PyTgCalls case stops at stream registration without verifying PCM output. The throughput row explicitly calls the Opus encoder on AyCalls and pushes external PCM into a disconnected NTgCalls instance on the other side. Its parent-process CPU metric also excludes the FFmpeg child. The `--ay-python` and `--py-python` command in the README runs a local harness, so it cannot reproduce that table's live Telegram timings by itself. [AyCalls default](../aytgcalls/config.py#L132) · [Historical harness at 302ec92](https://github.com/Sinchu-xD/aytgcalls/blob/302ec92/examples/scripts/benchmark_vs_pytgcalls.py)

## Confirmed correctness findings

Each row corresponds to an offline regression check. The checks assert the expected behavior and failed on the audited tree. Call tests simulate Telegram replies or transport boundaries locally. [Targeted tests](test_audit_findings.py) · [Check output](checks.txt)

| Priority | Finding | Evidence and impact |
|---|---|---|
| High | Clips shorter than the prefetch can play silence | A 50 ms WAV produced three buffered frames and zero audio frames over 12 RTP track reads with the default 100 ms prefetch. The track provider waits on priming and a final short decode leaves that gate closed. [Provider](../aytgcalls/player/player.py#L238) · [Decoder completion](../aytgcalls/player/player.py#L1011) |
| High | Failed joins consume call capacity | With a one-call limit, a failed initial join left an unconnected factory entry that occupies the only slot. [Factory capacity](../aytgcalls/call/factory.py#L163) · [Join entry point](../aytgcalls/call/factory.py#L204) |
| High | A rejected play request can still join a call | The invalid-source test received `InvalidAudioSource` and then observed the sibling join coroutine complete. Playback can leave behind an idle call or trigger enabled auto-start side effects. [Play startup](../aytgcalls/call/group_call.py#L522) |
| High | Hydrogram discovery rejects valid Hydrogram peers | Using Hydrogram 0.2.0 raw types, discovery raised `NotInGroup` for its own `InputPeerChannel`. The main discovery path uses Kurigram/Pyrogram type checks. [Adapter](../aytgcalls/adapters/pyrogram_family.py#L104) · [Discovery](../aytgcalls/telegram/discovery.py#L431) |
| Medium | Simultaneous first requests race on the same chat | Two overlapping factory `get_or_create()` calls returned one joined call and one `AlreadyJoined`. [Factory](../aytgcalls/call/factory.py#L204) · [Join lock](../aytgcalls/call/group_call.py#L289) |
| Medium | A second `AyClient.start()` discards the call registry | The second start lost an existing call without closing it. Later control and shutdown operations use the replacement registry. [Client startup](../aytgcalls/client.py#L164) |
| Medium | Call-ID subscriptions miss late connection updates | A real Telethon 1.46.0 raw connection update reached the adapter, but its only call subscriber saw zero callbacks. The event has no call ID and is dispatched only to wildcard listeners. The Pyrogram-family router has the same dispatch shape by inspection. [Telethon dispatch](../aytgcalls/adapters/telethon.py#L428) · [Pyrogram-family dispatch](../aytgcalls/telegram/updates.py#L104) · [Telegram update schema](https://core.telegram.org/constructor/updateGroupCallConnection) |
| Medium | Auto-pause can trigger while a listener remains | After seeing two listeners, a delta showing only one departure triggered pause. The implementation determines occupancy from one update. [Auto-pause logic](../aytgcalls/call/group_call.py#L1000) · [Telegram participant updates](https://core.telegram.org/constructor/updateGroupCallParticipants) |
| Medium | Built-in extraction ignores the configured fallback order | With YouTube configured to use only `yt_dlp`, a normal `play("yt:…")` request still called the existing `search_aytube` path. [Player routing](../aytgcalls/player/player.py#L322) · [Registry routing](../aytgcalls/media/extractors.py#L243) |
| Low | Failed ring-buffer reads consume a frame and strand its slot | An undersized destination raised after removing the frame from the queue and before returning the slot to the free list. [Ring buffer](../aytgcalls/media/buffer.py#L182) |

## Test and build results

| Check | Result |
|---|---|
| Full working-tree suite | **306 passed, 2 failed** in 45.27 s. The live YouTube query and URL resolution tests failed. Diagnostic logs show YouTube's sign-in/bot challenge. JioSaavn passed during the run. |
| Committed baseline `302ec92` | **297 passed, 2 failed** in 44.57 s, with the same YouTube failures. All nine added engine-upgrade tests passed on the working tree. |
| Coverage run | **306 passed**, 2 live YouTube tests deselected. Coverage.py reported **70%** with branch measurement enabled. Player was 79%, group call 69%, Pyrogram-family adapters 59%, Telethon adapter 14%, YouTube wrapper 15%, and the fast YouTube extractor 12%. |
| Targeted correctness probes | **10 reproduced failures**. The targeted file runs separately from the default pytest suite. |
| Local WebRTC integration | Passed ICE/DTLS/SRTP/RTP loopback, group join and leave, playback controls and cleanup. |
| Static checks | Ruff, mypy across 48 source files, `git diff --check`, and Python 3.10 syntax parsing passed. Runtime testing used Python 3.12.3. |
| Packaging | Wheel and sdist built, Twine validation passed, and both benchmark environments passed `pip check`. The wheel also imported in a clean runtime environment. The build emitted the setuptools license metadata deprecation. |
| Dependency advisories | pip-audit 2.10.1 reported zero known PyPI advisories across 35 distributions in a fresh wheel install with the fast, AyTube and Saavn extras. The scan covers Python distribution records. System FFmpeg, bundled native libraries and custom application integrations are outside that scope. [Scan output](dependencies.json) · [pip-audit](https://github.com/pypa/pip-audit) |
| Live Telegram | The live check reported missing `API_ID`, `API_HASH`, `STRING_SESSION`, and `TEST_CHAT_ID`. The tracked shell wrapper also points at an absent `_live_test.py`. Real Telegram join, remote playout, provider timing comparisons and reconnect behavior remain unverified. [Live check](../examples/scripts/live_check.py#L38) · [Shell wrapper](../run_live_test.sh#L6) |
| CI and Docker | The only checked-in workflow builds docs. This host lacked a Docker runtime, so the working-tree Dockerfile was reviewed as source. [Workflow](../.github/workflows/docs.yml) · [Dockerfile](../Dockerfile) |

## Reproduce

Run these commands from the repository root on Linux with FFmpeg and FFprobe available.

```bash
python3 -m venv /tmp/ay-audit-env
python3 -m venv /tmp/py-audit-env
/tmp/ay-audit-env/bin/python -m pip install '.[dev,kurigram,fast,aytube,saavn]' \
  'telethon==1.46.0' 'hydrogram==0.2.0' coverage
/tmp/py-audit-env/bin/python -m pip install 'py-tgcalls==3.0.1' 'ntgcalls==3.0.7' \
  'kurigram==2.2.28' 'uvloop==0.24.0' 'tgcrypto==1.2.5'

/tmp/ay-audit-env/bin/python -m pytest -ra
/tmp/ay-audit-env/bin/python -m pytest -ra audit/test_audit_findings.py
/tmp/ay-audit-env/bin/python -m coverage run --branch --source=aytgcalls -m pytest \
  -k 'not test_search_aytube_resolution and not test_resolve_url'
/tmp/ay-audit-env/bin/python -m coverage report

env -u PYTHONPATH OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  /tmp/ay-audit-env/bin/python audit/benchmark.py \
  --ay-python /tmp/ay-audit-env/bin/python --py-python /tmp/py-audit-env/bin/python \
  --output /tmp/ay-audit-results.json
```
