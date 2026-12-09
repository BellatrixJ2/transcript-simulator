"""TTS engine (Kokoro, runs locally/offline), transcript parsing and audio generation."""
from __future__ import annotations

import hashlib
import json
import re
import threading
from pathlib import Path

import numpy as np
import soundfile as sf

from paths import MODELS_DIR

MODEL_PATH = MODELS_DIR / "kokoro-v1.0.onnx"
VOICES_PATH = MODELS_DIR / "voices-v1.0.bin"
SAMPLE_RATE = 24000

DEFAULT_SPEAKER = "Speaker"
# Voices handed out to newly detected speakers, in order (best-rated first).
DEFAULT_VOICES = ["af_heart", "am_michael", "bf_emma", "am_fenrir", "af_bella", "bm_george"]
# Kokoro's highest-graded English voices.
RECOMMENDED = {"af_heart", "af_bella", "af_nicole", "am_fenrir", "am_michael", "am_puck",
               "bf_emma", "bm_george", "bm_fable"}
_KIND = {"af": "US kadın", "am": "US erkek", "bf": "UK kadın", "bm": "UK erkek"}
_KIND_ORDER = list(_KIND)

PREVIEW_TEXT = "Hi there. This is how I will sound in your test conversation."


# ---------------------------------------------------------------- voices

def voice_names() -> list[str]:
    """English voices in the voice pack, recommended ones first within each group."""
    with np.load(VOICES_PATH) as pack:
        names = [n for n in pack.files if n[:2] in _KIND]
    return sorted(names, key=lambda n: (_KIND_ORDER.index(n[:2]), n not in RECOMMENDED, n))


def voice_label(voice: str) -> str:
    star = " ★" if voice in RECOMMENDED else ""
    return f"{voice[3:].capitalize()} · {_KIND.get(voice[:2], voice[:2])}{star}"


# ---------------------------------------------------------------- parsing

_PAUSE_RE = re.compile(r"^\[\s*pause\s+(\d+(?:\.\d+)?)\s*s?\s*\]$", re.I)
_BRACKET_TS_RE = re.compile(r"^[\[(]\s*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\s*[\])]\s*[-–]?\s*")
_BARE_TS_RE = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\s+[-–]?\s*")
# "Doctor: text" / "Dr. Smith: text" / "Speaker 1:" / "Dr. Patel (Endocrinologist):" — the
# colon must be followed by whitespace or end of line, so "3:1" or "10:30" is not a label.
# A parenthesised role is dropped, so "Dr. Patel (Endocrinologist)" and "Dr. Patel" are one speaker.
_LABEL_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 .'_-]{0,29}?)\s*(?:\([^()]{0,40}\))?\s*:(?:\s+(.*))?$")
PARSER_VERSION = 2  # bump when parsing changes, so saved items get re-parsed
_ANNOTATION_RE = re.compile(r"\[[^\]]*\]")  # [inaudible], [crosstalk] ...


def _match_label(line: str):
    m = _LABEL_RE.match(line)
    if m and len(m.group(1).split()) <= 3:
        return m
    return None


def parse_transcript(text: str) -> list[dict]:
    """Split a transcript into segments.

    Returns a list of {"speaker", "text"} and {"pause": seconds} dicts. Lines without
    a speaker label continue the previous speaker; with no labels at all everything
    belongs to a single speaker.
    """
    segments: list[dict] = []
    canonical: dict[str, str] = {}
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _PAUSE_RE.match(line)
        if m:
            segments.append({"pause": min(float(m.group(1)), 120.0)})
            continue
        line = _BRACKET_TS_RE.sub("", line, count=1)
        label = _match_label(line)
        if not label:
            ts = _BARE_TS_RE.match(line)
            if ts and _match_label(line[ts.end():]):
                line = line[ts.end():]
                label = _match_label(line)
        if label:
            name = " ".join(label.group(1).split())
            current = canonical.setdefault(name.casefold(), name)
            body = label.group(2) or ""
        else:
            body = line
        body = " ".join(_ANNOTATION_RE.sub(" ", body).split())
        if not body or not re.search(r"[A-Za-z0-9]", body):
            continue
        if current is None:
            current = DEFAULT_SPEAKER
        segments.append({"speaker": current, "text": body})
    return segments


def speakers_in(segments: list[dict]) -> list[str]:
    seen: list[str] = []
    for s in segments:
        if "speaker" in s and s["speaker"] not in seen:
            seen.append(s["speaker"])
    return seen


# ---------------------------------------------------------------- item helpers

def audio_signature(item: dict) -> str:
    """Changes whenever the generated audio would differ (routing/gaps do not count)."""
    data = {"t": item["transcript"], "s": {k: v["voice"] for k, v in item["speakers"].items()},
            "v": round(float(item.get("speed", 1.0)), 2), "p": PARSER_VERSION}
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()


def needs_generation(item: dict, item_dir: Path) -> bool:
    if item.get("audio_sig") != audio_signature(item) or not item.get("segments"):
        return True
    return any(not (item_dir / f"{s['key']}.wav").exists() for s in item["segments"] if "text" in s)


def gap_after(item: dict, index: int) -> float:
    segs = item["segments"]
    if index + 1 >= len(segs):
        return 0.0
    cur, nxt = segs[index], segs[index + 1]
    if "text" not in cur or "text" not in nxt:
        return 0.0
    same = cur["speaker"] == nxt["speaker"]
    return float(item.get("line_gap", 0.35) if same else item.get("turn_gap", 0.8))


def total_duration(item: dict) -> float:
    total = 0.0
    for i, s in enumerate(item.get("segments") or []):
        total += s.get("pause", 0.0) + s.get("duration", 0.0) + gap_after(item, i)
    return total


# ---------------------------------------------------------------- engine

class Cancelled(Exception):
    pass


class Engine:
    def __init__(self):
        self._kokoro = None
        self._load_lock = threading.Lock()
        self._run_lock = threading.Lock()

    def load(self):
        with self._load_lock:
            if self._kokoro is None:
                if not MODEL_PATH.exists() or not VOICES_PATH.exists():
                    raise FileNotFoundError(
                        f"Model dosyaları bulunamadı: {MODEL_PATH.parent}\n"
                        "README.md'deki kurulum adımlarına bakın.")
                from kokoro_onnx import Kokoro
                self._kokoro = Kokoro(str(MODEL_PATH), str(VOICES_PATH))
        return self._kokoro

    def synth(self, text: str, voice: str, speed: float = 1.0) -> np.ndarray:
        kokoro = self.load()
        lang = "en-gb" if voice.startswith("b") else "en-us"
        with self._run_lock:
            try:
                audio, _ = kokoro.create(text, voice=voice, speed=float(speed), lang=lang)
            except ValueError:
                # Nothing pronounceable (e.g. only symbols): short silence instead.
                return np.zeros(int(0.3 * SAMPLE_RATE), dtype=np.float32)
        return np.asarray(audio, dtype=np.float32)

    def generate(self, item: dict, item_dir: Path, progress=None, cancel: threading.Event | None = None) -> dict:
        """Render every line of `item` to WAV files in `item_dir` and return the updated item.

        Lines whose text/voice/speed did not change reuse their existing file, so editing
        a transcript only re-renders the lines that were touched.
        """
        item = json.loads(json.dumps(item))  # work on a copy
        item_dir.mkdir(parents=True, exist_ok=True)
        segments = parse_transcript(item["transcript"])
        speed = round(float(item.get("speed", 1.0)), 2)
        lines = [s for s in segments if "text" in s]
        used = set()
        for n, seg in enumerate(lines, 1):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            voice = item["speakers"].get(seg["speaker"], {}).get("voice", DEFAULT_VOICES[0])
            key = hashlib.sha1(f"{voice}|{speed:.2f}|{seg['text']}".encode()).hexdigest()[:16]
            path = item_dir / f"{key}.wav"
            if path.exists():
                duration = sf.info(str(path)).duration
            else:
                audio = self.synth(seg["text"], voice, speed)
                tmp = item_dir / f"{key}.part"
                sf.write(str(tmp), audio, SAMPLE_RATE, subtype="PCM_16", format="WAV")
                tmp.replace(path)
                duration = len(audio) / SAMPLE_RATE
            seg["key"] = key
            seg["duration"] = round(duration, 3)
            used.add(path.name)
            if progress:
                progress(n, len(lines))
        for f in item_dir.iterdir():
            if f.name not in used:
                f.unlink(missing_ok=True)
        item["segments"] = segments
        item["audio_sig"] = audio_signature(item)
        return item
