"""Downloads the Kokoro TTS model on first run (kept out of the installer and updates)."""
from __future__ import annotations

import hashlib
import threading
import urllib.request
from pathlib import Path

from paths import MODELS_DIR

_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
MODEL_FILES = [
    # (file name, size in bytes, sha256)
    ("kokoro-v1.0.onnx", 325532387, "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
    ("voices-v1.0.bin", 28214398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
]
USER_AGENT = "TranscriptSimulator"


class DownloadCancelled(Exception):
    pass


def missing() -> list[tuple[str, int, str]]:
    return [f for f in MODEL_FILES
            if not (MODELS_DIR / f[0]).exists() or (MODELS_DIR / f[0]).stat().st_size != f[1]]


def download_file(url: str, dest: Path, sha256: str | None, progress=None,
                  cancel: threading.Event | None = None) -> None:
    """Stream `url` to `dest` (via a .part file), checking the SHA-256 when given."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp, open(tmp, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while chunk := resp.read(1 << 20):
                if cancel is not None and cancel.is_set():
                    raise DownloadCancelled()
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if sha256 and digest.hexdigest().lower() != sha256.lower():
            raise IOError(f"{dest.name}: indirilen dosya doğrulanamadı (SHA-256 uyuşmuyor).")
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)


def download_missing(progress=None, cancel: threading.Event | None = None) -> None:
    """progress(done_bytes, total_bytes) across all missing files."""
    todo = missing()
    total = sum(size for _, size, _ in todo)
    base = 0
    for name, size, sha in todo:
        download_file(f"{_BASE}/{name}", MODELS_DIR / name, sha,
                      progress=(lambda d, _t, b=base: progress(b + d, total)) if progress else None,
                      cancel=cancel)
        base += size
