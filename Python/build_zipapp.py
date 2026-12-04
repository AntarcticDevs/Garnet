from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "dist"
OUTPUT = OUTPUT_DIR / "main.pyz"
EXCLUDED = {"__pycache__", "tests", "dist", "main.pyz", "build_zipapp.py"}


def build() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="garnet-zipapp-") as temporary_directory:
        source = Path(temporary_directory) / "app"
        shutil.copytree(
            ROOT,
            source,
            ignore=shutil.ignore_patterns(*EXCLUDED, "*.pyc"),
        )
        subprocess.run(
            [sys.executable, "-m", "zipapp", str(source), "-o", str(OUTPUT)],
            check=True,
        )


if __name__ == "__main__":
    build()
