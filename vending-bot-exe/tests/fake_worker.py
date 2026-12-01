"""A stand-in worker used by the supervisor tests.

It speaks the same marker protocol as ``host/worker.py`` so the lifecycle
(normal run, crash, auto restart, graceful stop) can be tested in a second.
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from host import protocol
from host.worker import prepare_output_streams

prepare_output_streams()

MODE = (os.getenv("FAKE_WORKER_MODE") or "ok").strip()
LIFETIME = float(os.getenv("FAKE_WORKER_LIFETIME") or "3")
STOPFILE = (os.getenv("VENDING_HOST_STOPFILE") or "").strip()


def emit(text: str) -> None:
    print(text, flush=True)


def main() -> int:
    emit("fake worker starting")
    emit("INFO discord.client: logging in using static token")
    if MODE == "crash":
        emit("Traceback (most recent call last):")
        emit("RuntimeError: boom")
        emit(protocol.encode(protocol.EV_CRASH, message="boom"))
        return 1
    if MODE == "login_fail":
        emit("discord.errors.LoginFailure: Improper token has been passed.")
        emit(protocol.encode(protocol.EV_LOGIN_FAIL, message="Improper token"))
        return 2
    emit(protocol.encode(protocol.EV_INFO, msg="happy path"))
    emit(protocol.encode(protocol.EV_WEB_PANEL, url="http://127.0.0.1:8765"))
    emit(protocol.encode(protocol.EV_READY, user="fake#0001", user_id=1))
    deadline = time.time() + LIFETIME
    while time.time() < deadline:
        if STOPFILE and os.path.exists(STOPFILE):
            emit("stop signal received")
            emit(protocol.encode(protocol.EV_EXITING, reason="stop"))
            try:
                os.remove(STOPFILE)
            except OSError:
                pass
            return 0
        time.sleep(0.1)
    emit("fake worker done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
