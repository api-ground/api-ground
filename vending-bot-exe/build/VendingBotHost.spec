# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for VendingBotHost.exe (single file, windowed).

The bot is *not* imported by the GUI process, so PyInstaller cannot discover the
runtime modules by analysing ``app.py``.  They are pulled in as hidden imports
(which makes PyInstaller analyse them fully, including their stdlib and
third-party imports) and their data files are bundled next to them:

    _MEIPASS/
        bot.pyc, config.pyc, web_panel.pyc, db/, services/, ui/, utils/
        db/schema_server.sql      <- read by db/server_repo.py
        web/                      <- served by web_panel.py
        assets/icon.ico

Build:  pyinstaller build/VendingBotHost.spec --noconfirm --clean
"""

import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))
RUNTIME = os.path.join(ROOT, "runtime")

RUNTIME_MODULES = [
    "bot",
    "config",
    "web_panel",
    "cogs",
    "cogs.core",
    "db",
    "db.cache",
    "db.server_repo",
    "db.sqlite",
    "db.web_repo",
    "services",
    "services.crypto_charge",
    "services.http",
    "services.notify",
    "services.nowpayments",
    "services.vending_service",
    "ui",
    "ui.admin_modals",
    "ui.admin_views",
    "ui.embeds",
    "ui.modals",
    "ui.v2_layouts",
    "ui.views",
    "utils",
    "utils.paths",
]

hiddenimports = list(RUNTIME_MODULES)
hiddenimports += [
    "discord",
    "discord.ext.commands",
    "discord.ext.tasks",
    "discord.app_commands",
    "aiohttp",
    "aiohttp.web",
    "aiosqlite",
    "dotenv",
    "packaging",
    "packaging.version",
    "sqlite3",
]
hiddenimports += collect_submodules("discord")

datas = [
    (os.path.join(RUNTIME, "web"), "web"),
    (os.path.join(RUNTIME, "db", "schema_server.sql"), "db"),
    (os.path.join(ROOT, "assets"), "assets"),
]
datas += collect_data_files("customtkinter")

a = Analysis(
    [os.path.join(ROOT, "app.py")],
    pathex=[ROOT, RUNTIME],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "tkinter.test",
        "test",
        "unittest",
        "pydoc_data",
        "pip",
        "setuptools",
        "numpy",
        "pandas",
        "matplotlib",
        "PySide6",
        "PyQt5",
        "PyQt6",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="VendingBotHost",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(ROOT, "assets", "icon.ico"),
)
