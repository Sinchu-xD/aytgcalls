"""Check the live verification exit status without a Telegram session."""

import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(("flags", "exit_code"), [([], 0), (["--require-live"], 2)])
def test_missing_live_credentials(flags: list[str], exit_code: int) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "live_check.py"
    credentials = {"API_ID", "API_HASH", "STRING_SESSION", "SESSION_STRING", "TEST_CHAT_ID"}
    env = {key: value for key, value in os.environ.items() if key not in credentials}
    result = subprocess.run(
        [sys.executable, str(script), *flags],
        capture_output=True,
        text=True,
        env=env,
        timeout=10,
        check=False,
    )
    assert result.returncode == exit_code, result.stderr
    assert "SKIPPED" in result.stdout
    assert "TEST_CHAT_ID" in result.stdout
