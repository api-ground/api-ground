#!/usr/bin/env python3
"""VendingBotHost - 데스크톱 실행기 (entry point)

세 가지 모드가 있습니다.

    VendingBotHost.exe                    데스크톱 GUI 실행 (기본)
    VendingBotHost.exe --bot-worker       봇 + 웹 패널 실행 (GUI가 띄우는 자식 프로세스)
    VendingBotHost.exe --selftest         번들 자체 점검 (--network, --gui 옵션)

The GUI process never imports the Discord bot; the worker child does.  Both live
in the same executable, which keeps the PyInstaller build to one file.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def _bootstrap_path() -> None:
    root = _project_root()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))


def _write_crash_report(exc: BaseException) -> Path | None:
    import time
    import traceback

    try:
        from host import paths

        logs = paths.logs_dir()
    except Exception:
        logs = Path(tempfile_dir())
    try:
        logs.mkdir(parents=True, exist_ok=True)
        path = logs / f"crash-{time.strftime('%Y%m%d-%H%M%S')}.log"
        path.write_text(
            "VendingBotHost crash report\n"
            f"python: {sys.version}\nfrozen: {getattr(sys, 'frozen', False)}\nexe: {sys.executable}\n\n"
            + "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            encoding="utf-8",
        )
        return path
    except Exception:
        return None


def tempfile_dir() -> str:
    import tempfile

    return tempfile.gettempdir()


def _dialog_error(title: str, message: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, message)
        root.destroy()
    except Exception:
        print(f"{title}: {message}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    _bootstrap_path()

    if any(a in ("-h", "--help") for a in args):
        print(__doc__)
        return 0
    if "--version" in args:
        from host import APP_VERSION

        print(f"VendingBotHost {APP_VERSION}")
        return 0

    if "--bot-worker" in args:
        from host.worker import run_worker

        return int(run_worker() or 0)

    if "--selftest" in args:
        from host import selftest

        forwarded = [a for a in args if a in ("--network", "--gui", "--json")]
        return int(selftest.main(forwarded))

    try:
        from host.gui.app_window import run_app

        return int(run_app() or 0)
    except SystemExit:
        raise
    except BaseException as exc:  # top-level guard: never die silently in a windowed exe
        report = _write_crash_report(exc)
        tail = f"\n\n로그: {report}" if report else ""
        _dialog_error(
            "자판기 봇 호스트 - 시작 실패",
            f"{type(exc).__name__}: {exc}{tail}",
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
