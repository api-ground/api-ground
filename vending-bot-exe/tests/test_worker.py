"""Process-supervision and worker end-to-end tests.

Two layers:

* the supervisor is driven with ``tests/fake_worker.py`` (deterministic);
* the real ``app.py --bot-worker`` is started once with an invalid token to prove
  the environment hand-off, runtime import, log file and exit-code mapping work
  in a real child process (this needs network to discord.com and is skipped
  without it).
"""

from __future__ import annotations

import os
import queue
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from host import paths  # noqa: E402
from host import settings as settings_mod  # noqa: E402
from host.logs import LogBus  # noqa: E402
from host.process import CRASHED, RESTARTING, RUNNING, STARTING, STOPPED, BotProcess  # noqa: E402

FAKE = str(Path(__file__).resolve().parent / "fake_worker.py")


class _PatchedPaths:
    def __init__(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self._saved: dict = {}

    def __enter__(self) -> "_PatchedPaths":
        for name, value in (
            ("app_dir", lambda: self.tmp),
            ("config_dir", lambda: self.tmp),
            ("logs_dir", lambda: self.tmp / "logs"),
            ("stop_file_path", lambda: self.tmp / "worker.stop"),
        ):
            self._saved[name] = getattr(paths, name)
            setattr(paths, name, value)
        (self.tmp / "logs").mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, *exc) -> None:
        for name, value in self._saved.items():
            setattr(paths, name, value)


def _settings(port: int, auto_restart: bool = False) -> settings_mod.Settings:
    s = settings_mod.Settings(token="x" * 40, guild_id="1", port=port, auto_restart=auto_restart)
    s.ensure_generated()
    return s


def _wait(predicate, timeout=25.0, interval=0.1) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(interval)
    return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _drain(events: "queue.Queue") -> list[tuple[str, dict]]:
    out = []
    while True:
        try:
            out.append(events.get_nowait())
        except queue.Empty:
            return out


def test_supervisor_happy_path() -> None:
    with _PatchedPaths():
        settings = _settings(_free_port())
        bus = LogBus()
        events: "queue.Queue" = queue.Queue()
        env = {"FAKE_WORKER_MODE": "ok", "FAKE_WORKER_LIFETIME": "2"}
        proc = BotProcess(lambda: settings, bus, events)
        proc._command_override = [sys.executable, FAKE]
        os.environ.update(env)
        try:
            ok, message = proc.start()
            assert ok, message
            assert _wait(lambda: proc.snapshot.state == RUNNING, timeout=20), proc.snapshot.state
            assert proc.snapshot.web_url == "http://127.0.0.1:8765"
            assert _wait(lambda: proc.snapshot.state == STOPPED, timeout=20), proc.snapshot.state
            text = bus.to_text()
            assert "fake worker starting" in text
            assert "happy path" in text or "디스코드 로그인 완료" in text
            states = [p.get("state") for k, p in _drain(events) if k == "state"]
            assert STARTING in states
            assert proc.snapshot.exit_code == 0
        finally:
            os.environ.pop("FAKE_WORKER_MODE", None)
            os.environ.pop("FAKE_WORKER_LIFETIME", None)
            proc.shutdown()


def test_supervisor_stop_is_graceful() -> None:
    with _PatchedPaths() as p:
        settings = _settings(_free_port())
        bus = LogBus()
        events: "queue.Queue" = queue.Queue()
        proc = BotProcess(lambda: settings, bus, events)
        proc._command_override = [sys.executable, FAKE]
        os.environ["FAKE_WORKER_MODE"] = "ok"
        os.environ["FAKE_WORKER_LIFETIME"] = "60"
        try:
            ok, message = proc.start()
            assert ok, message
            assert _wait(lambda: proc.snapshot.state == RUNNING, timeout=20)
            proc.stop(timeout=15)
            assert _wait(lambda: proc.snapshot.state == STOPPED, timeout=20), proc.snapshot.state
            assert "stop signal received" in bus.to_text()
            assert not (p.tmp / "worker.stop").exists()
        finally:
            os.environ.pop("FAKE_WORKER_MODE", None)
            os.environ.pop("FAKE_WORKER_LIFETIME", None)
            proc.shutdown()


def test_supervisor_crash_restarts() -> None:
    with _PatchedPaths():
        settings = _settings(_free_port(), auto_restart=True)
        bus = LogBus()
        events: "queue.Queue" = queue.Queue()
        proc = BotProcess(lambda: settings, bus, events)
        proc._command_override = [sys.executable, FAKE]
        os.environ["FAKE_WORKER_MODE"] = "crash"
        try:
            ok, message = proc.start()
            assert ok, message
            assert _wait(lambda: proc.snapshot.state in (CRASHED, RESTARTING), timeout=20)
            assert _wait(lambda: proc.snapshot.restarts >= 1, timeout=20), proc.snapshot.restarts
            states = [p.get("state") for k, p in _drain(events) if k == "state"]
            assert CRASHED in states
        finally:
            os.environ.pop("FAKE_WORKER_MODE", None)
            proc._stopping.set()
            proc.shutdown()


def test_login_failure_does_not_restart() -> None:
    with _PatchedPaths():
        settings = _settings(_free_port(), auto_restart=True)
        bus = LogBus()
        events: "queue.Queue" = queue.Queue()
        proc = BotProcess(lambda: settings, bus, events)
        proc._command_override = [sys.executable, FAKE]
        os.environ["FAKE_WORKER_MODE"] = "login_fail"
        try:
            ok, message = proc.start()
            assert ok, message
            assert _wait(lambda: proc.snapshot.state == CRASHED, timeout=20)
            time.sleep(1.0)
            assert proc.snapshot.restarts == 0, "a bad token must not loop forever"
            assert proc.snapshot.exit_code == 2
            assert "Improper token" in bus.to_text()
        finally:
            os.environ.pop("FAKE_WORKER_MODE", None)
            proc.shutdown()


def _network_ok() -> bool:
    try:
        with socket.create_connection(("discord.com", 443), timeout=6):
            return True
    except OSError:
        return False


def test_real_worker_invalid_token() -> None:
    """The genuine worker: env hand-off, runtime import, log file, exit code."""
    if not _network_ok():
        print("skip: discord.com is not reachable")
        return
    with tempfile.TemporaryDirectory() as tmpname:
        tmp = Path(tmpname)
        log_file = tmp / "run.log"
        env = os.environ.copy()
        env.update(
            {
                "VENDING_HOST_LOG": str(log_file),
                "VENDING_HOST_DATA_DIR": str(tmp / "data"),
                "VENDING_HOST_STOPFILE": str(tmp / "worker.stop"),
                "DISCORD_TOKEN": "MTIzNDU2Nzg5MDEyMzQ1Njc4.Gabcd.zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz",
                "DISCORD_GUILD_ID": "123456789012345678",
                "WEB_ADMIN_ID": "admin",
                "WEB_ADMIN_PASSWORD": "test-password-1",
                "WEB_JWT_SECRET": "j" * 32,
                "WEB_PANEL_HOST": "127.0.0.1",
                "WEB_PANEL_PORT": str(_free_port()),
                "DATA_DIR": str(tmp / "data"),
                "PYTHONIOENCODING": "utf-8",
            }
        )
        proc = subprocess.run(
            [sys.executable, str(ROOT / "app.py"), "--bot-worker"],
            env=env,
            cwd=str(ROOT),
            capture_output=True,
            timeout=180,
        )
        text = log_file.read_text(encoding="utf-8", errors="replace") if log_file.exists() else ""
        assert text, "worker produced no log output"
        assert "[host] runtime:" in text
        assert "worker starting" in text or "[host]" in text
        assert proc.returncode in (1, 2), f"unexpected exit {proc.returncode}: {proc.stderr[-800:]!r}"
        assert "Improper token" in text or "LoginFailure" in text or "login" in text.lower()
        print(f"real worker exit={proc.returncode} log={len(text)} bytes")


def _run_all() -> int:
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            started = time.time()
            try:
                fn()
            except Exception as exc:
                failures += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
                import traceback

                traceback.print_exc()
            else:
                print(f"ok   {name} ({time.time() - started:.1f}s)")
    print(f"\n{'PASSED' if not failures else 'FAILED'} - {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(_run_all())
