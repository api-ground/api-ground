"""Supervision of the bot worker process.

Responsibilities: build the child environment, spawn it, stream its log file
into the :class:`~host.logs.LogBus`, detect exits, stop it gracefully and
restart it after a crash when the user allows that.

All public methods are safe to call from the GUI thread; blocking waits happen on
background threads and report progress through the event queue.
"""

from __future__ import annotations

import os
import queue
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from host import paths, protocol
from host.logs import LogBus, LogTail, strip_ansi
from host.settings import Settings

STOPPED = "중지"
STARTING = "시작 중"
RUNNING = "실행 중"
STOPPING = "중지 중"
RESTARTING = "재시작 대기"
CRASHED = "오류"

BACKOFF = (3, 5, 10, 20, 30, 60)
STABLE_SECONDS = 60.0
MAX_SESSION_LOGS = 25
KEEP_ERR_FILES = 5


@dataclass
class ProcessSnapshot:
    state: str = STOPPED
    pid: int = 0
    started_at: float = 0.0
    stopped_at: float = 0.0
    exit_code: int | None = None
    restarts: int = 0
    web_url: str = ""
    ready_user: str = ""
    last_error: str = ""
    next_restart_in: float = 0.0
    log_path: str = ""


def port_free(host: str, port: int, timeout: float = 0.6) -> bool:
    """True when nothing is listening on ``host:port``."""
    family = socket.AF_INET
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "", None) else host
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(timeout)
        sock.bind((probe_host, int(port)))
        return True
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


class BotProcess:
    """Starts, watches and stops ``VendingBotHost.exe --bot-worker``."""

    def __init__(
        self,
        settings_provider: Callable[[], Settings],
        log_bus: LogBus,
        events: "queue.Queue[tuple[str, dict]] | None" = None,
        command: list[str] | None = None,
    ) -> None:
        self._settings = settings_provider
        self.log_bus = log_bus
        self.events: "queue.Queue[tuple[str, dict]]" = events or queue.Queue()
        self._command_override = list(command) if command else None
        self.snapshot = ProcessSnapshot()
        self._proc: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self._tail: LogTail | None = None
        self._reader_thread: threading.Thread | None = None
        self._watch_thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._active_attempt = 0
        self._err_file: Path | None = None
        self._err_path: Path | None = None

    # ------------------------------------------------------------------ events
    def _emit(self, kind: str, **payload) -> None:
        try:
            self.events.put((kind, payload))
        except Exception:
            pass

    # ------------------------------------------------------------------ helpers
    def _command(self) -> list[str]:
        if self._command_override:
            return list(self._command_override)
        if paths.is_frozen():
            return [sys.executable, "--bot-worker"]
        return [sys.executable, str(paths.app_dir() / "app.py"), "--bot-worker"]

    def _creation_flags(self) -> int:
        if os.name == "nt":
            return 0x08000000  # CREATE_NO_WINDOW
        return 0

    def _new_session_log(self) -> Path:
        logs = paths.logs_dir()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = logs / f"run-{stamp}-{int(time.time() * 1000) % 1000:03d}.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        self._prune(logs)
        return path

    @staticmethod
    def _prune(logs: Path, keep: int = MAX_SESSION_LOGS) -> None:
        try:
            items = sorted(logs.glob("run-*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return
        for old in items[keep:]:
            try:
                old.unlink()
            except OSError:
                pass

    def _build_env(self, log_path: Path, stop_path: Path) -> dict[str, str]:
        settings = self._settings()
        env = os.environ.copy()
        env.update(settings.worker_env())
        env["VENDING_HOST_LOG"] = str(log_path)
        env["VENDING_HOST_STOPFILE"] = str(stop_path)
        env["VENDING_HOST_DATA_DIR"] = str(paths.resolve_data_dir(settings.data_dir))
        env["VENDING_HOST_EXE_DIR"] = str(paths.app_dir())
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        # Never inherit a stale token from the user's environment.
        if not settings.token:
            env.pop("DISCORD_TOKEN", None)
        return env

    # ------------------------------------------------------------------- public
    @property
    def alive(self) -> bool:
        proc = self._proc
        return bool(proc and proc.poll() is None)

    def uptime(self) -> float:
        if not self.alive or not self.snapshot.started_at:
            return 0.0
        return max(0.0, time.time() - self.snapshot.started_at)

    def state(self) -> str:
        return self.snapshot.state

    def start(self) -> tuple[bool, str]:
        """Start the worker.  Returns ``(started, message)``."""
        with self._lock:
            if self.alive:
                return False, "이미 실행 중입니다."
            settings = self._settings()
            problems = [p for p in settings.problems() if "비밀번호" not in p]
            if problems:
                return False, problems[0]
            if not port_free(settings.web_host(), settings.port):
                return False, (
                    f"포트 {settings.port}이(가) 이미 사용 중입니다. "
                    "다른 봇/프로그램을 종료하거나 '웹 패널' 포트를 바꿔 주세요."
                )
            log_path = self._new_session_log()
            stop_path = paths.stop_file_path()
            try:
                if stop_path.exists():
                    stop_path.unlink()
            except OSError:
                pass
            env = self._build_env(log_path, stop_path)
            err_path = log_path.with_suffix(".err")
            try:
                err_fh = open(err_path, "w", encoding="utf-8", errors="replace")
            except Exception:
                err_fh = subprocess.DEVNULL  # type: ignore[assignment]
            self._err_file = err_fh if hasattr(err_fh, "write") else None
            self._err_path = err_path
            self._stopping.clear()
            self.snapshot = ProcessSnapshot(
                state=STARTING,
                started_at=time.time(),
                restarts=self.snapshot.restarts,
                log_path=str(log_path),
            )
            self.snapshot.pid = 0
            try:
                proc = subprocess.Popen(
                    self._command(),
                    cwd=str(paths.app_dir()),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=err_fh,
                    creationflags=self._creation_flags(),
                    close_fds=(os.name != "nt"),
                )
            except Exception as exc:
                self.snapshot.state = CRASHED
                self.snapshot.last_error = f"{type(exc).__name__}: {exc}"
                self.log_bus.add(f"[host] 실행 실패: {self.snapshot.last_error}", "오류")
                self._emit("state", state=CRASHED, message=self.snapshot.last_error)
                return False, f"실행 파일을 시작하지 못했습니다: {exc}"
            self._proc = proc
            self.snapshot.pid = int(proc.pid or 0)
            self.log_bus.add(f"[host] 세션 시작 (PID {proc.pid}) · 로그 {log_path.name}")
            self._tail = LogTail(log_path)
            self._start_reader(log_path)
            self._start_watcher(proc)
            self._emit("state", state=STARTING, pid=self.snapshot.pid, log_path=str(log_path))
            return True, "시작했습니다."

    def _start_reader(self, log_path: Path) -> None:
        def loop() -> None:
            tail = self._tail or LogTail(log_path)
            idle = 0.0
            while True:
                wrote = False
                for line in tail.read_new():
                    wrote = True
                    payload = protocol.decode(line)
                    if payload is not None:
                        self._handle_marker(payload)
                        continue
                    self.log_bus.add(line)
                    self._emit("log", line=strip_ansi(line))
                if wrote:
                    idle = 0.0
                else:
                    idle += 0.15
                proc = self._proc
                if proc is None:
                    break
                if proc.poll() is not None and not wrote:
                    # one final drain then leave
                    for line in tail.read_new(flush=True):
                        payload = protocol.decode(line)
                        if payload is not None:
                            self._handle_marker(payload)
                        else:
                            self.log_bus.add(line)
                            self._emit("log", line=strip_ansi(line))
                    break
                if idle > 3600:
                    break
                time.sleep(0.15)

        self._reader_thread = threading.Thread(target=loop, name="log-reader", daemon=True)
        self._reader_thread.start()

    def _handle_marker(self, payload: dict) -> None:
        kind = str(payload.get("t") or "")
        if kind == protocol.EV_READY:
            self.snapshot.state = RUNNING
            self.snapshot.ready_user = str(payload.get("user") or "")
            self.snapshot.started_at = self.snapshot.started_at or time.time()
            self.log_bus.add(f"[host] 디스코드 로그인 완료: {self.snapshot.ready_user or '봇'}", "정보")
            self._emit("state", state=RUNNING, user=self.snapshot.ready_user)
        elif kind == protocol.EV_WEB_PANEL:
            self.snapshot.web_url = str(payload.get("url") or "")
            self._emit("webpanel", url=self.snapshot.web_url)
        elif kind == protocol.EV_LOGIN_FAIL:
            self.snapshot.last_error = str(payload.get("message") or "로그인 실패")
            self.log_bus.add(f"[host] 디스코드 로그인 실패: {self.snapshot.last_error}", "오류")
            self._emit("login_fail", message=self.snapshot.last_error)
        elif kind == protocol.EV_CONFIG_ERROR:
            self.snapshot.last_error = str(payload.get("message") or "설정 오류")
            self.log_bus.add(f"[host] 설정 오류: {self.snapshot.last_error}", "오류")
            self._emit("config_error", message=self.snapshot.last_error)
        elif kind == protocol.EV_CRASH:
            self.snapshot.last_error = str(payload.get("message") or "오류")
            self._emit("crash", message=self.snapshot.last_error)
        elif kind == protocol.EV_INFO:
            msg = str(payload.get("msg") or "")
            if msg:
                self.log_bus.add(f"[host] {msg}", "정보")

    def _start_watcher(self, proc: subprocess.Popen) -> None:
        def loop() -> None:
            code = proc.wait()
            self._after_exit(code)

        self._watch_thread = threading.Thread(target=loop, name="watchdog", daemon=True)
        self._watch_thread.start()

    def _after_exit(self, code: int) -> None:
        self.snapshot.exit_code = int(code) if code is not None else None
        self.snapshot.stopped_at = time.time()
        uptime = max(0.0, self.snapshot.stopped_at - (self.snapshot.started_at or self.snapshot.stopped_at))
        self._append_err_file()
        stopping = self._stopping.is_set()
        self._proc = None
        settings = self._settings()
        if stopping:
            self.snapshot.state = STOPPED
            self.snapshot.web_url = ""
            self.log_bus.add("[host] 정지했습니다.")
            self._emit("state", state=STOPPED, code=code)
            return
        self.snapshot.web_url = ""
        if int(code or 0) == 0:
            # The bot closed itself cleanly (e.g. someone stopped it elsewhere).
            self.snapshot.state = STOPPED
            self.snapshot.restarts = 0
            self.log_bus.add("[host] 봇이 스스로 종료했습니다.")
            self._emit("state", state=STOPPED, code=0)
            return
        self.snapshot.state = CRASHED
        reason = {
            0: "정상 종료",
            2: "디스코드 로그인 실패(토큰 확인 필요)",
            3: "설정 오류",
        }.get(int(code or 0), f"비정상 종료(코드 {code})")
        self.log_bus.add(f"[host] 프로세스 종료: {reason}", "경고" if code == 0 else "오류")
        self._emit("state", state=CRASHED, code=code)
        if int(code or 0) in (2, 3):
            self.snapshot.restarts = 0
            return
        if not settings.auto_restart:
            return
        if uptime >= STABLE_SECONDS:
            self._active_attempt = 0
        if self.snapshot.restarts >= len(BACKOFF) * 2:
            self.log_bus.add("[host] 자동 재시작 한도(12회)에 도달해 멈춥니다.", "오류")
            self._emit("state", state=CRASHED, code=code, give_up=True)
            return
        delay = BACKOFF[min(self.snapshot.restarts, len(BACKOFF) - 1)]
        self.snapshot.restarts += 1
        self.snapshot.state = RESTARTING
        self.snapshot.next_restart_in = float(delay)
        self.log_bus.add(f"[host] {delay}초 뒤 자동 재시작합니다 ({self.snapshot.restarts}회차).", "경고")
        self._emit("state", state=RESTARTING, delay=delay, restarts=self.snapshot.restarts)

        def later() -> None:
            remaining = float(delay)
            while remaining > 0:
                time.sleep(0.25)
                remaining -= 0.25
                self.snapshot.next_restart_in = max(0.0, remaining)
                if self._stopping.is_set():
                    return
            self.snapshot.next_restart_in = 0.0
            ok, msg = self.start()
            if not ok:
                self.log_bus.add(f"[host] 자동 재시작 실패: {msg}", "오류")
                self.snapshot.state = CRASHED
                self._emit("state", state=CRASHED, message=msg)

        threading.Thread(target=later, name="auto-restart", daemon=True).start()

    def _append_err_file(self) -> None:
        path = self._err_path
        fh = self._err_file
        if fh is not None:
            try:
                fh.close()
            except Exception:
                pass
            self._err_file = None
        if not path or not path.exists():
            return
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return
        if text:
            self.log_bus.add_lines("[host] stderr:\n" + text)
        try:
            if path.stat().st_size == 0:
                path.unlink()
        except OSError:
            pass

    def stop(self, timeout: float = 20.0, on_done: Callable[[], None] | None = None) -> None:
        """Ask the worker to shut down; returns immediately unless ``wait``."""
        proc = self._proc
        if proc is None or proc.poll() is not None:
            self.snapshot.state = STOPPED
            self._emit("state", state=STOPPED)
            return
        self._stopping.set()
        self.snapshot.state = STOPPING
        self._emit("state", state=STOPPING)

        def worker() -> None:
            stop_path = paths.stop_file_path()
            try:
                stop_path.write_text("stop", encoding="utf-8")
            except OSError:
                pass
            deadline = time.time() + max(2.0, float(timeout))
            while time.time() < deadline:
                if proc.poll() is not None:
                    break
                time.sleep(0.2)
            if proc.poll() is None:
                self.log_bus.add("[host] 정상 종료 신호에 응답하지 않아 강제 종료합니다.", "경고")
                try:
                    proc.terminate()
                except Exception:
                    pass
                for _ in range(25):
                    if proc.poll() is not None:
                        break
                    time.sleep(0.2)
            if proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                if stop_path.exists():
                    stop_path.unlink()
            except OSError:
                pass
            if on_done:
                try:
                    on_done()
                except Exception:
                    pass

        threading.Thread(target=worker, name="stopper", daemon=True).start()

    # Non-blocking convenience used by the GUI's 확인대화상자.
    def stop_blocking(self, timeout: float = 20.0) -> int | None:
        self.stop(timeout=timeout)
        proc = self._proc
        deadline = time.time() + float(timeout) + 6.0
        while time.time() < deadline:
            if proc is not None and proc.poll() is not None:
                return proc.poll()
            if self._proc is None:
                return self.snapshot.exit_code
            time.sleep(0.1)
        return None

    def restart(self) -> tuple[bool, str]:
        if self.alive:
            self.stop_blocking(timeout=20.0)
        self._stopping.clear()
        return self.start()

    def shutdown(self) -> None:
        """Best-effort stop used when the window closes."""
        if self.alive:
            self.stop_blocking(timeout=8.0)
