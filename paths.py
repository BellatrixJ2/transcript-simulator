"""Where things live, both when running from source and as an installed (frozen) app."""
from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
# Folder that holds the program itself (read-only once installed).
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
# Files bundled with the program (assets/); PyInstaller unpacks them under _MEIPASS.
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
ASSETS_DIR = RESOURCE_DIR / "assets"
SAMPLES_DIR = RESOURCE_DIR / "samples"
# Per-user, writable: transcripts, audio, settings and the downloaded TTS model.
USER_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "TranscriptSimulator"
MODELS_DIR = USER_DIR / "models"
DATA_DIR = USER_DIR / "data"
# Script that downloads and installs VB-Audio Virtual Cable.
VBCABLE_SCRIPT = APP_DIR / ("tools" if FROZEN else "installer") / "install_vbcable.ps1"
