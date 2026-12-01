"""Filesystem layout for both the frozen ``.exe`` and a source checkout.

Rules that matter for a portable Windows build:

* When frozen by PyInstaller (``--onefile``), read-only bundled files live in
  ``sys._MEIPASS``; the ``.exe`` itself lives next to ``sys.executable``.
* Everything writable (config, data, backups, logs) is placed next to the
  ``.exe`` so the whole thing can live on a USB stick / a folder and move.
* If that directory is read-only (``Program Files``, a network share, ...) the
  writable side falls back to ``%APPDATA%\\VendingBotHost``.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from host import APP_NAME


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Directory that holds bundled (read-only) resources."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    # host/paths.py -> project root
    return Path(__file__).resolve().parent.parent


def app_dir() -> Path:
    """Directory of the executable (frozen) or of the project (source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def runtime_dir() -> Path:
    """Directory that must be on ``sys.path`` so that ``import bot`` works.

    In a PyInstaller bundle the bot modules live in the archive at the bundle
    root (see ``build/VendingBotHost.spec``), so the root itself is the answer.
    In a source checkout they are under ``runtime/``.
    """
    if is_frozen():
        return bundle_dir()
    return bundle_dir() / "runtime"


def assets_dir() -> Path:
    return bundle_dir() / "assets"


def _is_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=str(path), prefix=".wtest-", delete=True):
            pass
        return True
    except Exception:
        return False


def config_dir() -> Path:
    """Where ``host.json`` lives: next to the exe when possible."""
    local = app_dir()
    if _is_writable(local):
        return local
    roaming = os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
    if roaming:
        fallback = Path(roaming) / APP_NAME
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback
    fallback = Path.home() / f".{APP_NAME.lower()}"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def config_path() -> Path:
    return config_dir() / "host.json"


def backups_dir() -> Path:
    d = app_dir() / "backups"
    if _is_writable(d):
        return d
    d = config_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_data_dir(configured: str | None) -> Path:
    """Resolve the bot data directory from the setting or the default."""
    if configured and str(configured).strip():
        p = Path(str(configured).strip()).expanduser()
        if not p.is_absolute():
            p = app_dir() / p
        return p
    default = app_dir() / "data"
    if _is_writable(default):
        return default
    fallback = config_dir() / "data"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def logs_dir() -> Path:
    d = app_dir() / "logs"
    if _is_writable(d):
        return d
    d = config_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def stop_file_path() -> Path:
    """Signal file the GUI touches to ask the worker to shut down."""
    d = config_dir()
    return d / "worker.stop"


def open_in_file_manager(path: Path) -> None:
    """Reveal a folder in Explorer / Finder / the desktop file manager."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        import subprocess

        subprocess.Popen(["open", str(path)])
    else:
        import subprocess

        subprocess.Popen(["xdg-open", str(path)])
