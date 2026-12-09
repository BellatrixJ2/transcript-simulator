"""Diagnostics for the installed (windowed) app, which has no console: everything that would
otherwise vanish goes to %LOCALAPPDATA%\\TranscriptSimulator\\logs.

- app.log:   start-up info, tour steps, every Python / Tk-callback / thread exception
- crash.log: faulthandler dump of all threads on a fatal error (segfault, abort, Tcl panic, ...)
"""
from __future__ import annotations

import faulthandler
import logging
import platform
import sys
import threading
import time

from paths import USER_DIR

LOG_DIR = USER_DIR / "logs"
log = logging.getLogger("ts")
_fault_file = None


def start(version: str) -> None:
    global _fault_file
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        app_log = LOG_DIR / "app.log"
        if app_log.exists() and app_log.stat().st_size > 1_000_000:
            app_log.replace(LOG_DIR / "app.old.log")
        handler = logging.FileHandler(app_log, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s [%(threadName)s] %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)

        crash_log = LOG_DIR / "crash.log"
        if crash_log.exists() and crash_log.stat().st_size > 1_000_000:
            crash_log.replace(LOG_DIR / "crash.old.log")
        _fault_file = open(crash_log, "a", encoding="utf-8")
        _fault_file.write(f"\n=== session {time.strftime('%Y-%m-%d %H:%M:%S')} v{version}\n")
        _fault_file.flush()
        faulthandler.enable(_fault_file, all_threads=True)
    except Exception:
        return  # diagnostics must never stop the app from starting

    sys.excepthook = lambda t, v, tb: log.error("uncaught exception", exc_info=(t, v, tb))
    threading.excepthook = lambda a: log.error("exception in thread %s", getattr(a.thread, "name", "?"),
                                               exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    log.info("start v%s | %s | %s | python %s | frozen=%s", version, platform.platform(),
             platform.version(), platform.python_version(), getattr(sys, "frozen", False))


def watch_tk(root) -> None:
    """Tk swallows callback exceptions (and the windowed app has no stderr): log them instead."""
    root.report_callback_exception = lambda e, v, tb: log.error("exception in Tk callback", exc_info=(e, v, tb))
