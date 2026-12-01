"""Small reusable widgets for the host window."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

import customtkinter as ctk

from host.gui import theme
from host.gui.theme import PALETTE


class Card(ctk.CTkFrame):
    """Rounded surface with a title line and a body frame."""

    def __init__(
        self,
        master,
        title: str = "",
        subtitle: str = "",
        *,
        pad: int = 18,
        **kwargs,
    ) -> None:
        kwargs.setdefault("fg_color", PALETTE["surface"])
        kwargs.setdefault("corner_radius", 14)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", PALETTE["border"])
        super().__init__(master, **kwargs)
        self.grid_columnconfigure(0, weight=1)

        row = 0
        self.header = ctk.CTkFrame(self, fg_color="transparent")
        self.header.grid(row=0, column=0, sticky="ew", padx=pad, pady=(pad - 4, 0))
        self.header.grid_columnconfigure(0, weight=1)
        self._title_label = None
        self._subtitle_label = None
        if title:
            self._title_label = ctk.CTkLabel(
                self.header,
                text=title,
                font=theme.font(ctk, 14, "bold"),
                text_color=PALETTE["text"],
                anchor="w",
            )
            self._title_label.grid(row=0, column=0, sticky="w")
        if subtitle:
            self._subtitle_label = ctk.CTkLabel(
                self.header,
                text=subtitle,
                font=theme.font(ctk, 11),
                text_color=PALETTE["muted"],
                anchor="w",
                justify="left",
            )
            self._subtitle_label.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.header_actions = ctk.CTkFrame(self.header, fg_color="transparent")
        self.header_actions.grid(row=0, column=1, rowspan=2, sticky="e")
        row = 1

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=row, column=0, sticky="nsew", padx=pad, pady=(10, pad))
        self.body.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(row, weight=1)

    def set_subtitle(self, text: str) -> None:
        if self._subtitle_label is not None:
            self._subtitle_label.configure(text=text)


class StatusPill(ctk.CTkFrame):
    """Coloured dot + text used in the header and on the status card."""

    def __init__(self, master, text: str = "중지", *, big: bool = False, **kwargs) -> None:
        kwargs.setdefault("fg_color", PALETTE["surface_2"])
        kwargs.setdefault("corner_radius", 999)
        super().__init__(master, **kwargs)
        size = 12 if big else 9
        pad = 12 if big else 8
        self._dot = tk.Canvas(
            self,
            width=size + 6,
            height=size + 6,
            highlightthickness=0,
            bd=0,
            bg=kwargs.get("fg_color", PALETTE["surface_2"])
            if isinstance(kwargs.get("fg_color"), str)
            else PALETTE["surface_2"],
        )
        self._dot.grid(row=0, column=0, padx=(pad, 4), pady=pad if big else 4)
        self._oval = self._dot.create_oval(3, 3, 3 + size, 3 + size, fill=PALETTE["dim"], outline="")
        self._label = ctk.CTkLabel(
            self,
            text=text,
            font=theme.font(ctk, 13 if big else 11, "bold"),
            text_color=PALETTE["muted"],
        )
        self._label.grid(row=0, column=1, padx=(0, pad), pady=pad if big else 4)

    def set(self, text: str, color: str | None = None) -> None:
        color = color or theme.STATE_COLORS.get(text, PALETTE["muted"])
        try:
            # Keep the canvas background in sync with the underlying frame.
            fg = self.cget("fg_color")
            if isinstance(fg, str):
                self._dot.configure(bg=fg)
        except Exception:
            pass
        try:
            self._dot.itemconfigure(self._oval, fill=color)
        except Exception:
            pass
        self._label.configure(text=text, text_color=color if text != "중지" else PALETTE["muted"])


class Collapsible(ctk.CTkFrame):
    """A card whose body can be folded away; remembers state via callback."""

    def __init__(
        self,
        master,
        title: str,
        *,
        expanded: bool = False,
        subtitle: str = "",
        on_toggle: Callable[[bool], None] | None = None,
        **kwargs,
    ) -> None:
        kwargs.setdefault("fg_color", PALETTE["surface"])
        kwargs.setdefault("corner_radius", 14)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", PALETTE["border"])
        super().__init__(master, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        self._expanded = bool(expanded)
        self._on_toggle = on_toggle

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 0))
        head.grid_columnconfigure(1, weight=1)

        self._arrow = ctk.CTkButton(
            head,
            text="▾" if self._expanded else "▸",
            width=26,
            height=26,
            corner_radius=8,
            fg_color="transparent",
            hover_color=PALETTE["surface_3"],
            text_color=PALETTE["muted"],
            font=theme.font(ctk, 12),
            command=self.toggle,
        )
        self._arrow.grid(row=0, column=0, padx=(0, 4))
        self._title = ctk.CTkLabel(
            head,
            text=title,
            font=theme.font(ctk, 13, "bold"),
            text_color=PALETTE["text"],
            anchor="w",
        )
        self._title.grid(row=0, column=1, sticky="w")
        for widget in (self._title, head):
            try:
                widget.bind("<Button-1>", lambda _e: self.toggle())
            except Exception:
                pass
        if subtitle:
            ctk.CTkLabel(
                head,
                text=subtitle,
                font=theme.font(ctk, 11),
                text_color=PALETTE["muted"],
                anchor="w",
            ).grid(row=1, column=1, sticky="w", pady=(2, 0))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(4, 16))
        self.body.grid_columnconfigure(0, weight=1)
        if not self._expanded:
            self.body.grid_remove()

    @property
    def expanded(self) -> bool:
        return self._expanded

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def set_expanded(self, value: bool) -> None:
        self._expanded = bool(value)
        self._arrow.configure(text="▾" if self._expanded else "▸")
        if self._expanded:
            self.body.grid()
        else:
            self.body.grid_remove()
        if self._on_toggle:
            try:
                self._on_toggle(self._expanded)
            except Exception:
                pass


def label(master, text: str, *, size: int = 12, color: str | None = None, bold: bool = False, **kwargs):
    return ctk.CTkLabel(
        master,
        text=text,
        font=theme.font(ctk, size, "bold" if bold else "normal"),
        text_color=color or PALETTE["muted"],
        anchor="w",
        justify="left",
        **kwargs,
    )


def hint(master, text: str, *, color: str | None = None, **kwargs):
    return ctk.CTkLabel(
        master,
        text=text,
        font=theme.font(ctk, 11),
        text_color=color or PALETTE["dim"],
        anchor="w",
        justify="left",
        wraplength=560,
        **kwargs,
    )


def button(master, text: str, command, *, kind: str = "ghost", width: int = 96, **kwargs):
    palette = {
        "primary": (PALETTE["accent"], PALETTE["accent_hover"], "#FFFFFF"),
        "ghost": (PALETTE["surface_3"], PALETTE["border_strong"], PALETTE["text"]),
        "danger": (PALETTE["err_soft"], "#3A1B1E", PALETTE["err"]),
        "success": (PALETTE["ok_soft"], "#17392A", PALETTE["ok"]),
    }
    fg, hover, text_color = palette.get(kind, palette["ghost"])
    return ctk.CTkButton(
        master,
        text=text,
        command=command,
        width=width,
        height=34,
        corner_radius=9,
        fg_color=fg,
        hover_color=hover,
        text_color=text_color,
        font=theme.font(ctk, 12, "bold" if kind == "primary" else "normal"),
        border_width=0,
        **kwargs,
    )


def entry(master, *, placeholder: str = "", width: int = 220, show: str | None = None, **kwargs):
    return ctk.CTkEntry(
        master,
        placeholder_text=placeholder,
        width=width,
        height=34,
        corner_radius=9,
        fg_color=PALETTE["bg"],
        border_color=PALETTE["border"],
        text_color=PALETTE["text"],
        placeholder_text_color=PALETTE["dim"],
        font=theme.font(ctk, 12),
        show=show or "",
        **kwargs,
    )
