"""Discord token / guild validation without logging the bot in.

Uses plain ``urllib`` so the GUI process stays free of aiohttp and can validate
credentials while the bot is running.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field

API = "https://discord.com/api/v10"
USER_AGENT = "DiscordBot (https://github.com/mickievely/discord-vending-bot, 1.0) VendingBotHost"

OK = "ok"
BAD_TOKEN = "bad_token"
BAD_GUILD = "bad_guild"
NOT_IN_GUILD = "not_in_guild"
NO_NETWORK = "no_network"
ERROR = "error"


@dataclass
class TokenCheckResult:
    status: str
    message: str
    user_name: str = ""
    user_id: str = ""
    guild_name: str = ""
    guild_id: str = ""
    bot_in_guild: bool | None = None
    details: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status in (OK,)


def _request(path: str, token: str, timeout: float = 12.0) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{API}{path}",
        headers={
            "Authorization": f"Bot {token}",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed host
        body = resp.read().decode("utf-8", errors="replace")
        return int(resp.status), (json.loads(body) if body else {})


def _friendly_http_error(code: int, payload: dict) -> tuple[str, str]:
    detail = str(payload.get("message") or "").strip()
    if code == 401:
        return BAD_TOKEN, "토큰이 올바르지 않습니다 (401 Unauthorized). Developer Portal에서 다시 복사해 주세요."
    if code == 403:
        return BAD_TOKEN, "토큰은 유효하지만 권한이 없습니다 (403). 봇이 차단되었거나 토큰이 재설정되었을 수 있습니다."
    if code == 404:
        return BAD_GUILD, "서버를 찾을 수 없습니다 (404). 서버 ID를 확인해 주세요."
    if code == 429:
        return ERROR, "Discord 요청 한도(429)에 걸렸습니다. 잠시 후 다시 시도해 주세요."
    return ERROR, f"Discord 응답 오류 {code}" + (f": {detail}" if detail else "")


def check(token: str, guild_id: str | int | None = None, timeout: float = 12.0) -> TokenCheckResult:
    """Validate the token, and (optionally) that the bot can see the guild."""
    token = (token or "").strip()
    if not token:
        return TokenCheckResult(BAD_TOKEN, "봇 토큰을 입력해 주세요.")
    if any(ch.isspace() for ch in token):
        return TokenCheckResult(BAD_TOKEN, "토큰에 공백이 있습니다. 복사한 값을 다시 확인해 주세요.")

    try:
        status, me = _request("/users/@me", token, timeout=timeout)
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8", errors="replace"))
        except Exception:
            payload = {}
        st, msg = _friendly_http_error(int(exc.code), payload if isinstance(payload, dict) else {})
        return TokenCheckResult(st, msg)
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        reason = getattr(exc, "reason", exc)
        return TokenCheckResult(NO_NETWORK, f"Discord에 연결하지 못했습니다: {reason}")
    except Exception as exc:  # pragma: no cover - unexpected
        return TokenCheckResult(ERROR, f"확인 중 오류: {type(exc).__name__}: {exc}")

    name = str(me.get("username") or "")
    discriminator = str(me.get("discriminator") or "0")
    display = f"{name}#{discriminator}" if discriminator not in ("", "0") else name
    result = TokenCheckResult(
        OK,
        f"토큰이 유효합니다 · {display}",
        user_name=display,
        user_id=str(me.get("id") or ""),
    )
    if me.get("bot") is False:
        result.details.append("이 토큰은 봇이 아니라 사용자 계정 토큰입니다. 봇 토큰을 사용해 주세요.")
        result.status = BAD_TOKEN
        result.message = "사용자 토큰입니다. Developer Portal의 Bot 탭에서 봇 토큰을 복사해 주세요."
        return result

    gid = str(guild_id or "").strip()
    if not gid:
        result.details.append("서버 ID가 비어 있어 서버 확인은 건너뛰었습니다.")
        return result
    if not gid.isdigit():
        result.status = BAD_GUILD
        result.message = "서버 ID는 숫자만 입력해야 합니다."
        return result

    result.guild_id = gid
    try:
        _, guild = _request(f"/guilds/{gid}", token, timeout=timeout)
        result.guild_name = str(guild.get("name") or "")
    except urllib.error.HTTPError as exc:
        if int(exc.code) == 404:
            result.status = NOT_IN_GUILD
            result.message = "봇이 이 서버에 초대되어 있지 않습니다. 초대 링크로 봇을 서버에 추가해 주세요."
            result.bot_in_guild = False
            return result
        if int(exc.code) == 403:
            result.status = NOT_IN_GUILD
            result.message = "서버 정보를 볼 수 없습니다. 봇을 다시 초대해 주세요."
            result.bot_in_guild = False
            return result
        st, msg = _friendly_http_error(int(exc.code), {})
        result.status = st
        result.message = msg
        return result
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        result.status = NO_NETWORK
        result.message = f"서버 확인 중 연결 실패: {getattr(exc, 'reason', exc)}"
        return result

    try:
        _, guilds = _request("/users/@me/guilds", token, timeout=timeout)
        ids = {str(g.get("id")) for g in guilds if isinstance(g, dict)}
        result.bot_in_guild = gid in ids
    except Exception:
        result.bot_in_guild = None

    if result.bot_in_guild is False:
        result.status = NOT_IN_GUILD
        result.message = "봇이 이 서버에 들어와 있지 않습니다. 초대 링크로 봇을 추가해 주세요."
        return result

    result.message = f"정상 · 봇 {display} · 서버 '{result.guild_name or gid}'"
    if result.guild_name:
        result.details.append(f"서버 이름: {result.guild_name}")
    return result


def invite_url(client_id: str, permissions: int = 8, scopes: str = "bot%20applications.commands") -> str:
    """A ready-to-open bot invite link."""
    cid = str(client_id or "").strip()
    if not cid:
        return ""
    return f"https://discord.com/oauth2/authorize?client_id={cid}&permissions={int(permissions)}&scope={scopes}"
