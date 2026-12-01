"""Persisted host configuration (``host.json``).

The file is written atomically (temp file + ``os.replace``) and, on POSIX, with
mode ``0600``.  The Discord token is sealed through :mod:`host.secrets_store`.
Loading is deliberately forgiving: unknown keys are ignored, broken values fall
back to defaults, and a corrupt file is kept as ``host.json.broken-<ts>``
instead of being silently destroyed.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from host import secrets_store

PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
DEFAULT_PORT = 8765
MIN_PORT = 1024
MAX_PORT = 65535


@dataclass
class Settings:
    # Discord
    token: str = ""
    guild_id: str = ""
    # Web admin panel
    web_admin_id: str = "admin"
    web_admin_password: str = ""
    port: int = DEFAULT_PORT
    lan_access: bool = False
    jwt_secret: str = ""
    # Behaviour
    auto_restart: bool = True
    data_dir: str = ""
    log_to_file: bool = True
    fixed_port: bool = False  # reserved: keep the configured port instead of picking a free one
    # Optional integrations
    nowpayments_api_key: str = ""
    nowpayments_ipn_secret: str = ""
    nowpayments_currency: str = "usdttrc20"
    web_public_url: str = ""
    # UI memory
    window_geometry: str = ""
    log_level_filter: str = "전체"
    auto_scroll: bool = True
    _schema: int = field(default=1, repr=False)

    # ------------------------------------------------------------------ helpers
    def to_json_obj(self) -> dict[str, Any]:
        obj = asdict(self)
        obj.pop("_schema", None)
        token = obj.pop("token", "")
        obj["token_sealed"] = secrets_store.pack(token)
        obj["schema"] = 1
        return obj

    @classmethod
    def from_json_obj(cls, obj: dict[str, Any]) -> "Settings":
        known = {f.name for f in fields(cls) if not f.name.startswith("_")}
        data = {k: v for k, v in (obj or {}).items() if k in known}
        token = secrets_store.unpack(obj.get("token_sealed")) if "token_sealed" in obj else ""
        if not token:
            token = secrets_store.unpack(obj.get("token"))
        data["token"] = token
        inst = cls(**_coerce(data))
        inst.normalize()
        return inst

    def normalize(self) -> None:
        self.token = (self.token or "").strip()
        self.guild_id = "".join(ch for ch in str(self.guild_id or "") if ch.isdigit())
        self.web_admin_id = (self.web_admin_id or "").strip() or "admin"
        self.nowpayments_currency = (self.nowpayments_currency or "").strip() or "usdttrc20"
        self.web_public_url = (self.web_public_url or "").strip()
        self.data_dir = (self.data_dir or "").strip()
        try:
            self.port = int(self.port)
        except Exception:
            self.port = DEFAULT_PORT
        if not (MIN_PORT <= self.port <= MAX_PORT):
            self.port = DEFAULT_PORT
        if self.log_level_filter not in ("전체", "정보", "경고", "오류"):
            self.log_level_filter = "전체"

    def ensure_generated(self) -> list[str]:
        """Create first-run secrets.  Returns the names of what was created."""
        created: list[str] = []
        if not self.web_admin_password:
            self.web_admin_password = generate_password()
            created.append("web_admin_password")
        if not self.jwt_secret:
            self.jwt_secret = secrets.token_hex(32)
            created.append("jwt_secret")
        return created

    def web_host(self) -> str:
        return "0.0.0.0" if self.lan_access else "127.0.0.1"

    def problems(self) -> list[str]:
        issues: list[str] = []
        if not self.token:
            issues.append("봇 토큰이 비어 있습니다.")
        elif any(ch.isspace() for ch in self.token):
            issues.append("봇 토큰에 공백이 있습니다.")
        elif "." in self.token and len(self.token.split(".")) != 3:
            issues.append("봇 토큰 형식이 올바르지 않은 것 같습니다.")
        if not self.guild_id:
            issues.append("서버(Guild) ID가 비어 있습니다.")
        elif not self.guild_id.isdigit():
            issues.append("서버 ID는 숫자만 입력해야 합니다.")
        if not (MIN_PORT <= int(self.port) <= MAX_PORT):
            issues.append(f"포트는 {MIN_PORT}~{MAX_PORT} 범위여야 합니다.")
        if not self.web_admin_password:
            issues.append("웹 관리자 비밀번호가 비어 있습니다.")
        return issues

    def worker_env(self) -> dict[str, str]:
        """Environment for the bot child process (``config.py`` reads these)."""
        return {
            "DISCORD_TOKEN": self.token,
            "DISCORD_GUILD_ID": self.guild_id,
            "WEB_ADMIN_ID": self.web_admin_id,
            "WEB_ADMIN_PASSWORD": self.web_admin_password,
            "WEB_JWT_SECRET": self.jwt_secret,
            "WEB_PANEL_HOST": self.web_host(),
            "WEB_PANEL_PORT": str(self.port),
            "WEB_PANEL_AUTO_START": "1",
            "NOWPAYMENTS_API_KEY": self.nowpayments_api_key,
            "NOWPAYMENTS_IPN_SECRET": self.nowpayments_ipn_secret,
            "NOWPAYMENTS_PAY_CURRENCY": self.nowpayments_currency,
            "WEB_PUBLIC_URL": self.web_public_url,
            "PYTHONUNBUFFERED": "1",
            "PYTHONIOENCODING": "utf-8",
        }


def generate_password(length: int = 14) -> str:
    """Human-copyable random password (no look-alike characters)."""
    length = max(8, int(length))
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(length))


def _coerce(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    for key in ("lan_access", "auto_restart", "log_to_file", "auto_scroll", "fixed_port"):
        if key in out:
            value = out[key]
            if isinstance(value, str):
                out[key] = value.strip().lower() not in {"0", "false", "no", "off", ""}
            else:
                out[key] = bool(value)
    for key in (
        "token",
        "guild_id",
        "web_admin_id",
        "web_admin_password",
        "jwt_secret",
        "data_dir",
        "nowpayments_api_key",
        "nowpayments_ipn_secret",
        "nowpayments_currency",
        "web_public_url",
        "window_geometry",
        "log_level_filter",
    ):
        if key in out and out[key] is not None:
            out[key] = str(out[key])
    if "port" in out:
        try:
            out["port"] = int(out["port"])
        except Exception:
            out["port"] = DEFAULT_PORT
    return out


def load(path: Path | None = None) -> Settings:
    from host import paths

    path = Path(path) if path else paths.config_path()
    if not path.exists():
        settings = Settings()
        settings.ensure_generated()
        return settings
    try:
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise ValueError("host.json root is not an object")
    except Exception:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        try:
            path.replace(path.with_name(f"{path.name}.broken-{stamp}"))
        except Exception:
            pass
        settings = Settings()
        settings.ensure_generated()
        return settings
    settings = Settings.from_json_obj(obj)
    settings.ensure_generated()
    return settings


def save(settings: Settings, path: Path | None = None) -> Path:
    from host import paths

    path = Path(path) if path else paths.config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(settings.to_json_obj(), ensure_ascii=False, indent=2)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    if os.name != "nt":
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, path)
    return path
