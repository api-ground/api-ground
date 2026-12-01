"""The 제어 (control) tab: connection settings, web panel, data & backups."""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from host import backup as backup_mod
from host import paths, tokencheck
from host.gui import theme
from host.gui.theme import PALETTE
from host.gui.widgets import Card, Collapsible, StatusPill, button, entry, hint, label


class ControlTab(ctk.CTkScrollableFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0, scrollbar_button_color=PALETTE["surface_3"])
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self._row = 0
        self._token_visible = False
        self._password_visible = False

        self._build_status_card()
        self._build_connection_card()
        self._build_web_card()
        self._build_data_card()
        self._build_nowpayments_card()

    # ------------------------------------------------------------------ helpers
    def _next_row(self) -> int:
        row = self._row
        self._row += 1
        return row

    def _form_row(self, parent, row: int, title: str, widget, actions=None, explain: str = ""):
        """label | widget | actions  (+ optional explanation line)."""
        col = ctk.CTkFrame(parent, fg_color="transparent")
        col.grid(row=row, column=0, sticky="ew", pady=(0, 6))
        col.grid_columnconfigure(1, weight=1)
        label(col, title, size=12, color=PALETTE["muted"]).grid(row=0, column=0, sticky="w", padx=(0, 12))
        widget.grid(row=0, column=1, sticky="ew")
        if actions:
            box = ctk.CTkFrame(col, fg_color="transparent")
            box.grid(row=0, column=2, sticky="e", padx=(8, 0))
            for i, act in enumerate(actions):
                act.grid(row=0, column=i, padx=(0, 6))
        if explain:
            hint(col, explain).grid(row=1, column=1, columnspan=2, sticky="w", pady=(4, 0))
        return col

    # ------------------------------------------------------------------- cards
    def _build_status_card(self) -> None:
        card = Card(self, "봇 상태", "디스코드 봇과 웹 관리자 패널을 함께 실행합니다.")
        card.grid(row=self._next_row(), column=0, sticky="ew", pady=(2, 14))
        body = card.body
        body.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(body, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.status_pill = StatusPill(top, text="중지", big=True)
        self.app.widgets["status_pill"] = self.status_pill
        self.status_pill.grid(row=0, column=0, sticky="w")
        self.uptime_label = ctk.CTkLabel(
            top,
            text="가동 00:00:00",
            font=theme.font(ctk, 20, "bold", mono=True),
            text_color=PALETTE["text"],
        )
        self.uptime_label.grid(row=0, column=1, sticky="e")

        self.state_detail = label(body, "대기 중입니다. '시작'을 누르면 봇이 실행됩니다.", size=11, color=PALETTE["dim"])
        self.state_detail.grid(row=1, column=0, sticky="w", pady=(6, 12))

        actions = ctk.CTkFrame(body, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="ew")
        actions.grid_columnconfigure(3, weight=1)
        self.btn_start = button(actions, "시작", self.app.on_start, kind="primary", width=104)
        self.btn_start.grid(row=0, column=0, padx=(0, 8))
        self.btn_stop = button(actions, "중지", self.app.on_stop, width=88)
        self.btn_stop.grid(row=0, column=1, padx=(0, 8))
        self.btn_restart = button(actions, "재시작", self.app.on_restart, width=88)
        self.btn_restart.grid(row=0, column=2)

        right = ctk.CTkFrame(actions, fg_color="transparent")
        right.grid(row=0, column=3, sticky="e")
        self.auto_restart_var = tk.IntVar(value=1 if self.app.settings.auto_restart else 0)
        self.auto_restart_switch = ctk.CTkSwitch(
            right,
            text="오류 시 자동 재시작",
            variable=self.auto_restart_var,
            command=self._on_auto_restart,
            font=theme.font(ctk, 12),
            text_color=PALETTE["muted"],
            progress_color=PALETTE["accent"],
            button_color=PALETTE["text"],
            button_hover_color="#FFFFFF",
            width=44,
        )
        self.auto_restart_switch.grid(row=0, column=0, sticky="e")

        self.restart_note = hint(body, "", color=PALETTE["warn"])
        self.restart_note.grid(row=3, column=0, sticky="w", pady=(10, 0))
        self.restart_note.grid_remove()

    def _build_connection_card(self) -> None:
        card = Card(self, "Discord 연결", "Developer Portal → Bot 에서 복사한 토큰과 서버 ID를 넣어 주세요.")
        card.grid(row=self._next_row(), column=0, sticky="ew", pady=(0, 14))
        body = card.body

        self.token_var = tk.StringVar(value=self.app.settings.token)
        self.token_entry = entry(body, placeholder="봇 토큰", show="•")
        self.token_entry.configure(textvariable=self.token_var)
        self.token_toggle = button(body, "보기", self._toggle_token, width=64)
        self.btn_check = button(body, "토큰 확인", self.on_check_token, width=96)
        self._form_row(
            body,
            0,
            "봇 토큰",
            self.token_entry,
            [self.token_toggle, self.btn_check],
            "토큰은 DPAPI로 암호화해 host.json에 저장됩니다.",
        )

        self.guild_var = tk.StringVar(value=self.app.settings.guild_id)
        self.guild_entry = entry(body, placeholder="예: 123456789012345678")
        self.guild_entry.configure(textvariable=self.guild_var)
        self._form_row(
            body,
            1,
            "서버 ID",
            self.guild_entry,
            explain="Discord 설정 → 고급 → 개발자 모드 → 서버 우클릭 'ID 복사'.",
        )

        self.check_result = label(body, "", size=12, color=PALETTE["muted"], wraplength=620)
        self.check_result.grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.check_result.grid_remove()

        self.invite_frame = ctk.CTkFrame(body, fg_color="transparent")
        self.invite_frame.grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.btn_invite = button(self.invite_frame, "봇 초대 링크 열기", self.on_open_invite, width=140)
        self.btn_invite.grid(row=0, column=0)
        self.invite_frame.grid_remove()

        self.app.register_var(self.token_var)
        self.app.register_var(self.guild_var)

    def _build_web_card(self) -> None:
        card = Card(self, "웹 관리자 패널", "상품·재고·주문을 브라우저에서 관리합니다 (기본 포트 8765).")
        card.grid(row=self._next_row(), column=0, sticky="ew", pady=(0, 14))
        body = card.body

        self.web_id_var = tk.StringVar(value=self.app.settings.web_admin_id)
        self.web_id_entry = entry(body, placeholder="admin")
        self.web_id_entry.configure(textvariable=self.web_id_var)
        self._form_row(body, 0, "관리자 ID", self.web_id_entry)

        self.web_pw_var = tk.StringVar(value=self.app.settings.web_admin_password)
        self.web_pw_entry = entry(body, placeholder="비밀번호", show="•")
        self.web_pw_entry.configure(textvariable=self.web_pw_var)
        self.pw_toggle = button(body, "보기", self._toggle_password, width=64)
        self.pw_copy = button(body, "복사", self._copy_password, width=64)
        self.pw_regen = button(body, "재생성", self._regen_password, width=72, kind="danger")
        self._form_row(
            body,
            1,
            "비밀번호",
            self.web_pw_entry,
            [self.pw_toggle, self.pw_copy, self.pw_regen],
            "첫 실행 시 14자리 임의 비밀번호가 자동 생성됩니다.",
        )

        self.port_var = tk.StringVar(value=str(self.app.settings.port))
        self.port_entry = entry(body, placeholder="8765", width=110)
        self.port_entry.configure(textvariable=self.port_var)
        self._form_row(body, 2, "포트", self.port_entry, explain="같은 포트를 쓰는 프로그램이 있으면 다른 번호로 바꿔 주세요.")

        lan_row = ctk.CTkFrame(body, fg_color="transparent")
        lan_row.grid(row=3, column=0, sticky="ew", pady=(4, 2))
        lan_row.grid_columnconfigure(1, weight=1)
        label(lan_row, "LAN 접속", size=12, color=PALETTE["muted"]).grid(row=0, column=0, sticky="w", padx=(0, 12))
        self.lan_var = tk.IntVar(value=1 if self.app.settings.lan_access else 0)
        self.lan_switch = ctk.CTkSwitch(
            lan_row,
            text="같은 네트워크의 다른 기기에서 접속 허용 (0.0.0.0)",
            variable=self.lan_var,
            command=self._on_lan_toggle,
            font=theme.font(ctk, 12),
            text_color=PALETTE["text"],
            progress_color=PALETTE["accent"],
        )
        self.lan_switch.grid(row=0, column=1, sticky="w")
        self.lan_warning = hint(
            body,
            "⚠ 공유기 포트포워딩 없이 같은 Wi-Fi에서만 열립니다. 신뢰하는 네트워크에서만 사용하세요.",
            color=PALETTE["warn"],
        )
        self.lan_warning.grid(row=4, column=0, sticky="w", pady=(2, 6))
        if not self.app.settings.lan_access:
            self.lan_warning.grid_remove()

        url_row = ctk.CTkFrame(body, fg_color="transparent")
        url_row.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        url_row.grid_columnconfigure(0, weight=1)
        self.url_label = ctk.CTkLabel(
            url_row,
            text="http://127.0.0.1:8765",
            font=theme.font(ctk, 12, mono=True),
            text_color=PALETTE["accent"],
            anchor="w",
        )
        self.url_label.grid(row=0, column=0, sticky="w")
        self.btn_open_panel = button(url_row, "패널 열기", self.app.on_open_panel, kind="ghost", width=96)
        self.btn_open_panel.grid(row=0, column=1, padx=(8, 6))
        self.btn_copy_url = button(url_row, "URL 복사", self._copy_url, width=88)
        self.btn_copy_url.grid(row=0, column=2)

        for var in (self.web_id_var, self.web_pw_var, self.port_var):
            self.app.register_var(var)
        self._update_url()

    def _build_data_card(self) -> None:
        card = Card(self, "데이터 · 백업", "상품/재고/주문 데이터는 서버별 SQLite 파일로 저장됩니다.")
        card.grid(row=self._next_row(), column=0, sticky="ew", pady=(0, 14))
        body = card.body

        data_row = ctk.CTkFrame(body, fg_color="transparent")
        data_row.grid(row=0, column=0, sticky="ew")
        data_row.grid_columnconfigure(1, weight=1)
        label(data_row, "데이터 폴더", size=12, color=PALETTE["muted"]).grid(row=0, column=0, sticky="w", padx=(0, 12))
        self.data_path_label = ctk.CTkLabel(
            data_row,
            text=str(self.app.data_dir()),
            font=theme.font(ctk, 11, mono=True),
            text_color=PALETTE["dim"],
            anchor="w",
        )
        self.data_path_label.grid(row=0, column=1, sticky="w")
        self.btn_open_data = button(data_row, "열기", self._open_data_dir, width=64)
        self.btn_open_data.grid(row=0, column=2, padx=(8, 0))

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=1, column=0, sticky="w", pady=(12, 0))
        self.btn_backup = button(btns, "백업 만들기 (ZIP)", self.on_backup, width=140, kind="success")
        self.btn_backup.grid(row=0, column=0, padx=(0, 8))
        self.btn_restore = button(btns, "백업에서 복원", self.on_restore, width=124)
        self.btn_restore.grid(row=0, column=1, padx=(0, 8))
        self.btn_backups = button(btns, "백업 폴더 열기", self._open_backups, width=120)
        self.btn_backups.grid(row=0, column=2)

        self.backup_note = hint(body, "", color=PALETTE["dim"])
        self.backup_note.grid(row=2, column=0, sticky="w", pady=(10, 0))
        self._refresh_backup_note()

    def _build_nowpayments_card(self) -> None:
        card = Collapsible(
            self,
            "NOWPayments 코인 자동 충전 (선택)",
            expanded=bool(self.app.settings.nowpayments_api_key),
        )
        card.grid(row=self._next_row(), column=0, sticky="ew", pady=(0, 8))
        body = card.body
        self.app.widgets["nowpayments_card"] = card

        self.np_key_var = tk.StringVar(value=self.app.settings.nowpayments_api_key)
        self.np_key_entry = entry(body, placeholder="API 키")
        self.np_key_entry.configure(textvariable=self.np_key_var)
        self._form_row(body, 0, "API 키", self.np_key_entry)

        self.np_ipn_var = tk.StringVar(value=self.app.settings.nowpayments_ipn_secret)
        self.np_ipn_entry = entry(body, placeholder="IPN Secret", show="•")
        self.np_ipn_entry.configure(textvariable=self.np_ipn_var)
        self._form_row(body, 1, "IPN 시크릿", self.np_ipn_entry)

        self.np_cur_var = tk.StringVar(value=self.app.settings.nowpayments_currency)
        self.np_cur_entry = entry(body, placeholder="usdttrc20", width=140)
        self.np_cur_entry.configure(textvariable=self.np_cur_var)
        self._form_row(body, 2, "결제 통화", self.np_cur_entry, explain="예: usdttrc20, btc, eth")

        self.np_url_var = tk.StringVar(value=self.app.settings.web_public_url)
        self.np_url_entry = entry(body, placeholder="https://bot.example.com")
        self.np_url_entry.configure(textvariable=self.np_url_var)
        self._form_row(
            body,
            3,
            "공개 URL",
            self.np_url_entry,
            explain="IPN 웹훅 주소는 {공개 URL}/api/webhooks/nowpayments 입니다. 외부에서 접속 가능한 주소가 필요합니다.",
        )

        for var in (self.np_key_var, self.np_ipn_var, self.np_cur_var, self.np_url_var):
            self.app.register_var(var)

    # ------------------------------------------------------------------ actions
    def _on_auto_restart(self) -> None:
        self.app.settings.auto_restart = bool(self.auto_restart_var.get())
        self.app.schedule_save()

    def _toggle_token(self) -> None:
        self._token_visible = not self._token_visible
        self.token_entry.configure(show="" if self._token_visible else "•")
        self.token_toggle.configure(text="숨기기" if self._token_visible else "보기")

    def _toggle_password(self) -> None:
        self._password_visible = not self._password_visible
        self.web_pw_entry.configure(show="" if self._password_visible else "•")
        self.pw_toggle.configure(text="숨기기" if self._password_visible else "보기")

    def _copy_password(self) -> None:
        self.app.copy_to_clipboard(self.web_pw_var.get(), "웹 관리자 비밀번호를 복사했습니다.")

    def _regen_password(self) -> None:
        if not messagebox.askyesno(
            "비밀번호 재생성",
            "새 14자리 비밀번호로 바꿉니다.\n이미 로그인한 브라우저 세션은 계속 유지되지만, 새 비밀번호로 다시 로그인해야 합니다.\n\n계속할까요?",
            parent=self.app.root,
        ):
            return
        from host.settings import generate_password

        new_password = generate_password()
        self.web_pw_var.set(new_password)
        self.web_pw_entry.configure(show="")
        self._password_visible = True
        self.pw_toggle.configure(text="숨기기")
        self.app.copy_to_clipboard(new_password, "새 비밀번호를 만들어 복사했습니다. 봇을 재시작하면 적용됩니다.")

    def _on_lan_toggle(self) -> None:
        enabled = bool(self.lan_var.get())
        self.app.settings.lan_access = enabled
        if enabled:
            self.lan_warning.grid()
        else:
            self.lan_warning.grid_remove()
        self._update_url()
        self.app.schedule_save()

    def _update_url(self) -> None:
        try:
            port = int(self.port_var.get() or 0)
        except ValueError:
            port = self.app.settings.port
        host = self.app.public_host()
        self.url_label.configure(text=f"http://{host}:{port}")

    def _copy_url(self) -> None:
        self.app.copy_to_clipboard(self.app.panel_url(), "패널 주소를 복사했습니다.")

    def _open_data_dir(self) -> None:
        try:
            paths.open_in_file_manager(self.app.data_dir())
            self.app.show_toast(f"데이터 폴더를 열었습니다: {self.app.data_dir()}")
        except Exception as exc:
            messagebox.showerror("폴더 열기 실패", str(exc), parent=self.app.root)

    def _open_backups(self) -> None:
        try:
            paths.open_in_file_manager(paths.backups_dir())
        except Exception as exc:
            messagebox.showerror("폴더 열기 실패", str(exc), parent=self.app.root)

    def on_backup(self) -> None:
        try:
            info = backup_mod.create_backup(self.app.data_dir(), paths.backups_dir())
        except Exception as exc:
            messagebox.showerror("백업 실패", f"{type(exc).__name__}: {exc}", parent=self.app.root)
            return
        self._refresh_backup_note(f"방금 백업: {info.summary()}")
        self.app.show_toast(f"백업 완료: {info.path.name} ({info.files}개 파일)", "ok")

    def on_restore(self) -> None:
        if self.app.proc.alive:
            if not messagebox.askyesno(
                "복원 전 확인",
                "봇이 실행 중입니다. 복원하려면 먼저 중지해야 합니다.\n지금 중지하고 계속할까요?",
                parent=self.app.root,
            ):
                return
            self.app.on_stop(quiet=True)
        path = filedialog.askopenfilename(
            parent=self.app.root,
            title="복원할 백업 ZIP 선택",
            initialdir=str(paths.backups_dir()),
            filetypes=[("ZIP 백업", "*.zip"), ("모든 파일", "*.*")],
        )
        if not path:
            return
        try:
            info = backup_mod.inspect_backup(Path(path))
        except Exception as exc:
            messagebox.showerror("백업 확인 실패", str(exc), parent=self.app.root)
            return
        if not messagebox.askyesno(
            "복원 확인",
            f"백업 파일: {Path(path).name}\n파일 {info['files']}개 · 서버 {', '.join(info['servers']) or '없음'}\n\n"
            "현재 데이터는 자동으로 안전 백업된 뒤 교체됩니다. 계속할까요?",
            parent=self.app.root,
        ):
            return
        try:
            result = backup_mod.restore_backup(Path(path), self.app.data_dir(), paths.backups_dir())
        except Exception as exc:
            messagebox.showerror("복원 실패", f"{type(exc).__name__}: {exc}", parent=self.app.root)
            return
        self._refresh_backup_note(f"복원 완료 · 안전 백업: {Path(result['safety_backup']).name if result.get('safety_backup') else '없음'}")
        self.app.show_toast("데이터를 복원했습니다. '시작'을 눌러 봇을 켜세요.", "ok")

    def _refresh_backup_note(self, extra: str = "") -> None:
        try:
            items = backup_mod.list_backups(paths.backups_dir())
        except Exception:
            items = []
        if extra:
            self.backup_note.configure(text=extra)
        elif items:
            self.backup_note.configure(text=f"최근 백업: {items[0].summary()}")
        else:
            self.backup_note.configure(text=f"백업 폴더: {paths.backups_dir()}")

    def on_check_token(self) -> None:
        token = self.token_var.get().strip()
        guild = self.guild_var.get().strip()
        self.btn_check.configure(state="disabled", text="확인 중…")
        self.check_result.grid()
        self.check_result.configure(text="Discord에 확인하는 중입니다…", text_color=PALETTE["muted"])

        def work() -> None:
            result = tokencheck.check(token, guild)
            self.app.ui_event("token_result", result=result)

        threading.Thread(target=work, name="token-check", daemon=True).start()

    def show_token_result(self, result) -> None:
        self.btn_check.configure(state="normal", text="토큰 확인")
        color = PALETTE["ok"] if result.ok else PALETTE["err"]
        self.check_result.configure(text=result.message, text_color=color)
        self.check_result.grid()
        if result.user_id:
            self.app.bot_user_id = result.user_id
            self.btn_invite.configure(state="normal")
        if result.ok:
            self.invite_frame.grid()
            self.app.show_toast("토큰이 정상입니다.", "ok")
            if result.guild_name:
                self.guild_entry.configure(border_color=PALETTE["ok"])
        else:
            self.app.show_toast("토큰 확인에 실패했습니다. 로그를 확인하세요.", "err")

    def on_open_invite(self) -> None:
        url = tokencheck.invite_url(self.app.bot_user_id)
        if not url:
            messagebox.showinfo(
                "초대 링크",
                "먼저 '토큰 확인'을 해 주세요. 봇 ID를 알아야 초대 링크를 만들 수 있습니다.",
                parent=self.app.root,
            )
            return
        self.app.open_url(url)
