"""Main window: header, tabs, status bar, event pump and lifecycle.

The window is a thin shell: it owns the settings object, the log bus and the
process supervisor, and renders whatever they report.  Nothing here blocks; all
work happens on worker threads and arrives through :class:`queue.Queue`.
"""

from __future__ import annotations

import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from host import APP_VERSION, paths
from host import settings as settings_mod
from host.gui import theme
from host.gui.theme import PALETTE
from host.gui.tab_control import ControlTab
from host.gui.tab_info import InfoTab
from host.gui.tab_logs import LogsTab
from host.gui.widgets import StatusPill
from host.logs import LogBus
from host.netutil import primary_lan_ip
from host.process import (
    CRASHED,
    RESTARTING,
    RUNNING,
    STARTING,
    STOPPED,
    STOPPING,
    BotProcess,
)

WINDOW_TITLE = "자판기 봇 호스트"
DEFAULT_GEOMETRY = "1040x800"


def _fmt_uptime(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class VendingHostApp:
    def __init__(self, root: ctk.CTk) -> None:
        self.root = root
        self.settings = settings_mod.load()
        self.log_bus = LogBus()
        self.events: "queue.Queue[tuple[str, dict]]" = queue.Queue()
        self.ui_queue: "queue.Queue[tuple[str, dict]]" = queue.Queue()
        self.proc = BotProcess(lambda: self.settings, self.log_bus, self.events)
        self.vars: list[tk.Variable] = []
        self.widgets: dict[str, object] = {}
        self.bot_user_id = ""
        self.panel_live_url = ""
        self._loading = True
        self._save_job = None
        self._last_state = STOPPED
        self.lock = None

        self._setup_window()
        self._build_layout()
        self._loading = False
        self._apply_state(STOPPED, {})
        self._log_startup_banner()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(120, self._pump)
        self.root.after(500, self._tick)

    # ------------------------------------------------------------------ layout
    def _setup_window(self) -> None:
        root = self.root
        root.title(f"{WINDOW_TITLE} {APP_VERSION}")
        theme.apply(ctk)
        root.configure(fg_color=PALETTE["bg"])
        geometry = (self.settings.window_geometry or "").strip()
        if not geometry or "x" not in geometry:
            geometry = DEFAULT_GEOMETRY
        try:
            root.geometry(geometry)
        except Exception:
            root.geometry(DEFAULT_GEOMETRY)
        root.minsize(900, 660)
        try:
            root.iconbitmap(str(paths.assets_dir() / "icon.ico"))
        except Exception:
            pass
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(1, weight=1)

    def _build_layout(self) -> None:
        self._build_header()
        self.tabs = ctk.CTkTabview(
            self.root,
            fg_color=PALETTE["bg"],
            corner_radius=12,
            segmented_button_fg_color=PALETTE["surface_2"],
            segmented_button_selected_color=PALETTE["accent"],
            segmented_button_selected_hover_color=PALETTE["accent_hover"],
            segmented_button_unselected_color=PALETTE["surface_2"],
            segmented_button_unselected_hover_color=PALETTE["surface_3"],
            segmented_button_font=theme.font(ctk, 13, "bold"),
            text_color=PALETTE["text"],
        )
        self.tabs.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 6))
        for name in ("제어", "로그", "정보"):
            tab = self.tabs.add(name)
            tab.grid_columnconfigure(0, weight=1)
            tab.grid_rowconfigure(0, weight=1)

        self.control_tab = ControlTab(self.tabs.tab("제어"), self)
        self.control_tab.grid(row=0, column=0, sticky="nsew")
        self.logs_tab = LogsTab(self.tabs.tab("로그"), self)
        self.logs_tab.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        self.info_tab = InfoTab(self.tabs.tab("정보"), self)
        self.info_tab.grid(row=0, column=0, sticky="nsew")

        self._build_statusbar()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self.root, fg_color=PALETTE["bg"], corner_radius=0, height=76)
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        header.grid_columnconfigure(1, weight=1)

        logo = tk.Canvas(header, width=38, height=38, bg=PALETTE["bg"], highlightthickness=0, bd=0)
        logo.grid(row=0, column=0, rowspan=2, padx=(2, 12))
        logo.create_rectangle(2, 2, 36, 36, fill=PALETTE["accent_soft"], outline=PALETTE["accent"], width=2)
        logo.create_rectangle(9, 8, 29, 14, fill=PALETTE["accent"], outline="")
        for i in range(3):
            logo.create_rectangle(10 + i * 7, 18, 15 + i * 7, 25, fill=PALETTE["text"], outline="")
        logo.create_rectangle(15, 27, 23, 31, fill=PALETTE["ok"], outline="")
        self.widgets["logo"] = logo

        ctk.CTkLabel(
            header,
            text=WINDOW_TITLE,
            font=theme.font(ctk, 19, "bold"),
            text_color=PALETTE["text"],
            anchor="w",
        ).grid(row=0, column=1, sticky="sw")
        ctk.CTkLabel(
            header,
            text="디스코드 자판기 봇 + 웹 관리자 패널을 한 번에 실행",
            font=theme.font(ctk, 11),
            text_color=PALETTE["dim"],
            anchor="w",
        ).grid(row=1, column=1, sticky="nw")

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.grid(row=0, column=2, rowspan=2, sticky="e")
        self.header_pill = StatusPill(right, text="중지")
        self.header_pill.grid(row=0, column=0, sticky="e")
        self.header_uptime = ctk.CTkLabel(
            right,
            text="—",
            font=theme.font(ctk, 11, mono=True),
            text_color=PALETTE["dim"],
        )
        self.header_uptime.grid(row=1, column=0, sticky="e", pady=(2, 0))

    def _build_statusbar(self) -> None:
        bar = ctk.CTkFrame(self.root, fg_color=PALETTE["bg"], corner_radius=0, height=30)
        bar.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 10))
        bar.grid_columnconfigure(0, weight=1)
        self.toast_label = ctk.CTkLabel(
            bar,
            text="",
            font=theme.font(ctk, 11),
            text_color=PALETTE["muted"],
            anchor="w",
        )
        self.toast_label.grid(row=0, column=0, sticky="w")
        self.hint_label = ctk.CTkLabel(
            bar,
            text=f"v{APP_VERSION} · 설정은 자동 저장됩니다",
            font=theme.font(ctk, 11),
            text_color=PALETTE["dim"],
            anchor="e",
        )
        self.hint_label.grid(row=0, column=1, sticky="e")
        self._toast_job = None

    # ------------------------------------------------------------------ helpers
    def register_var(self, var: tk.Variable) -> None:
        self.vars.append(var)
        var.trace_add("write", self._on_var_change)

    def _on_var_change(self, *_args) -> None:
        if self._loading:
            return
        self.schedule_save()

    def data_dir(self) -> Path:
        return paths.resolve_data_dir(self.settings.data_dir)

    def public_host(self) -> str:
        if self.settings.lan_access:
            return primary_lan_ip()
        return "127.0.0.1"

    def panel_url(self) -> str:
        if self.panel_live_url:
            return self.panel_live_url
        return f"http://{self.public_host()}:{int(self.settings.port)}"

    def copy_to_clipboard(self, text: str, message: str = "복사했습니다.") -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update_idletasks()
            self.show_toast(message, "ok")
        except Exception as exc:
            self.show_toast(f"복사 실패: {exc}", "err")

    def open_url(self, target: str) -> None:
        target = str(target or "").strip()
        if not target:
            return
        if target.startswith(("http://", "https://")):
            webbrowser.open(target)
            return
        try:
            paths.open_in_file_manager(Path(target))
        except Exception as exc:
            messagebox.showerror("열기 실패", f"{target}\n{exc}", parent=self.root)

    def show_toast(self, text: str, kind: str = "info") -> None:
        colors = {"info": PALETTE["muted"], "ok": PALETTE["ok"], "warn": PALETTE["warn"], "err": PALETTE["err"]}
        try:
            self.toast_label.configure(text=text, text_color=colors.get(kind, PALETTE["muted"]))
        except Exception:
            return
        if self._toast_job:
            try:
                self.root.after_cancel(self._toast_job)
            except Exception:
                pass
        self._toast_job = self.root.after(8000, lambda: self.toast_label.configure(text=""))

    def ui_event(self, kind: str, **payload) -> None:
        self.ui_queue.put((kind, payload))

    # ------------------------------------------------------------------ settings
    def collect(self) -> None:
        s = self.settings
        s.token = self.control_tab.token_var.get().strip()
        s.guild_id = self.control_tab.guild_var.get().strip()
        s.web_admin_id = self.control_tab.web_id_var.get().strip() or "admin"
        s.web_admin_password = self.control_tab.web_pw_var.get()
        port_raw = self.control_tab.port_var.get().strip()
        try:
            s.port = int(port_raw)
        except ValueError:
            s.port = settings_mod.DEFAULT_PORT
        s.lan_access = bool(self.control_tab.lan_var.get())
        s.nowpayments_api_key = self.control_tab.np_key_var.get().strip()
        s.nowpayments_ipn_secret = self.control_tab.np_ipn_var.get().strip()
        s.nowpayments_currency = self.control_tab.np_cur_var.get().strip() or "usdttrc20"
        s.web_public_url = self.control_tab.np_url_var.get().strip()
        s.auto_restart = bool(self.control_tab.auto_restart_var.get())
        s.auto_scroll = bool(self.logs_tab.autoscroll_var.get())
        s.log_level_filter = self.logs_tab.level
        s.normalize()

    def schedule_save(self, delay_ms: int = 600) -> None:
        if self._save_job:
            try:
                self.root.after_cancel(self._save_job)
            except Exception:
                pass
        self._save_job = self.root.after(delay_ms, self.save_now)

    def save_now(self) -> None:
        self._save_job = None
        try:
            self.collect()
            settings_mod.save(self.settings)
        except Exception as exc:
            self.show_toast(f"설정 저장 실패: {exc}", "err")
            return
        self.hint_label.configure(text=f"v{APP_VERSION} · 저장됨 {time.strftime('%H:%M:%S')}")

    # ------------------------------------------------------------------ actions
    def on_start(self, quiet: bool = False) -> None:
        self.collect()
        settings_mod.save(self.settings)
        problems = [p for p in self.settings.problems() if "비밀번호" not in p]
        if problems:
            messagebox.showwarning("설정을 확인해 주세요", "\n".join(f"• {p}" for p in problems), parent=self.root)
            self.tabs.set("제어")
            return
        self.logs_tab.append_banner("봇을 시작합니다")
        ok, message = self.proc.start()
        if not ok:
            messagebox.showwarning("시작할 수 없습니다", message, parent=self.root)
            self.show_toast(message, "warn")
        elif not quiet:
            self.show_toast("봇을 시작했습니다. 로그 탭에서 진행 상황을 볼 수 있습니다.", "ok")

    def on_stop(self, quiet: bool = False) -> None:
        if not self.proc.alive:
            self._apply_state(STOPPED, {})
            return
        self.logs_tab.append_banner("봇을 중지합니다")
        self.proc.stop(timeout=20.0)
        if not quiet:
            self.show_toast("중지 신호를 보냈습니다. 잠시 기다려 주세요.")

    def on_restart(self) -> None:
        self.collect()
        settings_mod.save(self.settings)
        self.logs_tab.append_banner("봇을 재시작합니다")

        def work() -> None:
            if self.proc.alive:
                self.proc.stop_blocking(timeout=20.0)
            ok, message = self.proc.start()
            if not ok:
                self.ui_event("error", message=message)

        threading.Thread(target=work, name="restart", daemon=True).start()
        self.show_toast("재시작 중입니다…")

    def on_open_panel(self) -> None:
        url = self.panel_url()
        self.open_url(url)
        if not self.proc.alive:
            self.show_toast("봇이 꺼져 있으면 패널이 열리지 않습니다. 먼저 '시작'을 눌러 주세요.", "warn")

    # ------------------------------------------------------------------ events
    def _pump(self) -> None:
        for _ in range(400):
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break
            self._handle_event(kind, payload)
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                self._handle_ui_event(kind, payload)
        except queue.Empty:
            pass
        try:
            self.logs_tab.append_new()
        except Exception:
            pass
        self._update_buttons()
        self.root.after(120, self._pump)

    def _handle_ui_event(self, kind: str, payload: dict) -> None:
        if kind == "token_result":
            self.control_tab.show_token_result(payload["result"])
        elif kind == "error":
            message = str(payload.get("message") or "")
            self.show_toast(message, "err")
            messagebox.showwarning("실행할 수 없습니다", message, parent=self.root)

    def _handle_event(self, kind: str, payload: dict) -> None:
        if kind == "state":
            self._apply_state(str(payload.get("state") or STOPPED), payload)
        elif kind == "webpanel":
            url = str(payload.get("url") or "")
            if url:
                self.panel_live_url = url
                self.control_tab.url_label.configure(text=url)
                self.show_toast(f"웹 패널이 열렸습니다: {url}", "ok")
        elif kind == "login_fail":
            self.show_toast("디스코드 로그인에 실패했습니다. 토큰을 확인하세요.", "err")
            self.tabs.set("로그")
        elif kind == "config_error":
            self.show_toast("설정 오류로 봇이 종료되었습니다.", "err")

    def _apply_state(self, state: str, payload: dict) -> None:
        self._last_state = state
        color = theme.STATE_COLORS.get(state, PALETTE["muted"])
        for pill in (self.control_tab.status_pill, self.header_pill):
            try:
                pill.set(state, color)
            except Exception:
                pass

        detail = ""
        pid = payload.get("pid") or self.proc.snapshot.pid
        if state == RUNNING:
            who = self.proc.snapshot.ready_user or "봇"
            detail = f"{who} 로그인 완료 · PID {pid} · 웹 패널 {self.panel_url()}"
        elif state == STARTING:
            detail = f"프로세스를 시작했습니다 · PID {pid} · 로그인 대기 중"
        elif state == STOPPING:
            detail = "안전하게 종료하는 중입니다…"
        elif state == RESTARTING:
            delay = int(float(payload.get("delay") or 0))
            detail = f"비정상 종료 후 {delay}초 뒤 다시 시작합니다 ({self.proc.snapshot.restarts}회차)"
        elif state == CRASHED:
            err = self.proc.snapshot.last_error or str(payload.get("message") or "")
            detail = "봇이 종료되었습니다." + (f" · {err}" if err else " 로그를 확인해 주세요.")
        else:
            detail = "대기 중입니다. '시작'을 누르면 봇이 실행됩니다."

        try:
            self.control_tab.state_detail.configure(text=detail)
        except Exception:
            pass

        try:
            if state == RESTARTING:
                self.control_tab.restart_note.configure(text=detail)
                self.control_tab.restart_note.grid()
            else:
                self.control_tab.restart_note.grid_remove()
        except Exception:
            pass
        if state != RUNNING:
            self.panel_live_url = ""
            try:
                self.control_tab.url_label.configure(text=f"http://{self.public_host()}:{int(self.settings.port)}")
            except Exception:
                pass

    def _update_buttons(self) -> None:
        alive = self.proc.alive
        state = self.proc.snapshot.state
        try:
            self.control_tab.btn_start.configure(state="disabled" if alive or state == STARTING else "normal")
            self.control_tab.btn_stop.configure(state="normal" if alive else "disabled")
            self.control_tab.btn_restart.configure(state="normal" if alive else "disabled")
        except Exception:
            pass

    def _tick(self) -> None:
        try:
            if self.proc.alive:
                text = f"가동 {_fmt_uptime(self.proc.uptime())}"
                self.control_tab.uptime_label.configure(text=text, text_color=PALETTE["text"])
                self.header_uptime.configure(text=_fmt_uptime(self.proc.uptime()))
            else:
                self.control_tab.uptime_label.configure(text="가동 00:00", text_color=PALETTE["dim"])
                self.header_uptime.configure(text="—")
            if self.proc.snapshot.state == RESTARTING:
                remaining = self.proc.snapshot.next_restart_in
                if remaining > 0:
                    self.control_tab.restart_note.configure(
                        text=f"비정상 종료 후 {int(remaining) + 1}초 뒤 다시 시작합니다 ({self.proc.snapshot.restarts}회차)"
                    )
        except Exception:
            pass
        self.root.after(500, self._tick)

    def _log_startup_banner(self) -> None:
        s = self.settings
        self.log_bus.add(f"[host] VendingBotHost {APP_VERSION} 시작 · {sys.platform}", "정보")
        self.log_bus.add(f"[host] 설정 파일: {paths.config_path()}", "정보")
        self.log_bus.add(f"[host] 데이터 폴더: {self.data_dir()}", "정보")
        if not s.token:
            self.log_bus.add("[host] 봇 토큰이 아직 없습니다. '제어' 탭에서 입력해 주세요.", "경고")

    # ------------------------------------------------------------------ closing
    def on_close(self) -> None:
        if self.proc.alive:
            if not messagebox.askyesno(
                "종료 확인",
                "봇이 실행 중입니다.\n봇과 웹 패널을 중지하고 창을 닫을까요?",
                parent=self.root,
            ):
                return
            self.show_toast("봇을 중지하는 중입니다…")
            self.proc.stop_blocking(timeout=12.0)
        try:
            self.collect()
            self.settings.window_geometry = self.root.geometry()
            settings_mod.save(self.settings)
        except Exception:
            pass
        if self.lock is not None:
            try:
                self.lock.release()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def shutdown(self) -> None:
        try:
            if self.proc.alive:
                self.proc.stop_blocking(timeout=8.0)
        except Exception:
            pass


def build_window(root: ctk.CTk) -> VendingHostApp:
    """Create the whole UI inside an existing root (used by ``--selftest --gui``)."""
    return VendingHostApp(root)


def run_app() -> int:
    from host import singleinstance

    lock = singleinstance.InstanceLock()
    try:
        lock.acquire()
    except singleinstance.AlreadyRunning:
        try:
            import tkinter as _tk
            from tkinter import messagebox as _mb

            r = _tk.Tk()
            r.withdraw()
            _mb.showinfo("자판기 봇 호스트", "이미 실행 중입니다.\n작업 표시줄의 창을 확인해 주세요.")
            r.destroy()
        except Exception:
            pass
        return 0

    ctk.set_appearance_mode("dark")
    try:
        ctk.set_default_color_theme("dark-blue")
    except Exception:
        pass
    root = ctk.CTk()
    app = VendingHostApp(root)
    app.lock = lock
    try:
        root.mainloop()
    finally:
        app.shutdown()
        try:
            lock.release()
        except Exception:
            pass
    return 0
