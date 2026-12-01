"""Host layer for the Vending Bot desktop app.

The ``host`` package owns everything that is not the Discord bot itself:

* :mod:`host.paths`     – where files live (frozen bundle vs. source checkout)
* :mod:`host.settings`  – persisted host configuration (``host.json``)
* :mod:`host.secrets_store` – token at-rest protection (DPAPI on Windows)
* :mod:`host.logs`      – the log bus shared by the worker process and the GUI
* :mod:`host.worker`    – the child process that actually runs the bot
* :mod:`host.process`   – start / stop / restart / auto-restart supervision
* :mod:`host.tokencheck`– Discord token and guild validation
* :mod:`host.backup`    – data directory ZIP backup and restore
* :mod:`host.gui`       – the CustomTkinter desktop interface
"""

from __future__ import annotations

APP_NAME = "VendingBotHost"
APP_TITLE = "자판기 봇 호스트"
APP_VERSION = "1.0.0"

__all__ = ["APP_NAME", "APP_TITLE", "APP_VERSION"]
