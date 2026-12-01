"""Headless stand-ins for ``tkinter`` and ``customtkinter``.

The desktop app is a Windows deliverable and this runner has no Tk libraries or
display, so the GUI is exercised against recording stubs: every widget call is
executed and remembered, which catches broken wiring, bad attribute names in our
own code and crashes during construction.  It cannot catch a CustomTkinter API
mismatch - that is covered separately by ``tests/test_gui_api.py`` (signature
inspection) and by the Windows CI self test.
"""

from __future__ import annotations

import sys
import types
from typing import Any


class FakeVar:
    def __init__(self, value: Any = "") -> None:
        self._value = value
        self._callbacks: list[Any] = []

    def get(self) -> Any:
        return self._value

    def set(self, value: Any) -> None:
        self._value = value
        for cb in list(self._callbacks):
            cb("", "", "")

    def trace_add(self, _mode: str, callback) -> None:
        self._callbacks.append(callback)


class FakeWidget:
    def __init__(self, master=None, **kwargs) -> None:
        self.master = master
        self.kwargs = dict(kwargs)
        self.children: list[Any] = []
        self.gridded = True
        self.placed = False
        self.state = kwargs.get("state", "normal")
        self.text = kwargs.get("text", "")
        self._commands: list[Any] = []
        self._binds: list[Any] = []
        if master is not None and hasattr(master, "children"):
            master.children.append(self)

    # geometry ---------------------------------------------------------
    def grid(self, *a, **k):
        self.gridded = True
        return self

    def grid_remove(self):
        self.gridded = False
        return self

    def grid_forget(self):
        self.gridded = False

    def pack(self, *a, **k):
        return self

    def place(self, *a, **k):
        self.placed = True
        return self

    def grid_columnconfigure(self, *a, **k):
        return None

    def grid_rowconfigure(self, *a, **k):
        return None

    # configuration ----------------------------------------------------
    def configure(self, *a, **k):
        if a and isinstance(a[0], dict):
            k = {**a[0], **k}
        if "text" in k:
            self.text = k["text"]
        if "state" in k:
            self.state = k["state"]
        self.kwargs.update(k)
        return None

    config = configure

    def cget(self, key):
        return self.kwargs.get(key, "")

    def bind(self, sequence=None, command=None, add=True):
        self._binds.append((sequence, command))
        return "bind-id"

    def unbind(self, sequence=None, funcid=None):
        return None

    def after(self, ms, func=None, *args):
        return "after-id"

    def after_cancel(self, job):
        return None

    def winfo_children(self):
        return list(self.children)

    def winfo_exists(self):
        return True

    def winfo_ismapped(self):
        return self.gridded

    def destroy(self):
        self.gridded = False

    def update_idletasks(self):
        return None

    def update(self):
        return None

    def focus(self):
        return None

    def focus_set(self):
        return None

    def see(self, index):
        return None

    def insert(self, index, text, tags=None):
        return None

    def delete(self, index1, index2=None):
        return None

    def index(self, index):
        return "1.0"

    def tag_config(self, tag, **kwargs):
        return None

    tag_configure = tag_config

    def clipboard_clear(self):
        return None

    def clipboard_append(self, text):
        return None


class FakeText(FakeWidget):
    def __init__(self, master=None, **kwargs) -> None:
        super().__init__(master, **kwargs)
        self.content = ""
        self.tags: dict[str, tuple] = {}

    def insert(self, index, text, tags=None):
        self.content += text if index in ("end", "insert") else text
        return None

    def delete(self, index1, index2=None):
        self.content = ""

    def index(self, index):
        return f"{max(1, self.content.count(chr(10)) + 1)}.0"

    def tag_config(self, tag, **kwargs):
        self.tags[tag] = tuple(sorted(kwargs.items()))


class FakeCanvas(FakeWidget):
    def create_oval(self, *a, **k):
        return 1

    def create_rectangle(self, *a, **k):
        return 2

    def itemconfigure(self, *a, **k):
        return None

    def configure(self, *a, **k):
        self.kwargs.update(k)
        return None

    config = configure


class FakeTk(FakeWidget):
    def __init__(self, *a, **k) -> None:
        super().__init__(None, **k)
        self.geometry_value = "1040x800"
        self.protocols: dict[str, Any] = {}
        self.bound: list[tuple] = []

    def title(self, value=None):
        self.title_value = value

    def geometry(self, value=None):
        if value is not None:
            self.geometry_value = value
        return self.geometry_value

    def minsize(self, *a):
        return None

    def protocol(self, name, func=None):
        self.protocols[name] = func

    def iconbitmap(self, path=None):
        return None

    def mainloop(self, *a):
        return None

    def withdraw(self):
        return None

    def deiconify(self):
        return None

    def destroy(self):
        self.destroyed = True

    destroyed = False


def install() -> None:
    """Install stub modules into ``sys.modules`` (idempotent)."""
    if getattr(sys.modules.get("customtkinter", None), "__stub__", False):
        return

    tk = types.ModuleType("tkinter")
    tk.Tk = FakeTk
    tk.Canvas = FakeCanvas
    tk.Text = FakeText
    tk.Frame = FakeWidget
    tk.Variable = FakeVar
    tk.StringVar = FakeVar
    tk.IntVar = FakeVar
    tk.DoubleVar = FakeVar
    tk.BooleanVar = FakeVar
    tk.END = "end"
    tk.NORMAL = "normal"
    tk.DISABLED = "disabled"
    tk.LEFT = "left"
    tk.RIGHT = "right"
    tk.TOP = "top"
    tk.BOTTOM = "bottom"
    tk.W = "w"
    tk.E = "e"
    tk.N = "n"
    tk.S = "s"

    filedialog = types.ModuleType("tkinter.filedialog")
    filedialog.askopenfilename = lambda **k: ""
    filedialog.asksaveasfilename = lambda **k: ""
    filedialog.askdirectory = lambda **k: ""
    messagebox = types.ModuleType("tkinter.messagebox")
    messagebox.showinfo = lambda *a, **k: "ok"
    messagebox.showwarning = lambda *a, **k: "ok"
    messagebox.showerror = lambda *a, **k: "ok"
    messagebox.askyesno = lambda *a, **k: True
    messagebox.askokcancel = lambda *a, **k: True
    tk.filedialog = filedialog
    tk.messagebox = messagebox
    tk.constants = types.ModuleType("tkinter.constants")
    for name in ("END", "NORMAL", "DISABLED", "LEFT", "RIGHT", "TOP", "BOTTOM", "W", "E", "N", "S"):
        setattr(tk.constants, name, getattr(tk, name))

    ctk = types.ModuleType("customtkinter")
    ctk.__stub__ = True

    class CtkFont(FakeWidget):
        def __init__(self, family="", size=13, weight="normal", slant="roman", underline=False, overstrike=False):
            super().__init__(None)
            self.kwargs = {"family": family, "size": size, "weight": weight}

        def remove_size_configure_callback(self, *a):
            return None

        def add_size_configure_callback(self, *a):
            return None

    class CtkTextbox(FakeWidget):
        def __init__(self, master=None, **kwargs):
            super().__init__(master, **kwargs)
            self._textbox = FakeText(master=None)
            self._textbox.content = ""
            self._state = kwargs.get("state", "normal")

        def insert(self, index, text, tags=None):
            if self._state == "normal":
                self._textbox.insert(index, text, tags)

        def delete(self, index1, index2=None):
            self._textbox.content = ""

        def get(self, index1="1.0", index2="end"):
            return self._textbox.content

        def see(self, index):
            return None

        def index(self, index):
            return self._textbox.index(index)

        def configure(self, *a, **k):
            if a and isinstance(a[0], dict):
                k = {**a[0], **k}
            if "state" in k:
                self._state = k["state"]
            self.kwargs.update(k)
            return None

        config = configure

    class CtkTabview(FakeWidget):
        def __init__(self, master=None, **kwargs):
            super().__init__(master, **kwargs)
            self._tabs: dict[str, FakeWidget] = {}
            self._current = ""

        def add(self, name):
            frame = FakeWidget(self)
            self._tabs[name] = frame
            self._current = self._current or name
            return frame

        def tab(self, name):
            return self._tabs[name]

        def set(self, name):
            self._current = name

        def get(self):
            return self._current

    class CtkSegmentedButton(FakeWidget):
        def __init__(self, master=None, **kwargs):
            super().__init__(master, **kwargs)
            self.values = list(kwargs.get("values") or [])
            self._value = self.values[0] if self.values else ""
            self.command = kwargs.get("command")

        def set(self, value):
            self._value = value

        def get(self):
            return self._value

    class CtkScrollableFrame(FakeWidget):
        pass

    def _factory(name, base=FakeWidget):
        return type(name, (base,), {})

    for name in (
        "CTkFrame",
        "CTkLabel",
        "CTkButton",
        "CTkEntry",
        "CTkSwitch",
        "CTkCheckBox",
        "CTkOptionMenu",
        "CTkProgressBar",
        "CTkSlider",
        "CTkScrollbar",
        "CTkCanvas",
        "CTkToplevel",
        "CTkComboBox",
        "CTkRadioButton",
    ):
        setattr(ctk, name, _factory(name))
    ctk.CTk = FakeTk
    ctk.CTkFont = CtkFont
    ctk.CTkTextbox = CtkTextbox
    ctk.CTkTabview = CtkTabview
    ctk.CTkSegmentedButton = CtkSegmentedButton
    ctk.CTkScrollableFrame = CtkScrollableFrame
    ctk.set_appearance_mode = lambda mode: None
    ctk.set_default_color_theme = lambda theme: None
    ctk.get_appearance_mode = lambda: "dark"
    # customtkinter re-exports the tkinter variables and constants
    for name in ("Variable", "StringVar", "IntVar", "DoubleVar", "BooleanVar"):
        setattr(ctk, name, getattr(tk, name))
    for name in ("END", "NORMAL", "DISABLED", "LEFT", "RIGHT", "TOP", "BOTTOM", "W", "E", "N", "S"):
        setattr(ctk, name, getattr(tk, name))
    ctk.__version__ = "stub"
    ctk.filedialog = filedialog

    sys.modules["tkinter"] = tk
    sys.modules["tkinter.filedialog"] = filedialog
    sys.modules["tkinter.messagebox"] = messagebox
    sys.modules["tkinter.constants"] = tk.constants
    sys.modules["customtkinter"] = ctk


def uninstall() -> None:
    for name in ("tkinter", "tkinter.filedialog", "tkinter.messagebox", "tkinter.constants", "customtkinter"):
        sys.modules.pop(name, None)
