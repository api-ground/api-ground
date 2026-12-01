"""Visual theme: a dark slate developer-tool look for CustomTkinter."""

from __future__ import annotations

import sys

PALETTE = {
    "bg": "#0B0F14",
    "surface": "#111823",
    "surface_2": "#17212E",
    "surface_3": "#1E2A39",
    "border": "#22303F",
    "border_strong": "#2D3E52",
    "text": "#E8EEF5",
    "muted": "#93A4B8",
    "dim": "#5F7186",
    "accent": "#4C8DFF",
    "accent_hover": "#3B7BEA",
    "accent_soft": "#1B2C47",
    "ok": "#35D39A",
    "ok_soft": "#12291F",
    "warn": "#F2B233",
    "warn_soft": "#2A2413",
    "err": "#F2555A",
    "err_soft": "#2C1618",
    "log_bg": "#070C11",
    "selection": "#254B7A",
}

STATE_COLORS = {
    "실행 중": PALETTE["ok"],
    "시작 중": PALETTE["accent"],
    "중지": PALETTE["dim"],
    "중지 중": PALETTE["warn"],
    "재시작 대기": PALETTE["warn"],
    "오류": PALETTE["err"],
}


def ui_family() -> str:
    if sys.platform.startswith("win"):
        return "Malgun Gothic"
    if sys.platform == "darwin":
        return "Apple SD Gothic Neo"
    return "Noto Sans CJK KR"


def mono_family() -> str:
    if sys.platform.startswith("win"):
        return "Consolas"
    if sys.platform == "darwin":
        return "Menlo"
    return "DejaVu Sans Mono"


def apply(ctk) -> None:
    """Configure CustomTkinter globally.  Safe to call once per process."""
    ctk.set_appearance_mode("dark")
    try:
        ctk.set_default_color_theme("dark-blue")
    except Exception:
        pass


def font(ctk, size: int = 13, weight: str = "normal", mono: bool = False):
    return ctk.CTkFont(family=mono_family() if mono else ui_family(), size=size, weight=weight)
