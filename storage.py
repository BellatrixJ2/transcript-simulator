"""Keeps the last few transcripts (and their audio) plus app settings on disk."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from paths import DATA_DIR

AUDIO_DIR = DATA_DIR / "audio"
HISTORY_PATH = DATA_DIR / "history.json"
SETTINGS_PATH = DATA_DIR / "settings.json"
MAX_ITEMS = 50


def _read(path: Path, default):
    try:
        # utf-8-sig: also accept files saved with a BOM (e.g. edited by hand in PowerShell / Notepad)
        return json.loads(path.read_text("utf-8-sig"))
    except (FileNotFoundError, ValueError):
        return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)


class Store:
    def __init__(self):
        self.items: list[dict] = _read(HISTORY_PATH, [])
        self.settings: dict = _read(SETTINGS_PATH, {})

    def get(self, item_id: str) -> dict | None:
        return next((i for i in self.items if i["id"] == item_id), None)

    @staticmethod
    def item_dir(item_id: str) -> Path:
        return AUDIO_DIR / item_id

    def save_item(self, item: dict, bump: bool = True) -> list[dict]:
        """Insert or replace `item`; returns the items pruned to stay within MAX_ITEMS."""
        if bump or "updated" not in item:
            item["updated"] = time.time()
        self.items = [i for i in self.items if i["id"] != item["id"]] + [item]
        self.items.sort(key=lambda i: i["updated"], reverse=True)
        removed = self.items[MAX_ITEMS:]
        self.items = self.items[:MAX_ITEMS]
        for r in removed:
            shutil.rmtree(self.item_dir(r["id"]), ignore_errors=True)
        _write(HISTORY_PATH, self.items)
        return removed

    def delete(self, item_id: str) -> None:
        self.items = [i for i in self.items if i["id"] != item_id]
        shutil.rmtree(self.item_dir(item_id), ignore_errors=True)
        _write(HISTORY_PATH, self.items)

    def save_settings(self) -> None:
        _write(SETTINGS_PATH, self.settings)
