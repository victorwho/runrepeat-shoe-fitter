from __future__ import annotations

from pathlib import Path
import subprocess
import sys


def main() -> None:
    app_path = Path(__file__).with_name("visualizer_entry.py")
    raise SystemExit(
        subprocess.call(
            [sys.executable, "-m", "streamlit", "run", str(app_path)],
        )
    )
