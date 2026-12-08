# Exceptions

Every failure mode in `aytgcalls` raises a subclass of [`AytgcallsError`](#aytgcallserror). Nothing is swallowed silently.

All classes below are exported directly from `aytgcalls`.

---

## Hierarchy

```text
AytgcallsError (Exception)
├── BotClientNotAllowed
├── GroupCallNotFound
├── NotInGroup
├── AlreadyJoined
├── NotJoined
├── AlreadyPlaying
├── NotPlaying
├── InvalidAudioSource
├── MediaSourceError
├── FFmpegError (returncode: int | None, stderr: str)
│   └── FFmpegNotInstalled
├── OpusError
├── TransportError
│   ├── ICEFailed
│   └── DTLSHandshakeFailed
└── TelegramCallError (rpc_error: BaseException | None, error_id: str | None)
```

---

## Base & State Exceptions

### `AytgcallsError`
Base class for every error raised by `aytgcalls`.

### `BotClientNotAllowed`
Raised when a bot session is used where a user session is required.

- A bot account cannot become a Telegram group-call participant. Pass a Kurigram **user** session (`API_ID` + `API_HASH` + `STRING_SESSION`) to [`GroupCall`](group-call.md) / [`AyClient`](client.md). Use the [Bot + Assistant pattern](../guides/bot-plus-assistant.md) for slash-command bots.

### Call & Playback State

| Exception | Meaning |
|---|---|
| `GroupCallNotFound` | No active voice chat in the target chat. |
| `NotInGroup` | The user session is not a member of the target chat. |
| `AlreadyJoined` | `join()` called while already joined. |
| `NotJoined` | An operation requiring an active call was attempted before joining. |
| `AlreadyPlaying` | `play()` called while a track is already playing and replace was not requested. |
| `NotPlaying` | `pause()`, `resume()`, or `skip()` called with nothing playing. |

---

## Media & Decoding Exceptions

| Exception | Meaning |
|---|---|
| `InvalidAudioSource` | The audio source is not a readable local file, nor an `http(s)` URL. |
| `MediaSourceError` | The source exists, but FFmpeg could not decode it. |
| `OpusError` | Opus encoding failed. |

### `FFmpegError`
FFmpeg exited non-zero or died mid-stream.

- `returncode: int | None` — process exit code if available
- `stderr: str` — captured FFmpeg stderr output

### `FFmpegNotInstalled` *(subclass of `FFmpegError`)*
The `ffmpeg` binary could not be found on `PATH` (or at `AYTGCALLS_FFMPEG`). Error message includes Debian/Ubuntu, Fedora, and macOS install instructions.

---

## Transport Exceptions

| Exception | Meaning |
|---|---|
| `TransportError` | Generic WebRTC transport failure. |
| `ICEFailed` | *(subclass of `TransportError`)* ICE connectivity checks never succeeded. |
| `DTLSHandshakeFailed` | *(subclass of `TransportError`)* The DTLS-SRTP handshake with Telegram's SFU failed. |

---

## `TelegramCallError`

Wraps a Telegram MTProto RPC error returned by a `phone.*` method. Known RPC errors are automatically matched via `EXPLANATIONS` (checking `rpc_error.ID`, `.id`, `.MESSAGE`, or substring match) to attach an actionable hint.

- `rpc_error: BaseException | None` — original Kurigram / Pyrogram RPC exception
- `error_id: str | None` — extracted Telegram error identifier (e.g. `"GROUPCALL_INVALID"`)

### Known RPC Explanations (`TelegramCallError.EXPLANATIONS`)

| Error ID | Actionable Hint |
|---|---|
| `DATA_JSON_INVALID` | Join payload JSON must contain `ssrc`/`ufrag`/`pwd`/`fingerprints` and must **not** contain an empty `ssrc-groups` array. |
| `GROUPCALL_INVALID` | The `InputGroupCall` is stale (voice chat restarted); re-run discovery to get a fresh call `id` / `access_hash`. |
| `GROUPCALL_FORBIDDEN` | Account is not allowed in that voice chat (kicked, banned, or call is restricted to admins). |
| `CHAT_ADMIN_REQUIRED` | Admin rights are required for this action; ask an admin to allow members to speak or promote the assistant account. |
| `GROUPCALL_SSRC_DUPLICATE_MUCH` | SSRC is still registered with the SFU from an uncleaned previous session; wait a few seconds and retry. |
| `JOIN_AS_PEER_INVALID` | The `join_as` peer is not allowed; use `phone.GetGroupCallJoinAs` for valid peers or pass `join_as=None`. |
| `PARTICIPANT_JOIN_MISSING` | The account is not currently a participant of the call. |
| `GROUPCALL_JOIN_MISSING` | The account is not currently joined to the call (the SFU dropped the session). |

---

## Catching Errors Cleanly

```python
from aytgcalls import (
    AytgcallsError,
    GroupCallNotFound,
    NotInGroup,
    TelegramCallError,
)

try:
    await client.play(chat_id, query)
except GroupCallNotFound:
    await msg.reply("Please start a voice chat first!")
except NotInGroup:
    await msg.reply("Assistant account is not in this group.")
except TelegramCallError as exc:
    await msg.reply(f"Telegram rejected the call ({exc.error_id}): {exc}")
except AytgcallsError as exc:
    await msg.reply(f"Playback failed: {exc}")
```
