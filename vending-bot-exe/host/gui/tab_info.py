"""The 정보 (info) tab: environment details and the short setup guide."""

from __future__ import annotations

import platform
import sys

import customtkinter as ctk

from host import APP_VERSION, paths
from host.gui import theme
from host.gui.theme import PALETTE
from host.gui.widgets import Card, button, hint, label

DEVELOPER_PORTAL = "https://discord.com/developers/applications"


class InfoTab(ctk.CTkScrollableFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0, scrollbar_button_color=PALETTE["surface_3"])
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        row = 0

        env = Card(self, "환경", "문제가 생겼을 때 아래 정보를 함께 알려 주세요.")
        env.grid(row=row, column=0, sticky="ew", pady=(2, 14))
        row += 1
        body = env.body
        body.grid_columnconfigure(1, weight=1)
        data_rows = [
            ("버전", f"VendingBotHost {APP_VERSION}"),
            ("실행 방식", "단일 실행 파일(.exe)" if paths.is_frozen() else "소스 실행 (python app.py)"),
            ("파이썬", f"{platform.python_version()} · {platform.machine()}"),
            ("운영체제", f"{platform.system()} {platform.release()}"),
            ("프로그램 폴더", str(paths.app_dir())),
            ("설정 파일", str(paths.config_path())),
            ("데이터 폴더", str(app.data_dir())),
            ("세션 로그", str(paths.logs_dir())),
        ]
        for i, (key, value) in enumerate(data_rows):
            label(body, key, size=11, color=PALETTE["muted"]).grid(row=i, column=0, sticky="nw", padx=(0, 14), pady=2)
            ctk.CTkLabel(
                body,
                text=value,
                font=theme.font(ctk, 11, mono=True),
                text_color=PALETTE["dim"],
                anchor="w",
                justify="left",
                wraplength=520,
            ).grid(row=i, column=1, sticky="w", pady=2)

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=len(data_rows), column=0, columnspan=2, sticky="w", pady=(12, 0))
        button(btns, "설정 파일 위치 열기", self._open_config, width=140).grid(row=0, column=0, padx=(0, 8))
        button(btns, "로그 폴더 열기", self._open_logs, width=120).grid(row=0, column=1, padx=(0, 8))
        button(btns, "데이터 폴더 열기", self._open_data, width=120).grid(row=0, column=2)

        guide = Card(self, "처음 설정 3단계", "한 번만 하면 됩니다.")
        guide.grid(row=row, column=0, sticky="ew", pady=(0, 14))
        row += 1
        gbody = guide.body
        gbody.grid_columnconfigure(0, weight=1)
        steps = [
            ("1. 봇 만들기", "Developer Portal → New Application → Bot → 'Reset Token'으로 토큰을 복사합니다."),
            ("2. Message Content Intent 켜기", "Developer Portal → Bot → Privileged Gateway Intents → MESSAGE CONTENT INTENT 를 켭니다. 안 켜면 입금 알림 자동 확인이 동작하지 않습니다."),
            ("3. 봇 초대 + 서버 ID", "OAuth2 → URL Generator 에서 bot · applications.commands 를 선택해 초대하고, 서버 ID를 복사해 위 탭에 넣습니다."),
        ]
        for i, (title, desc) in enumerate(steps):
            label(gbody, title, size=12, color=PALETTE["text"], bold=True).grid(row=i * 2, column=0, sticky="w", pady=(6 if i else 0, 0))
            hint(gbody, desc, color=PALETTE["muted"]).grid(row=i * 2 + 1, column=0, sticky="w", pady=(2, 4))
        row_btns = ctk.CTkFrame(gbody, fg_color="transparent")
        row_btns.grid(row=len(steps) * 2, column=0, sticky="w", pady=(10, 0))
        button(row_btns, "Developer Portal 열기", lambda: self.app.open_url(DEVELOPER_PORTAL), width=160).grid(row=0, column=0, padx=(0, 8))
        button(row_btns, "봇 초대 링크", self._invite, width=120).grid(row=0, column=1)

        tips = Card(self, "알아두면 좋은 것", "")
        tips.grid(row=row, column=0, sticky="ew", pady=(0, 14))
        row += 1
        tbody = tips.body
        tbody.grid_columnconfigure(0, weight=1)
        notes = [
            "• 첨부 폴더를 통째로 옮겨도 그대로 동작합니다 (portable). 설정과 데이터가 exe 옆에 저장됩니다.",
            "• 봇을 재시작해야 설정 변경(포트, LAN, 토큰)이 적용됩니다.",
            "• 웹 패널은 처음 접속할 때 관리자 ID/비밀번호를 물어봅니다. 브라우저 탭을 닫아도 30일간 유지됩니다.",
            "• 백업은 zip 파일 하나로 떨어집니다. 복원 시 현재 데이터는 자동으로 data.old-<시각> 폴더에 보관됩니다.",
            "• 자동 재시작은 비정상 종료에만 동작합니다. 토큰 오류·설정 오류는 원인을 고쳐야 합니다.",
        ]
        for i, text in enumerate(notes):
            hint(tbody, text, color=PALETTE["muted"]).grid(row=i, column=0, sticky="w", pady=2)

    # ------------------------------------------------------------------ actions
    def _open_config(self) -> None:
        self.app.open_url(str(paths.config_dir()))

    def _open_logs(self) -> None:
        self.app.open_url(str(paths.logs_dir()))

    def _open_data(self) -> None:
        self.app.open_url(str(self.app.data_dir()))

    def _invite(self) -> None:
        from host import tokencheck

        url = tokencheck.invite_url(self.app.bot_user_id)
        if not url:
            self.app.show_toast("'제어' 탭에서 토큰 확인을 먼저 해 주세요.", "warn")
            return
        self.app.open_url(url)


def platform_bits() -> str:
    return f"{platform.system()} {platform.release()} ({platform.machine()}) · Python {sys.version.split()[0]}"
