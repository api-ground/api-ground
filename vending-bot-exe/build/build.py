#!/usr/bin/env python3
"""Build VendingBotHost.exe with PyInstaller.

    python build/build.py            # normal build
    python build/build.py --check    # only verify spec/tooling, no build

The script is used by ``.github/workflows/build-exe.yml`` and works the same on
a developer machine.  It prints the artifact path, size and SHA-256, and checks
the PE header so a broken build never passes silently.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "build" / "VendingBotHost.spec"
DIST = ROOT / "dist"
WORK = ROOT / "build" / "work"
EXE_NAME = "VendingBotHost.exe"


def _require(module: str, hint: str) -> None:
    try:
        __import__(module)
    except Exception:
        print(f"[build] missing dependency '{module}'. {hint}")
        raise SystemExit(2)


def preflight() -> None:
    _require("PyInstaller", "pip install pyinstaller")
    _require("discord", "pip install -r requirements.txt")
    _require("aiohttp", "pip install -r requirements.txt")
    _require("aiosqlite", "pip install -r requirements.txt")
    _require("dotenv", "pip install -r requirements.txt")
    _require("customtkinter", "pip install -r requirements.txt")
    missing = [p for p in (SPEC, ROOT / "app.py", ROOT / "runtime" / "bot.py") if not p.exists()]
    if missing:
        raise SystemExit(f"[build] missing files: {missing}")
    print(f"[build] python {sys.version.split()[0]} on {sys.platform}")
    print(f"[build] spec: {SPEC}")


def run_pyinstaller() -> None:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        str(SPEC),
        "--noconfirm",
        "--clean",
        "--distpath",
        str(DIST),
        "--workpath",
        str(WORK),
    ]
    print("[build] " + " ".join(cmd))
    started = time.time()
    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode != 0:
        raise SystemExit(f"[build] PyInstaller failed with exit code {result.returncode}")
    print(f"[build] PyInstaller finished in {time.time() - started:.1f}s")


def verify() -> Path:
    exe = DIST / EXE_NAME
    if not exe.exists():
        raise SystemExit(f"[build] artifact missing: {exe}")
    data = exe.read_bytes()[:2]
    size = exe.stat().st_size
    if data != b"MZ":
        raise SystemExit(f"[build] not a PE executable (header={data!r})")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    print(f"[build] artifact : {exe}")
    print(f"[build] size     : {size:,} bytes ({size / 1024 / 1024:.1f} MB)")
    print(f"[build] sha256   : {digest}")
    return exe


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build VendingBotHost.exe")
    parser.add_argument("--check", action="store_true", help="preflight only")
    args = parser.parse_args(argv)

    preflight()
    if args.check:
        print("[build] preflight ok")
        return 0
    run_pyinstaller()
    exe = verify()
    if os.name == "nt":
        print("[build] ready to run: " + str(exe))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
