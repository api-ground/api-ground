"""Core logic tests: settings, logs, protocol, backup, token validation, paths.

Run with ``pytest`` or directly: ``python tests/test_core.py``.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from host import backup, logs, paths, protocol, secrets_store, singleinstance  # noqa: E402
from host import settings as settings_mod  # noqa: E402
from host import tokencheck  # noqa: E402


# --------------------------------------------------------------------- settings
def test_settings_roundtrip(tmp_path: Path | None = None) -> None:
    tmp = Path(tmp_path or tempfile.mkdtemp())
    path = tmp / "host.json"
    s = settings_mod.Settings(token="abc.def.ghi", guild_id="123456789012345678", port=9000, lan_access=True)
    s.nowpayments_api_key = "np-key"
    created = s.ensure_generated()
    assert created, "first run should create a password and jwt secret"
    assert len(s.web_admin_password) == 14
    settings_mod.save(s, path)

    loaded = settings_mod.load(path)
    assert loaded.token == "abc.def.ghi"
    assert loaded.guild_id == "123456789012345678"
    assert loaded.port == 9000
    assert loaded.lan_access is True
    assert loaded.web_admin_password == s.web_admin_password
    assert loaded.jwt_secret == s.jwt_secret
    assert loaded.nowpayments_api_key == "np-key"
    assert loaded.web_host() == "0.0.0.0"
    assert loaded.problems() == []

    raw = json.loads(path.read_text(encoding="utf-8"))
    assert "token" not in raw, "plain token must not be written"
    assert raw["token_sealed"]["scheme"] in {"plain", "dpapi"}
    if os.name != "nt":
        assert (path.stat().st_mode & 0o777) == 0o600


def test_settings_missing_file_creates_password() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        s = settings_mod.load(Path(tmp) / "nope.json")
        assert len(s.web_admin_password) == 14
        assert s.jwt_secret


def test_settings_corrupt_file_is_preserved() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "host.json"
        path.write_text("{not json", encoding="utf-8")
        s = settings_mod.load(path)
        assert s.web_admin_password
        broken = list(Path(tmp).glob("host.json.broken-*"))
        assert broken, "corrupt config should be kept aside"


def test_settings_normalizes_bad_values() -> None:
    s = settings_mod.Settings.from_json_obj(
        {"port": "99999", "guild_id": "12a34", "lan_access": "false", "log_level_filter": "이상함"}
    )
    assert s.port == settings_mod.DEFAULT_PORT
    assert s.guild_id == "1234"
    assert s.lan_access is False
    assert s.log_level_filter == "전체"


def test_settings_problems() -> None:
    s = settings_mod.Settings(token="", guild_id="")
    problems = s.problems()
    assert any("토큰" in p for p in problems)
    assert any("서버" in p for p in problems)


def test_worker_env() -> None:
    s = settings_mod.Settings(token="T", guild_id="1", web_admin_password="p", port=8765)
    s.ensure_generated()
    env = s.worker_env()
    assert env["DISCORD_TOKEN"] == "T"
    assert env["WEB_PANEL_HOST"] == "127.0.0.1"
    assert env["WEB_PANEL_PORT"] == "8765"
    s.lan_access = True
    assert s.worker_env()["WEB_PANEL_HOST"] == "0.0.0.0"


def test_secret_envelope_plain_roundtrip() -> None:
    env = secrets_store.pack("my-secret-token")
    assert env["scheme"] in {"plain", "dpapi"}
    assert secrets_store.unpack(env) == "my-secret-token"
    assert secrets_store.unpack("legacy-token") == "legacy-token"
    assert secrets_store.unpack(None) == ""
    assert secrets_store.unpack({"scheme": "plain", "value": ""}) == ""


# ------------------------------------------------------------------------ logs
def test_log_bus_filter_and_cursor() -> None:
    bus = logs.LogBus(maxlen=10)
    bus.add("hello", logs.INFO)
    bus.add("warning here", logs.WARN)
    bus.add("boom Failure", logs.ERROR)
    assert bus.count() == 3
    assert [r.level for r in bus.filtered("전체")] == [logs.INFO, logs.WARN, logs.ERROR]
    assert len(bus.filtered("오류")) == 1
    assert len(bus.filtered("전체", "warn")) == 1

    items, cursor = bus.since(0)
    assert len(items) == 3
    assert cursor == 3
    bus.add("late")
    new_items, cursor2 = bus.since(cursor)
    assert [r.text for r in new_items] == ["late"]
    assert cursor2 == 4
    assert bus.since(cursor2)[0] == []


def test_log_bus_trims() -> None:
    bus = logs.LogBus(maxlen=3)
    for i in range(6):
        bus.add(f"line {i}")
    texts = [r.text for r in bus.snapshot()]
    assert texts == ["line 3", "line 4", "line 5"]
    items, _ = bus.since(0)
    assert len(items) == 3, "cursor behind the buffer should return everything"


def test_classify() -> None:
    assert logs.classify("2024 INFO discord.client: logging in") == logs.INFO
    assert logs.classify("discord.errors.LoginFailure: Improper token") == logs.ERROR
    assert logs.classify("Traceback (most recent call last):") == logs.ERROR
    assert logs.classify("WARNING: something") == logs.WARN
    assert logs.classify("\x1b[31mERROR\x1b[0m bad") == logs.ERROR


def test_log_tail_reads_growing_file(tmp_path: Path | None = None) -> None:
    tmp = Path(tmp_path or tempfile.mkdtemp())
    p = tmp / "run.log"
    p.write_text("", encoding="utf-8")
    tail = logs.LogTail(p)
    assert tail.read_new() == []
    with open(p, "a", encoding="utf-8") as fh:
        fh.write("first\nsecond\npartial")
        fh.flush()
    lines = tail.read_new()
    assert lines[:2] == ["first", "second"]
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(" line\n")
        fh.flush()
    more = tail.read_new()
    assert any("partial line" in ln for ln in more)
    with open(p, "a", encoding="utf-8") as fh:
        fh.write("한글 로그\n")
        fh.flush()
    assert any("한글" in ln for ln in tail.read_new())


def test_log_save(tmp_path: Path | None = None) -> None:
    tmp = Path(tmp_path or tempfile.mkdtemp())
    bus = logs.LogBus()
    bus.add("a")
    bus.add("b", logs.WARN)
    out = bus.save(tmp / "x.txt", "경고")
    assert "b" in out.read_text(encoding="utf-8")
    assert "a" not in out.read_text(encoding="utf-8")


# -------------------------------------------------------------------- protocol
def test_protocol_roundtrip() -> None:
    line = protocol.encode(protocol.EV_READY, user="bot#1")
    payload = protocol.decode(line)
    assert payload == {"t": "ready", "user": "bot#1"}
    assert protocol.decode("plain log line") is None
    assert protocol.decode(protocol.MARKER + "not-json") is None
    assert protocol.is_marker(line) and not protocol.is_marker("hello")


# ---------------------------------------------------------------------- backup
def test_backup_and_restore() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        data = tmp / "data"
        (data / "servers" / "1").mkdir(parents=True)
        (data / "servers" / "1" / "server.db").write_bytes(b"dbdata")
        (data / "note.txt").write_text("original", encoding="utf-8")

        info = backup.create_backup(data, tmp / "backups")
        assert info.files == 2 and info.path.exists()

        (data / "note.txt").write_text("changed", encoding="utf-8")
        (data / "extra.txt").write_text("should vanish", encoding="utf-8")
        result = backup.restore_backup(info.path, data, tmp / "backups")
        assert (data / "note.txt").read_text(encoding="utf-8") == "original"
        assert not (data / "extra.txt").exists()
        assert result["safety_backup"] and Path(result["safety_backup"]).exists()
        assert result["servers"] == ["1"]


def test_backup_rejects_foreign_zip() -> None:
    import zipfile

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        bad = tmp / "bad.zip"
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("something.txt", "x")
        try:
            backup.inspect_backup(bad)
        except backup.BackupError as exc:
            assert "데이터" in str(exc) or "ZIP" in str(exc)
        else:
            raise AssertionError("foreign zip should be rejected")

        not_zip = tmp / "not.zip"
        not_zip.write_text("hello", encoding="utf-8")
        try:
            backup.inspect_backup(not_zip)
        except backup.BackupError:
            pass
        else:
            raise AssertionError("non-zip should be rejected")


def test_backup_list() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        data = tmp / "data"
        data.mkdir()
        (data / "a.txt").write_text("a", encoding="utf-8")
        backup.create_backup(data, tmp / "b")
        items = backup.list_backups(tmp / "b")
        assert len(items) == 1 and items[0].files == 1


# ------------------------------------------------------------------ tokencheck
def test_tokencheck_offline_validation() -> None:
    assert tokencheck.check("").status == tokencheck.BAD_TOKEN
    assert tokencheck.check("   ").status == tokencheck.BAD_TOKEN
    assert tokencheck.check("abc def").status == tokencheck.BAD_TOKEN


def test_tokencheck_bad_guild_id() -> None:
    # No network needed: guild id validation happens before any request.
    res = tokencheck.check("x" * 30, "abc")
    assert res.status in {tokencheck.BAD_TOKEN, tokencheck.BAD_GUILD, tokencheck.NO_NETWORK}


def test_invite_url() -> None:
    url = tokencheck.invite_url("123456789")
    assert url.startswith("https://discord.com/oauth2/authorize?client_id=123456789")
    assert tokencheck.invite_url("") == ""


# ------------------------------------------------------------------ process bits
def test_port_free_detects_listener() -> None:
    from host.process import port_free

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        port = s.getsockname()[1]
        assert port_free("127.0.0.1", port) is False
    assert port_free("127.0.0.1", port) is True


def test_single_instance_lock() -> None:
    lock = singleinstance.InstanceLock(port=47999)
    lock.acquire()
    try:
        second = singleinstance.InstanceLock(port=47999)
        try:
            second.acquire()
        except singleinstance.AlreadyRunning:
            pass
        else:
            raise AssertionError("second lock should fail")
    finally:
        lock.release()
    again = singleinstance.InstanceLock(port=47999)
    again.acquire()
    again.release()


def test_paths_resolution() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "custom-data"
        resolved = paths.resolve_data_dir(str(target))
        assert resolved == target
        # relative paths resolve against the app directory
        rel = paths.resolve_data_dir("mydata")
        assert rel.is_absolute() and str(rel).endswith("mydata")
        default = paths.resolve_data_dir("")
        assert default.is_absolute()


def test_netutil_returns_address() -> None:
    from host import netutil

    ip = netutil.primary_lan_ip()
    assert isinstance(ip, str) and ip.count(".") == 3
    assert isinstance(netutil.local_ip_addresses(), list)


def test_app_version() -> None:
    from host import APP_VERSION

    assert APP_VERSION.count(".") == 2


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
                print(f"ok   {name} ({time.time() - started:.2f}s)")
    print(f"\n{'PASSED' if not failures else 'FAILED'} - {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(_run_all())
