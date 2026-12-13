#!/usr/bin/env python3
"""Run the matched benchmark from its maintained entry point."""

from pathlib import Path
from runpy import run_path

if __name__ == "__main__":
    run_path(
        str(Path(__file__).resolve().parents[1] / "examples/scripts/benchmark_vs_pytgcalls.py"),
        run_name="__main__",
    )
