"""Background noise beds mixed under a speaker's lines during playback.

Every bed is a seamless loop normalised to RMS 1.0; the mix level is set as a
signal-to-noise ratio relative to that speaker's speech level.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

from engine import SAMPLE_RATE
from i18n import t
from paths import ASSETS_DIR

NOISE_TYPES = ["babble", "hvac", "pink", "white", "custom"]
SNR_LEVELS = [20, 10, 5, 0]  # dB; lower = louder noise
DEFAULT_NOISE = {"type": "babble", "snr": 10, "file": ""}
BABBLE_FILE = ASSETS_DIR / "noise_babble.wav"
FADE_SECONDS = 0.08
_LOOP_SECONDS = 20

_cache: dict[tuple, np.ndarray] = {}


def type_label(kind: str) -> str:
    return t(f"noise.{kind}")


def level_label(snr: int) -> str:
    return t(f"noise.level.{snr}")


def _normalise(x: np.ndarray) -> np.ndarray:
    x = x - x.mean()
    rms = float(np.sqrt(np.mean(x ** 2))) or 1.0
    return (x / rms).astype(np.float32)


def _shaped(exponent: float, seed: int, lowpass_hz: float | None = None) -> np.ndarray:
    """Noise with a 1/f**exponent power spectrum. Built in the frequency domain, so it loops seamlessly."""
    n = _LOOP_SECONDS * SAMPLE_RATE
    rng = np.random.default_rng(seed)
    spec = rng.normal(size=n // 2 + 1) + 1j * rng.normal(size=n // 2 + 1)
    f = np.fft.rfftfreq(n, 1 / SAMPLE_RATE)
    f[0] = f[1]
    spec *= f ** (-exponent / 2)
    spec[f < 30] = 0  # no sub-audible rumble
    if lowpass_hz:
        spec *= 1 / np.sqrt(1 + (f / lowpass_hz) ** 4)
    return np.fft.irfft(spec, n)


def _make_loop(x: np.ndarray, fade: float = 0.5) -> np.ndarray:
    """Cross-fade the tail into the head so a recording loops without a click."""
    k = int(fade * SAMPLE_RATE)
    if len(x) < 4 * k:
        return x
    ramp = np.linspace(0, 1, k, dtype=np.float32)
    head = x[:k] * ramp + x[-k:] * (1 - ramp)
    return np.concatenate([head, x[k:-k]])


def _read_mono(path: Path) -> np.ndarray:
    audio, sr = sf.read(str(path), dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    if sr != SAMPLE_RATE:
        n = int(len(audio) * SAMPLE_RATE / sr)
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def load(kind: str, custom_file: str = "") -> np.ndarray:
    key = (kind, custom_file)
    if key in _cache:
        return _cache[key]
    if kind == "white":
        bed = _shaped(0.0, 1, lowpass_hz=9000)
    elif kind == "pink":
        bed = _shaped(1.0, 2)
    elif kind == "hvac":
        # Fan / air conditioning: broadband rumble rolled off above ~900 Hz, plus a faint motor hum.
        bed = _normalise(_shaped(1.4, 3, lowpass_hz=900))
        tt = np.arange(len(bed)) / SAMPLE_RATE
        bed = bed + 0.25 * np.sin(2 * np.pi * 100 * tt) + 0.1 * np.sin(2 * np.pi * 200 * tt)
    elif kind == "babble":
        bed = _make_loop(_read_mono(BABBLE_FILE))
    elif kind == "custom":
        path = Path(custom_file)
        if not custom_file or not path.exists():
            raise FileNotFoundError(t("noise.missing_file", path=custom_file or "-"))
        bed = _make_loop(_read_mono(path))
    else:
        raise ValueError(kind)
    _cache[key] = _normalise(bed)
    return _cache[key]


def speech_rms(audio: np.ndarray) -> float:
    """RMS of the voiced part (ignores the quiet gaps inside a line)."""
    voiced = audio[np.abs(audio) > 0.02]
    if voiced.size == 0:
        voiced = audio
    return float(np.sqrt(np.mean(voiced ** 2))) if voiced.size else 0.05


def gain_for(speech_level: float, snr_db: float) -> float:
    return speech_level / (10 ** (snr_db / 20))


class NoiseSource:
    """Hands out consecutive chunks of a looping bed, so noise continues where it left off."""

    def __init__(self, bed: np.ndarray):
        self.bed = bed
        self.pos = 0

    def take(self, n: int) -> np.ndarray:
        out = np.empty(n, dtype=np.float32)
        filled = 0
        while filled < n:
            k = min(n - filled, len(self.bed) - self.pos)
            out[filled:filled + k] = self.bed[self.pos:self.pos + k]
            filled += k
            self.pos = (self.pos + k) % len(self.bed)
        return out


def fade(x: np.ndarray, fade_in: bool, fade_out: bool) -> np.ndarray:
    k = min(int(FADE_SECONDS * SAMPLE_RATE), len(x) // 2)
    if k:
        ramp = np.linspace(0, 1, k, dtype=np.float32)
        if fade_in:
            x[:k] *= ramp
        if fade_out:
            x[-k:] *= ramp[::-1]
    return x


def preview(kind: str, snr: int, custom_file: str = "", seconds: float = 4.0) -> np.ndarray:
    """A few seconds of the bed at the level it would have under typical Kokoro speech."""
    src = NoiseSource(load(kind, custom_file))
    x = src.take(int(seconds * SAMPLE_RATE)) * gain_for(0.12, snr)
    return np.clip(fade(x, True, True), -1, 1)
