"""The child process that actually hosts the Discord bot and web panel.

The GUI never imports the bot in its own process: it spawns this worker with
``--bot-worker``, so a bot crash cannot take the window down and "중지" is a real
process boundary.

Communication is file based on purpose.  A PyInstaller ``--windowed`` exe can end
up with ``sys.stdout is None``, so inherited pipes are not dependable on Windows:

* **logs out**  – the worker writes stdout/stderr to ``VENDING_HOST_LOG``.
* **stop**      – the GUI creates ``VENDING_HOST_STOPFILE``; a watcher thread
  closes the bot gracefully.
* **state**     – marker lines (:mod:`host.protocol`) inside the same log file.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
import traceback

from host import protocol


def _log_path() -> str | None:
    return (os.getenv("VENDING_HOST_LOG") or "").strip() or None


class _LogStream:
    """Minimal text stream that writes UTF-8 lines straight to the log file."""

    def __init__(self, fh) -> None:
        self._fh = fh
        self.encoding = "utf-8"
        self.errors = "replace"

    def write(self, text: str) -> int:
        if not text:
            return 0
        try:
            text = str(text).replace("\r\n", "\n").replace("\r", "\n")
            self._fh.write(text)
            if "\n" in text or len(text) > 400:
                self._fh.flush()
            return len(text)
        except Exception:
            return 0

    def flush(self) -> None:
        try:
            self._fh.flush()
        except Exception:
            pass

    def isatty(self) -> bool:
        return False

    def writable(self) -> bool:
        return True

    def close(self) -> None:
        self.flush()


def _emit(event: str, **payload) -> None:
    line = protocol.encode(event, **payload)
    stream = sys.stdout
    try:
        if stream is not None:
            stream.write(line + "\n")
            stream.flush()
    except Exception:
        pass


def prepare_output_streams() -> object | None:
    """Send stdout/stderr to the session log file the GUI reads."""
    path = _log_path()
    if not path:
        return None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except Exception:
        pass
    try:
        fh = open(path, "a", encoding="utf-8", errors="replace", buffering=1, newline="\n")
    except Exception:
        return None
    stream = _LogStream(fh)
    sys.stdout = stream  # type: ignore[assignment]
    sys.stderr = stream  # type: ignore[assignment]
    return fh


def _prepare_logging() -> None:
    import logging

    level_name = (os.getenv("VENDING_HOST_LOG_LEVEL") or "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    try:
        logging.basicConfig(
            level=level,
            stream=sys.stderr,
            format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
            datefmt="%H:%M:%S",
            force=True,
        )
        logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
        logging.getLogger("asyncio").setLevel(logging.WARNING)
    except Exception:
        pass


def _start_stop_watcher(stop_path: str, bot_ref: dict) -> threading.Event:
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            if os.path.exists(stop_path):
                _emit(protocol.EV_INFO, msg="stop signal received")
                _graceful_close(bot_ref)
                try:
                    os.remove(stop_path)
                except OSError:
                    pass
                return
            time.sleep(0.25)

    threading.Thread(target=loop, name="stop-watcher", daemon=True).start()
    return stop


def _graceful_close(bot_ref: dict) -> None:
    """Close the Discord client from outside its event loop thread."""
    bot = bot_ref.get("bot")
    if bot is None:
        _emit(protocol.EV_EXITING, reason="stop-before-start")
        return
    loop = getattr(bot, "loop", None)
    if loop is None or loop.is_closed():
        _emit(protocol.EV_EXITING, reason="stop")
        return
    try:
        # bot.close() makes run() return normally instead of raising.
        fut = asyncio.run_coroutine_threadsafe(bot.close(), loop)
        fut.result(timeout=20)
        _emit(protocol.EV_EXITING, reason="stop")
    except Exception as exc:  # pragma: no cover - depends on live gateway
        _emit(protocol.EV_EXITING, reason=f"stop-error:{type(exc).__name__}")


def _install_runtime_hooks(bot) -> None:
    """Attach listeners without editing the upstream bot source."""

    async def _on_ready() -> None:  # pragma: no cover - needs a live gateway
        user = getattr(bot, "user", None)
        _emit(
            protocol.EV_READY,
            user=str(user) if user else "",
            user_id=int(getattr(user, "id", 0) or 0),
            guilds=len(getattr(bot, "guilds", []) or []),
        )

    def _on_disconnect() -> None:  # pragma: no cover
        _emit(protocol.EV_INFO, msg="gateway disconnected")

    for name, handler in (("on_ready", _on_ready), ("on_disconnect", _on_disconnect)):
        try:
            bot.listen(name)(handler)
        except Exception:
            try:
                bot.add_listener(handler, name)
            except Exception:
                pass


def run_worker() -> int:
    """Entry point for ``VendingBotHost.exe --bot-worker``."""
    started = time.time()
    fh = prepare_output_streams()
    _prepare_logging()

    from host import paths

    runtime = paths.runtime_dir()
    if str(runtime) not in sys.path:
        sys.path.insert(0, str(runtime))

    data_dir = (os.getenv("VENDING_HOST_DATA_DIR") or "").strip()
    if data_dir:
        os.environ["DATA_DIR"] = data_dir
    os.environ.setdefault("WEB_PANEL_AUTO_START", "1")

    _emit(protocol.EV_INFO, msg="worker starting", pid=os.getpid(), runtime=str(runtime), data_dir=data_dir)
    print(f"[host] runtime: {runtime}", flush=True)
    print(f"[host] data dir: {os.getenv('DATA_DIR', './data')}", flush=True)

    bot_ref: dict = {}
    stop_path = (os.getenv("VENDING_HOST_STOPFILE") or "").strip()
    if stop_path:
        try:
            if os.path.exists(stop_path):
                os.remove(stop_path)
        except OSError:
            pass
        _start_stop_watcher(stop_path, bot_ref)

    code = 0
    try:
        import bot as bot_module  # noqa: WPS433 - runtime module on sys.path

        bot_ref["bot"] = bot_module.bot
        _install_runtime_hooks(bot_module.bot)
        _emit(protocol.EV_INFO, msg="bot module loaded")
        bot_module.main()
        _emit(protocol.EV_EXITING, reason="returned", uptime=int(time.time() - started))
    except SystemExit as exc:  # config error / clean exit
        raw = exc.code
        if raw in (0, None):
            _emit(protocol.EV_EXITING, reason="exit-0")
            code = 0
        else:
            message = raw if isinstance(raw, str) else "종료 코드 %s" % raw
            print(str(message), file=sys.stderr, flush=True)
            _emit(protocol.EV_CONFIG_ERROR, message=str(message))
            code = 3
    except Exception as exc:  # pragma: no cover - network/credentials dependent
        name = type(exc).__name__
        detail = str(exc) or name
        traceback.print_exc()
        lowered = f"{name} {detail}".lower()
        if "login" in lowered or "token" in lowered or "unauthorized" in lowered or "401" in lowered:
            _emit(protocol.EV_LOGIN_FAIL, message=detail, error=name)
            code = 2
        else:
            _emit(protocol.EV_CRASH, message=detail, error=name)
            code = 1
    finally:
        try:
            from services import http as http_pool  # type: ignore

            asyncio.run(http_pool.close())
        except Exception:
            pass
        _emit(protocol.EV_EXITING, reason="finalize", code=code)
        try:
            sys.stdout.flush()  # type: ignore[union-attr]
            sys.stderr.flush()  # type: ignore[union-attr]
        except Exception:
            pass
        if code == 0:
            print(f"[host] worker stopped after {int(time.time() - started)}s", flush=True)
        else:
            print(f"[host] worker exited with code {code}", flush=True)
        if fh is not None:
            try:
                fh.flush()
                os.fsync(fh.fileno())
            except Exception:
                pass
            try:
                fh.close()
            except Exception:
                pass
            sys.stdout = sys.__stdout__  # type: ignore[assignment]
            sys.stderr = sys.__stderr__  # type: ignore[assignment]
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(run_worker())
