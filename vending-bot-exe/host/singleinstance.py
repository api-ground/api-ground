"""Single-instance guard for the desktop app.

Two copies of the host fighting over ``host.json`` and port 8765 would be a
confusing failure, so the GUI holds a loopback TCP port for its lifetime.  The
socket is released automatically when the process dies, so a crash never leaves
a stale lock behind.
"""

from __future__ import annotations

import socket


class AlreadyRunning(RuntimeError):
    pass


class InstanceLock:
    def __init__(self, port: int = 47615, host: str = "127.0.0.1") -> None:
        self.port = int(port)
        self.host = host
        self._sock: socket.socket | None = None

    def acquire(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host, self.port))
            sock.listen(1)
            sock.setblocking(False)
        except OSError as exc:
            try:
                sock.close()
            except OSError:
                pass
            raise AlreadyRunning(str(exc)) from exc
        self._sock = sock

    def release(self) -> None:
        if self._sock is None:
            return
        try:
            self._sock.close()
        except OSError:
            pass
        self._sock = None
