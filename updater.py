"""Checks GitHub Releases for a newer version and installs it."""
from __future__ import annotations

import ctypes
import json
import re
import tempfile
import threading
import urllib.request
from pathlib import Path

from models import USER_AGENT, download_file
from version import GITHUB_REPO, __version__

RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"
_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


def parse_version(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text)[:3]
    return tuple(int(n) for n in nums) + (0,) * (3 - len(nums))


def _get(url: str, accept: str = "application/vnd.github+json") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read()


def check_latest() -> dict | None:
    """Info about the latest release if it is newer than this build, else None."""
    release = json.loads(_get(_API))
    latest = release.get("tag_name", "")
    if parse_version(latest) <= parse_version(__version__):
        return None
    assets = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
    setup = next((n for n in assets if n.lower().endswith(".exe") and "setup" in n.lower()), None)
    if not setup:
        raise RuntimeError(f"{latest} sürümünde kurulum dosyası bulunamadı.")
    return {
        "version": latest.lstrip("v"),
        "notes": (release.get("body") or "").strip(),
        "name": setup,
        "url": assets[setup],
        "sha256_url": assets.get(setup + ".sha256"),
        "page": release.get("html_url", RELEASES_PAGE),
    }


def download(info: dict, progress=None, cancel: threading.Event | None = None) -> Path:
    sha = None
    if info.get("sha256_url"):
        sha = _get(info["sha256_url"], accept="application/octet-stream").decode().split()[0]
    dest = Path(tempfile.gettempdir()) / "TranscriptSimulator-update" / info["name"]
    download_file(info["url"], dest, sha, progress=progress, cancel=cancel)
    return dest


def launch_installer(path: Path) -> None:
    """Run the installer silently; it replaces the app files and restarts the app."""
    params = "/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS"
    rc = ctypes.windll.shell32.ShellExecuteW(None, "open", str(path), params, None, 1)
    if rc <= 32:
        raise OSError(f"Kurulum başlatılamadı (kod {rc}).")
