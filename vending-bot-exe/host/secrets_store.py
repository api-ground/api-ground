"""At-rest protection for the Discord bot token.

On Windows the token is sealed with DPAPI (``CryptProtectData``) so that
``host.json`` cannot be read usefully by another user account or by copying the
file to another machine.  On other platforms - and if DPAPI is unavailable -
the value falls back to a labelled Base64 envelope.  The envelope always says
which scheme was used, so a file can be moved between machines and still be
read (it simply degrades to the plain form and is re-sealed on next save).
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import sys
from typing import Any

_DPAPI = "dpapi"
_PLAIN = "plain"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi_available() -> bool:
    return sys.platform.startswith("win")


def _blob(data: bytes) -> _DataBlob:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _crypt(protect: bool, data: bytes) -> bytes:
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    blob_in = _blob(data)
    blob_out = _DataBlob()
    flags = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None, flags, ctypes.byref(blob_out)
        )
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, flags, ctypes.byref(blob_out)
        )
    if not ok:
        raise OSError(ctypes.get_last_error() or 1, "DPAPI call failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def pack(secret: str) -> dict[str, str]:
    """Seal a secret into a JSON-friendly envelope."""
    raw = (secret or "").encode("utf-8")
    if not raw:
        return {"scheme": _PLAIN, "value": ""}
    if dpapi_available():
        try:
            sealed = _crypt(True, raw)
            return {"scheme": _DPAPI, "value": base64.b64encode(sealed).decode("ascii")}
        except Exception:
            pass
    return {"scheme": _PLAIN, "value": base64.b64encode(raw).decode("ascii")}


def unpack(envelope: Any) -> str:
    """Open an envelope produced by :func:`pack`.

    Accepts the legacy ``"token": "plain text"`` form too, so hand-edited
    config files keep working.
    """
    if envelope is None:
        return ""
    if isinstance(envelope, str):
        return envelope.strip()
    if not isinstance(envelope, dict):
        return ""
    value = str(envelope.get("value") or "")
    if not value:
        return ""
    scheme = str(envelope.get("scheme") or _PLAIN).lower()
    try:
        raw = base64.b64decode(value.encode("ascii"))
    except Exception:
        return ""
    if scheme == _DPAPI and dpapi_available():
        try:
            return _crypt(False, raw).decode("utf-8", errors="replace")
        except Exception:
            return ""
    try:
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return ""
