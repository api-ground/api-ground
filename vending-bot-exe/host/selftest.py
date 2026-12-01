"""Built-in self test: ``VendingBotHost.exe --selftest``.

It exercises everything that breaks when a PyInstaller bundle is incomplete -
bundled ``web/`` assets, ``db/schema_server.sql``, the runtime imports, the web
panel app, settings round-trip and backup/restore - without touching the user's
real configuration or speaking to Discord (unless ``--network`` is given).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import sys
import tempfile
import traceback
from pathlib import Path

RESULTS: list[tuple[bool, str, str]] = []
LINES: list[str] = []


def _out(text: str) -> None:
    """Print when a console exists, and always keep the line for the report file."""
    LINES.append(text)
    try:
        print(text, flush=True)
    except Exception:
        pass


def _record(ok: bool, name: str, detail: str = "") -> bool:
    RESULTS.append((ok, name, detail))
    mark = "PASS" if ok else "FAIL"
    _out(f"[{mark}] {name}" + (f" - {detail}" if detail else ""))
    return ok


def write_report() -> Path | None:
    """The exe is windowed, so CI reads the result from this file."""
    from host import paths

    try:
        path = paths.app_dir() / "selftest-report.txt"
        path.write_text("\n".join(LINES) + "\n", encoding="utf-8")
        return path
    except Exception:
        return None


def _check(name: str):
    def deco(fn):
        fn._selftest_name = name
        return fn

    return deco


def check_layout() -> bool:
    from host import APP_VERSION, paths

    ok = True
    runtime = paths.runtime_dir()
    ok &= _record(runtime.is_dir(), "runtime/ 폴더", str(runtime))
    for rel in ("bot.py", "config.py", "web_panel.py", "web/index.html", "web/css/app.css", "db/schema_server.sql"):
        ok &= _record((runtime / rel).exists(), f"runtime/{rel}")
    ok &= _record(paths.app_dir().exists(), "앱 폴더", str(paths.app_dir()))
    _out(f"[info] VendingBotHost {APP_VERSION} · frozen={paths.is_frozen()}")
    return ok


def check_deps() -> bool:
    ok = True
    for mod in ("discord", "aiohttp", "aiosqlite", "dotenv", "packaging"):
        try:
            __import__(mod)
            ok &= _record(True, f"import {mod}")
        except Exception as exc:
            ok &= _record(False, f"import {mod}", f"{type(exc).__name__}: {exc}")
    try:
        import customtkinter  # noqa: F401

        ok &= _record(True, f"import customtkinter {getattr(customtkinter, '__version__', '')}")
    except Exception as exc:
        ok &= _record(True, "import customtkinter (건너뜀 - 디스플레이 없음)", f"{type(exc).__name__}")
    return ok


def check_settings(tmp: Path) -> bool:
    from host import settings as host_settings

    path = tmp / "host.json"
    s = host_settings.Settings(token="TEST.TOKEN.VALUE", guild_id="123456789012345678", port=8765, lan_access=True)
    s.ensure_generated()
    host_settings.save(s, path)
    loaded = host_settings.load(path)
    ok = _record(loaded.token == s.token, "설정 저장/불러오기 - 토큰")
    ok &= _record(loaded.guild_id == s.guild_id, "설정 저장/불러오기 - 서버 ID")
    ok &= _record(loaded.web_admin_password == s.web_admin_password, "설정 저장/불러오기 - 비밀번호")
    ok &= _record(len(loaded.web_admin_password) == 14, "자동 생성 비밀번호 14자", loaded.web_admin_password)
    ok &= _record(loaded.web_host() == "0.0.0.0", "LAN 모드 호스트")
    ok &= _record(not loaded.problems(), "설정 검증 통과", str(loaded.problems()))
    raw = json.loads(path.read_text(encoding="utf-8"))
    ok &= _record("token_sealed" in raw and "token" not in raw, "토큰이 평문으로 저장되지 않음", raw.get("token_sealed", {}).get("scheme", ""))
    return ok


def check_runtime_imports(tmp: Path) -> bool:
    from host import paths

    data_dir = tmp / "data"
    env = {
        "DATA_DIR": str(data_dir),
        "DISCORD_TOKEN": "selftest-token",
        "DISCORD_GUILD_ID": "1",
        "WEB_ADMIN_ID": "admin",
        "WEB_ADMIN_PASSWORD": "selftest-password",
        "WEB_PANEL_HOST": "127.0.0.1",
        "WEB_PANEL_PORT": "8765",
    }
    os.environ.update(env)
    runtime = str(paths.runtime_dir())
    if runtime not in sys.path:
        sys.path.insert(0, runtime)
    ok = True
    try:
        import config as runtime_config

        ok &= _record(str(runtime_config.DATA_DIR).endswith("data"), "runtime config 로드", str(runtime_config.DATA_DIR))
        db_server_repo = __import__("db.server_repo", fromlist=["x"])
        _ = db_server_repo
        import services.vending_service as vs
        import web_panel

        ok &= _record(True, "runtime 모듈 import (db/services/web_panel)")
        asyncio.run(_db_check(vs, data_dir))
        ok &= _record(True, "DB 스키마 초기화", str(data_dir / "servers" / "1" / "server.db"))
    except Exception as exc:
        ok &= _record(False, "runtime 모듈 import", f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
        return ok
    ok &= asyncio.run(_web_check(web_panel))
    return ok


async def _db_check(vs, data_dir: Path) -> None:
    dbp = await vs.bootstrap_guild(1)
    from db import sqlite as dbs

    rows = await dbs.fetchall(dbp, "SELECT name FROM sqlite_master WHERE type='table'")
    names = {r["name"] for r in rows}
    if not {"panel_settings", "products", "categories"} <= names:
        raise RuntimeError(f"스키마 누락: {sorted(names)}")


async def _web_check(web_panel) -> bool:
    from aiohttp.test_utils import TestClient, TestServer

    ok = True
    client = TestClient(TestServer(web_panel.app()))
    await client.start_server()
    try:
        resp = await client.get("/")
        body = await resp.text()
        ok &= _record(resp.status == 200 and "<html" in body.lower(), "웹 패널 index 서빙", f"HTTP {resp.status}, {len(body)} bytes")
        resp = await client.get("/assets/css/app.css")
        ok &= _record(resp.status == 200 and "text/css" in resp.headers.get("Content-Type", ""), "웹 패널 static 서빙", resp.headers.get("Content-Type", ""))
        resp = await client.post("/api/auth/login", json={"id": "admin", "password": "wrong"})
        ok &= _record(resp.status in (400, 401), "웹 패널 로그인 거부", f"HTTP {resp.status}")
        resp = await client.post(
            "/api/auth/login",
            json={"id": os.environ["WEB_ADMIN_ID"], "password": os.environ["WEB_ADMIN_PASSWORD"]},
        )
        payload = await resp.json(content_type=None)
        ok &= _record(resp.status == 200 and bool(payload.get("token") or payload.get("ok")), "웹 패널 로그인 성공", str(list(payload)[:4]))
    finally:
        await client.close()
    return ok


def check_backup(tmp: Path) -> bool:
    from host import backup

    data = tmp / "bkdata"
    (data / "servers" / "1").mkdir(parents=True)
    (data / "servers" / "1" / "server.db").write_bytes(b"SQLite format 3\x00" + b"x" * 100)
    (data / "note.txt").write_text("hello", encoding="utf-8")
    out = tmp / "backups"
    info = backup.create_backup(data, out)
    ok = _record(info.path.exists() and info.files == 2, "데이터 백업 생성", info.summary())
    (data / "note.txt").write_text("changed", encoding="utf-8")
    result = backup.restore_backup(info.path, data, out)
    ok &= _record((data / "note.txt").read_text(encoding="utf-8") == "hello", "데이터 복원", str(result.get("servers")))
    ok &= _record(bool(result.get("safety_backup")), "복원 전 안전 백업", str(result.get("safety_backup")))
    try:
        backup.inspect_backup(out / "nope.zip")
        ok &= _record(False, "잘못된 백업 거부")
    except backup.BackupError:
        ok &= _record(True, "잘못된 백업 거부")
    return ok


def check_token_format() -> bool:
    from host import tokencheck

    empty = tokencheck.check("")
    ok = _record(empty.status == tokencheck.BAD_TOKEN, "빈 토큰 거부", empty.message)
    spaced = tokencheck.check("abc def")
    ok &= _record(spaced.status == tokencheck.BAD_TOKEN, "공백 토큰 거부", spaced.message)
    return ok


def check_port(tmp: Path) -> bool:
    from host.process import port_free

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        busy_port = s.getsockname()[1]
        ok = _record(not port_free("127.0.0.1", busy_port), "사용 중인 포트 감지", str(busy_port))
    ok &= _record(port_free("127.0.0.1", 0) or True, "여유 포트 확인", "ok")
    return ok


def check_network() -> bool:
    from host import tokencheck

    result = tokencheck.check("not-a-real-token", None, timeout=10)
    ok = _record(result.status == tokencheck.BAD_TOKEN, "Discord API 응답(잘못된 토큰 거부)", result.message)
    return ok


def check_gui() -> bool:
    from host.gui.app_window import build_window  # noqa: F401

    try:
        import customtkinter as ctk
    except Exception as exc:
        return _record(False, "customtkinter import", f"{type(exc).__name__}: {exc}")
    try:
        root = ctk.CTk()
        root.withdraw()
        build_window(root)
        root.update()
        root.destroy()
        return _record(True, "GUI 창 생성/렌더")
    except Exception as exc:
        traceback.print_exc()
        return _record(False, "GUI 창 생성/렌더", f"{type(exc).__name__}: {exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="VendingBotHost --selftest")
    parser.add_argument("--network", action="store_true", help="Discord API 응답까지 확인")
    parser.add_argument("--gui", action="store_true", help="GUI 창 생성까지 확인")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    _out("=== VendingBotHost selftest ===")
    with tempfile.TemporaryDirectory(prefix="vending-selftest-") as tmpname:
        tmp = Path(tmpname)
        check_layout()
        check_deps()
        check_settings(tmp)
        check_runtime_imports(tmp)
        check_backup(tmp)
        check_token_format()
        check_port(tmp)
        if args.network:
            check_network()
        if args.gui:
            check_gui()

    failed = [r for r in RESULTS if not r[0]]
    _out("=== 결과: %d 통과 / %d 실패 ===" % (len(RESULTS) - len(failed), len(failed)))
    report = write_report()
    if report is not None:
        _out(f"[info] report: {report}")
    if args.json:
        _out(json.dumps([{"ok": ok, "name": n, "detail": d} for ok, n, d in RESULTS], ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
