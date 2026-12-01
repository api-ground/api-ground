"""GUI wiring tests against recording stubs (no Tk libraries or display needed)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tk_stub  # noqa: E402

tk_stub.install()

import customtkinter as ctk  # noqa: E402
import host.paths as paths  # noqa: E402
from host import tokencheck  # noqa: E402
from host.gui import app_window  # noqa: E402
from host.logs import ERROR, INFO, WARN  # noqa: E402


class _PatchedPaths:
    """Point every writable path at a temporary directory."""

    def __init__(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self._saved: dict = {}

    def __enter__(self) -> "_PatchedPaths":
        for name, value in (
            ("app_dir", lambda: self.tmp),
            ("config_dir", lambda: self.tmp),
            ("logs_dir", lambda: self.tmp / "logs"),
        ):
            self._saved[name] = getattr(paths, name)
            setattr(paths, name, value)
        return self

    def __exit__(self, *exc) -> None:
        for name, value in self._saved.items():
            setattr(paths, name, value)


def _make_app():
    root = ctk.CTk()
    app = app_window.VendingHostApp(root)
    return app, root


def test_build_window() -> None:
    with _PatchedPaths():
        app, root = _make_app()
        assert app.tabs.get() == "제어"
        assert app.control_tab is not None and app.logs_tab is not None and app.info_tab is not None
        assert app.control_tab.status_pill._label.text == "중지"
        assert app.settings.web_admin_password, "password should be generated on first run"
        assert app.control_tab.url_label.text.startswith("http://127.0.0.1:")
        assert app.control_tab.data_path_label.text


def test_state_rendering() -> None:
    with _PatchedPaths():
        app, root = _make_app()
        app._handle_event("state", {"state": "실행 중", "pid": 4242})
        assert app.control_tab.status_pill._label.text == "실행 중"
        assert app.header_pill._label.text == "실행 중"
        assert "로그인 완료" in app.control_tab.state_detail.text

        app._handle_event("state", {"state": "재시작 대기", "delay": 5, "restarts": 2})
        assert app.control_tab.status_pill._label.text == "재시작 대기"
        assert app.control_tab.restart_note.gridded is True

        app._handle_event("state", {"state": "오류", "code": 1})
        assert "종료" in app.control_tab.state_detail.text
        assert app.control_tab.restart_note.gridded is False

        app._handle_event("webpanel", {"url": "http://127.0.0.1:8765"})
        assert app.panel_live_url == "http://127.0.0.1:8765"


def test_log_rendering_and_filter() -> None:
    with _PatchedPaths():
        app, root = _make_app()
        app.logs_tab.clear()
        app.log_bus.add("봇이 시작되었습니다", INFO)
        app.log_bus.add("경고: 재시도", WARN)
        app.log_bus.add("discord.errors.LoginFailure: bad token", ERROR)
        app.logs_tab.append_new()
        content = app.logs_tab.box.get()
        assert "봇이 시작되었습니다" in content and "LoginFailure" in content

        app.logs_tab._on_level("오류")
        app.logs_tab.refresh_all()
        filtered = app.logs_tab.box.get()
        assert "LoginFailure" in filtered and "봇이 시작되었습니다" not in filtered

        app.logs_tab._on_level("전체")
        app.logs_tab._apply_keyword("경고")
        assert "재시도" in app.logs_tab.box.get()
        assert "LoginFailure" not in app.logs_tab.box.get()


def test_settings_save_from_ui() -> None:
    import json

    with _PatchedPaths() as p:
        app, root = _make_app()
        app.control_tab.token_var.set("MTIz.abc.def")
        app.control_tab.guild_var.set("987654321098765432")
        app.control_tab.port_var.set("9123")
        app.control_tab.lan_var.set(1)
        app.control_tab._on_lan_toggle()
        app.save_now()
        raw = json.loads((p.tmp / "host.json").read_text(encoding="utf-8"))
        assert raw["guild_id"] == "987654321098765432"
        assert raw["port"] == 9123
        assert raw["lan_access"] is True
        assert raw["token_sealed"]["scheme"] in {"plain", "dpapi"}
        assert app.settings.port == 9123
        assert app.settings.lan_access is True


def test_url_follows_port_and_lan() -> None:
    with _PatchedPaths():
        app, root = _make_app()
        app.control_tab.port_var.set("8800")
        app.control_tab._update_url()
        assert "8800" in app.control_tab.url_label.text
        app.control_tab.lan_var.set(0)
        app.control_tab._on_lan_toggle()
        assert app.control_tab.url_label.text.startswith("http://127.0.0.1:8800")


def test_token_result_display() -> None:
    with _PatchedPaths():
        app, root = _make_app()
        ok = tokencheck.TokenCheckResult(
            tokencheck.OK, "정상", user_name="bot#1", user_id="111", guild_name="테스트 서버", bot_in_guild=True
        )
        app.control_tab.show_token_result(ok)
        assert app.bot_user_id == "111"
        assert app.control_tab.invite_frame.gridded is True
        assert "정상" in app.control_tab.check_result.text

        bad = tokencheck.TokenCheckResult(tokencheck.BAD_TOKEN, "토큰이 올바르지 않습니다")
        app.control_tab.show_token_result(bad)
        assert "올바르지" in app.control_tab.check_result.text


def test_github_nowpayments_collapsible() -> None:
    with _PatchedPaths():
        app, root = _make_app()
        card = app.widgets["nowpayments_card"]
        before = card.expanded
        card.toggle()
        assert card.expanded is not before
        assert card.body.gridded is card.expanded


def test_close_saves_and_destroys() -> None:
    with _PatchedPaths() as p:
        app, root = _make_app()
        app.control_tab.port_var.set("8766")
        app.on_close()
        assert root.destroyed is True
        assert (p.tmp / "host.json").exists()


def test_start_blocked_without_token() -> None:
    with _PatchedPaths():
        app, root = _make_app()
        app.control_tab.token_var.set("")
        app.collect()
        problems = [x for x in app.settings.problems() if "비밀번호" not in x]
        assert problems, "empty token must be reported as a problem"


def _run_all() -> int:
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except Exception as exc:
                failures += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
                import traceback

                traceback.print_exc()
            else:
                print(f"ok   {name}")
    print(f"\n{'PASSED' if not failures else 'FAILED'} - {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(_run_all())
