"""Log records shared between the worker process and the GUI.

The worker writes its stdout/stderr into a session log file; a :class:`LogTail`
turns that file into :class:`LogRecord` objects, which the :class:`LogBus` keeps
in a bounded ring buffer for the log tab (level filter, search, copy, save).
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

LEVELS = ("전체", "정보", "경고", "오류")
INFO, WARN, ERROR = "정보", "경고", "오류"

_ERROR_RE = re.compile(
    r"(Traceback \(most recent call last\)|"
    r"^\s*File \"|"
    r"\b\w*(?:Error|Exception|Failure|Forbidden|NotFound)\b|"
    r"\b(?:CRITICAL|ERROR)\b|\[ERROR\]|오류|실패)",
    re.IGNORECASE,
)
_WARN_RE = re.compile(r"\bWARNING\b|\bWARN\b|\[WARN[^\]]*\]|경고")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


def classify(line: str) -> str:
    """Best-effort severity for a single output line."""
    text = strip_ansi(line)
    if _ERROR_RE.search(text):
        return ERROR
    if _WARN_RE.search(text):
        return WARN
    return INFO


@dataclass(frozen=True)
class LogRecord:
    ts: float
    level: str
    text: str
    seq: int = 0

    def formatted_time(self) -> str:
        return time.strftime("%H:%M:%S", time.localtime(self.ts))

    def as_line(self) -> str:
        return f"[{self.formatted_time()}] [{self.level}] {self.text}"


class LogBus:
    """Thread-safe bounded log buffer with level/keyword filtering."""

    def __init__(self, maxlen: int = 8000) -> None:
        self._lock = threading.Lock()
        self._items: list[LogRecord] = []
        self.maxlen = int(maxlen)
        self.total = 0

    def add(self, text: str, level: str | None = None, ts: float | None = None) -> LogRecord:
        clean = strip_ansi(str(text)).rstrip("\r\n")
        lvl = level or classify(clean)
        if lvl not in (INFO, WARN, ERROR):
            lvl = INFO
        with self._lock:
            self.total += 1
            rec = LogRecord(ts=ts if ts is not None else time.time(), level=lvl, text=clean, seq=self.total)
            self._items.append(rec)
            overflow = len(self._items) - self.maxlen
            if overflow > 0:
                del self._items[:overflow]
        return rec

    def add_lines(self, text: str) -> list[LogRecord]:
        out = []
        for line in str(text).splitlines() or [""]:
            if line.strip():
                out.append(self.add(line))
        return out

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def snapshot(self) -> list[LogRecord]:
        with self._lock:
            return list(self._items)

    def since(self, seq: int) -> tuple[list[LogRecord], int]:
        """Records newer than ``seq``, plus the new cursor."""
        with self._lock:
            cursor = self.total
            if not self._items:
                return [], cursor
            oldest = self._items[0].seq
            if seq < oldest - 1:
                return list(self._items), cursor
            return [r for r in self._items if r.seq > seq], cursor

    def count(self) -> int:
        with self._lock:
            return len(self._items)

    def filtered(self, level: str = "전체", keyword: str = "", limit: int | None = None) -> list[LogRecord]:
        items = self.snapshot()
        if level and level != "전체":
            items = [r for r in items if r.level == level]
        needle = (keyword or "").strip().lower()
        if needle:
            items = [r for r in items if needle in r.text.lower()]
        if limit is not None and len(items) > limit:
            items = items[-int(limit):]
        return items

    def to_text(self, level: str = "전체", keyword: str = "") -> str:
        return "\n".join(r.as_line() for r in self.filtered(level, keyword))

    def save(self, path: Path, level: str = "전체", keyword: str = "") -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_text(level, keyword) + "\n", encoding="utf-8")
        return path


class LogTail:
    """Incrementally reads a growing text file written by the worker process.

    Reads bytes and decodes as UTF-8 with ``errors="replace"`` so a partially
    written multi-byte Korean character never raises; incomplete trailing data
    is buffered until the next read.
    """

    def __init__(self, path: Path, encoding: str = "utf-8") -> None:
        self.path = Path(path)
        self.encoding = encoding
        self._offset = 0
        self._buffer = b""

    def reset(self) -> None:
        self._offset = 0
        self._buffer = b""

    def read_new(self, flush: bool = False) -> list[str]:
        try:
            with open(self.path, "rb") as fh:
                fh.seek(0, 2)
                size = fh.tell()
                if size < self._offset:  # file was truncated / replaced
                    self.reset()
                    size = fh.tell() if False else size
                fh.seek(self._offset)
                chunk = fh.read()
                self._offset = fh.tell()
        except FileNotFoundError:
            return []
        except OSError:
            return []
        if not chunk:
            return []
        data = self._buffer + chunk
        parts = data.split(b"\n")
        self._buffer = parts.pop() if parts else b""
        lines: list[str] = []
        for part in parts:
            lines.append(part.decode(self.encoding, errors="replace").rstrip("\r"))
        # Only emit a trailing fragment when the caller is done reading
        # (process exit), so a half-written line is not shown twice.
        if flush and self._buffer:
            try:
                text = self._buffer.decode(self.encoding)
            except UnicodeDecodeError:
                text = None
            if text is not None:
                lines.append(text.rstrip("\r"))
                self._buffer = b""
        return [ln for ln in lines if ln.strip()]


def merge(lines: Iterable[str], level: str | None = None) -> str:
    return "\n".join(strip_ansi(x) for x in lines)
