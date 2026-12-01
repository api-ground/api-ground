"""The 로그 (logs) tab: live console with filtering, search, copy and save."""

from __future__ import annotations

from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from host import paths
from host.gui import theme
from host.gui.theme import PALETTE
from host.gui.widgets import button, entry
from host.logs import ERROR, INFO, WARN

TAG_COLORS = {
    INFO: PALETTE["text"],
    WARN: PALETTE["warn"],
    ERROR: PALETTE["err"],
}
MAX_RENDERED_LINES = 5000
RENDER_LIMIT_ON_FILTER = 2500


class LogsTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.level = app.settings.log_level_filter if app.settings.log_level_filter in ("전체", "정보", "경고", "오류") else "전체"
        self.keyword = ""
        self._search_job = None
        self._cursor = 0
        self._line_count = 0

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # toolbar -------------------------------------------------------------
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", pady=(2, 8))
        bar.grid_columnconfigure(1, weight=1)

        self.level_seg = ctk.CTkSegmentedButton(
            bar,
            values=["전체", "정보", "경고", "오류"],
            command=self._on_level,
            font=theme.font(ctk, 12),
            height=32,
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["surface_2"],
            unselected_hover_color=PALETTE["surface_3"],
            text_color=PALETTE["text"],
            corner_radius=9,
        )
        self.level_seg.grid(row=0, column=0, sticky="w")
        self.level_seg.set(self.level)

        self.search_var = ctk.StringVar()
        self.search_entry = entry(bar, placeholder="로그 검색 (예: 오류, ready, 구매)", width=260)
        self.search_entry.configure(textvariable=self.search_var)
        self.search_entry.grid(row=0, column=1, sticky="ew", padx=(10, 10))
        self.search_var.trace_add("write", self._on_search_change)

        self.autoscroll_var = ctk.IntVar(value=1 if self.app.settings.auto_scroll else 0)
        self.autoscroll = ctk.CTkSwitch(
            bar,
            text="자동 스크롤",
            variable=self.autoscroll_var,
            command=self._on_autoscroll,
            font=theme.font(ctk, 12),
            text_color=PALETTE["muted"],
            progress_color=PALETTE["accent"],
        )
        self.autoscroll.grid(row=0, column=2, sticky="e")

        bar2 = ctk.CTkFrame(self, fg_color="transparent")
        bar2.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        bar2.grid_columnconfigure(0, weight=1)
        self.count_label = ctk.CTkLabel(
            bar2,
            text="0줄",
            font=theme.font(ctk, 11),
            text_color=PALETTE["dim"],
            anchor="w",
        )
        self.count_label.grid(row=0, column=0, sticky="w")
        self.btn_clear = button(bar2, "지우기", self.clear, width=76)
        self.btn_clear.grid(row=0, column=1, padx=(0, 6))
        self.btn_copy = button(bar2, "복사", self.copy_all, width=76)
        self.btn_copy.grid(row=0, column=2, padx=(0, 6))
        self.btn_save = button(bar2, "파일로 저장", self.save_file, width=110)
        self.btn_save.grid(row=0, column=3)

        # console -------------------------------------------------------------
        self.box = ctk.CTkTextbox(
            self,
            fg_color=PALETTE["log_bg"],
            border_width=1,
            border_color=PALETTE["border"],
            corner_radius=12,
            text_color=PALETTE["text"],
            font=theme.font(ctk, 11, mono=True),
            wrap="none",
            activate_scrollbars=True,
            scrollbar_button_color=PALETTE["surface_3"],
            scrollbar_button_hover_color=PALETTE["border_strong"],
        )
        self.box.grid(row=2, column=0, sticky="nsew")
        self._inner = getattr(self.box, "_textbox", self.box)
        self._colored = hasattr(self._inner, "tag_config")
        if self._colored:
            for name, color in TAG_COLORS.items():
                self._inner.tag_config(name, foreground=color)
            self._inner.tag_config("time", foreground=PALETTE["dim"])
            self._inner.tag_config("banner", foreground=PALETTE["accent"])
        self.box.configure(state="disabled")

        self.append_banner("로그가 여기에 표시됩니다. '시작'을 누르면 봇의 출력이 실시간으로 나타납니다.")

    # ------------------------------------------------------------------ filters
    def _on_level(self, value: str) -> None:
        self.level = value
        self.app.settings.log_level_filter = value
        self.app.schedule_save()
        self.refresh_all()

    def _on_search_change(self, *_args) -> None:
        if self._search_job:
            try:
                self.after_cancel(self._search_job)
            except Exception:
                pass
        self._search_job = self.after(300, lambda: self._apply_keyword(self.search_var.get()))

    def _apply_keyword(self, text: str) -> None:
        self.keyword = (text or "").strip()
        self.refresh_all()

    def _on_autoscroll(self) -> None:
        self.app.settings.auto_scroll = bool(self.autoscroll_var.get())
        self.app.schedule_save()

    def matches(self, record) -> bool:
        if self.level != "전체" and record.level != self.level:
            return False
        if self.keyword and self.keyword.lower() not in record.text.lower():
            return False
        return True

    # ------------------------------------------------------------------ writing
    def _write(self, parts: list[tuple[str, str]]) -> None:
        self.box.configure(state="normal")
        for text, tag in parts:
            if self._colored:
                self._inner.insert("end", text, tag)
            else:
                self._inner.insert("end", text)
        self._trim()
        self.box.configure(state="disabled")
        if self.autoscroll_var.get():
            self.box.see("end")

    def _trim(self) -> None:
        try:
            total = int(self._inner.index("end-1c").split(".")[0])
        except Exception:
            return
        if total > MAX_RENDERED_LINES:
            self._inner.delete("1.0", f"{total - MAX_RENDERED_LINES + 500}.0")

    def append_banner(self, text: str) -> None:
        self._write([(f"— {text} —\n", "banner")])
        self._update_count()

    def append_new(self) -> None:
        records, cursor = self.app.log_bus.since(self._cursor)
        self._cursor = cursor
        if not records:
            return
        parts: list[tuple[str, str]] = []
        for rec in records:
            if not self.matches(rec):
                continue
            parts.append((f"{rec.formatted_time()} ", "time"))
            parts.append((f"{rec.text}\n", rec.level))
        if parts:
            self._write(parts)
        self._update_count()

    def refresh_all(self) -> None:
        records, cursor = self.app.log_bus.since(0)
        self._cursor = cursor
        self.box.configure(state="normal")
        self._inner.delete("1.0", "end")
        self.box.configure(state="disabled")
        shown = [r for r in records if self.matches(r)][-RENDER_LIMIT_ON_FILTER:]
        if shown:
            parts: list[tuple[str, str]] = []
            for rec in shown:
                parts.append((f"{rec.formatted_time()} ", "time"))
                parts.append((f"{rec.text}\n", rec.level))
            self._write(parts)
        self._update_count()

    def _update_count(self) -> None:
        total = self.app.log_bus.count()
        self._line_count = total
        label = f"{total:,}줄"
        if self.level != "전체" or self.keyword:
            label += f" · 필터: {self.level}" + (f" '{self.keyword}'" if self.keyword else "")
        self.count_label.configure(text=label)

    # ------------------------------------------------------------------ actions
    def clear(self) -> None:
        self.app.log_bus.clear()
        self._cursor = self.app.log_bus.count()
        self.box.configure(state="normal")
        self._inner.delete("1.0", "end")
        self.box.configure(state="disabled")
        self._update_count()

    def copy_all(self) -> None:
        text = self.app.log_bus.to_text(self.level, self.keyword)
        if not text:
            self.app.show_toast("복사할 로그가 없습니다.", "warn")
            return
        self.app.copy_to_clipboard(text, f"로그 {text.count(chr(10)) + 1:,}줄을 복사했습니다.")

    def save_file(self) -> None:
        default_name = f"vendingbot-log-{__import__('time').strftime('%Y%m%d-%H%M%S')}.txt"
        path = filedialog.asksaveasfilename(
            parent=self.app.root,
            title="로그 저장",
            initialdir=str(paths.logs_dir()),
            initialfile=default_name,
            defaultextension=".txt",
            filetypes=[("텍스트", "*.txt"), ("모든 파일", "*.*")],
        )
        if not path:
            return
        try:
            self.app.log_bus.save(Path(path), self.level, self.keyword)
        except Exception as exc:
            messagebox.showerror("저장 실패", str(exc), parent=self.app.root)
            return
        self.app.show_toast(f"로그를 저장했습니다: {Path(path).name}", "ok")
