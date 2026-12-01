"""One-line control protocol on the worker's log stream.

The worker prints marker lines such as::

    \x1eHOST\x1e{"t": "ready", "user": "bot#1234"}

The GUI reads the session log file, strips these lines out of the visible log
and turns them into state events.  Using a marker keeps the transport to a
single plain-text file, which works the same in a frozen windowed ``.exe``
where inherited stdio handles are unreliable.
"""

from __future__ import annotations

import json
from typing import Any

MARKER = "\x1eHOST\x1e"

EV_READY = "ready"
EV_WEB_PANEL = "webpanel"
EV_LOGIN_FAIL = "loginfail"
EV_CONFIG_ERROR = "configerr"
EV_EXITING = "exiting"
EV_CRASH = "crash"
EV_INFO = "info"


def encode(event: str, **payload: Any) -> str:
    data = {"t": event}
    data.update(payload)
    return MARKER + json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def decode(line: str) -> dict[str, Any] | None:
    """Return the payload when ``line`` is a marker line, else ``None``."""
    if not line.startswith(MARKER):
        return None
    try:
        obj = json.loads(line[len(MARKER):])
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def is_marker(line: str) -> bool:
    return line.startswith(MARKER)
