"""TTS engine (Kokoro, runs locally/offline), transcript parsing and audio generation."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from pathlib import Path

import numpy as np
import soundfile as sf

from i18n import t
from paths import MODELS_DIR

log = logging.getLogger("ts")

MODEL_PATH = MODELS_DIR / "kokoro-v1.0.onnx"
VOICES_PATH = MODELS_DIR / "voices-v1.0.bin"
SAMPLE_RATE = 24000

DEFAULT_SPEAKER = "Speaker"
# Voices handed out to newly detected speakers, in order (best-rated first).
DEFAULT_VOICES = ["af_heart", "am_michael", "bf_emma", "am_fenrir", "af_bella", "bm_george"]
# Kokoro's highest-graded English voices.
RECOMMENDED = {"af_heart", "af_bella", "af_nicole", "am_fenrir", "am_michael", "am_puck",
               "bf_emma", "bm_george", "bm_fable"}
_KIND_ORDER = ["af", "am", "bf", "bm"]

PREVIEW_TEXT = "Hi there. This is how I will sound in your test conversation."


# ---------------------------------------------------------------- voices

def voice_names() -> list[str]:
    """English voices in the voice pack, recommended ones first within each group."""
    with np.load(VOICES_PATH) as pack:
        names = [n for n in pack.files if n[:2] in _KIND_ORDER]
    return sorted(names, key=lambda n: (_KIND_ORDER.index(n[:2]), n not in RECOMMENDED, n))


def voice_label(voice: str) -> str:
    star = " ★" if voice in RECOMMENDED else ""
    kind = t(f"voice.{voice[:2]}") if voice[:2] in _KIND_ORDER else voice[:2]
    return f"{voice[3:].capitalize()} · {kind}{star}"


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


# ---------------------------------------------------------------- espeak-ng paths
# espeak-ng (the phonemizer inside Kokoro) opens its data with narrow C file APIs. Given a path with
# non-ASCII characters — e.g. an install under C:\Users\Erdem Şen\AppData\... — it can't find its data
# and calls exit(), killing the whole app with no error. So it is always handed an ASCII-only path.

# An 8.3 short path doesn't help: phonemizer resolves the path, which turns it back into the long one.

def _ascii_copy(data_dir: Path) -> Path:
    """Copy espeak-ng-data (~18 MB) once to an ASCII-only, machine-wide folder and return it."""
    import shutil
    files = sorted(p for p in data_dir.rglob("*") if p.is_file())
    fingerprint = hashlib.sha1("|".join(f"{p.relative_to(data_dir)}:{p.stat().st_size}" for p in files)
                               .encode("utf-8")).hexdigest()[:10]  # new espeak data -> new copy
    candidates = [os.environ.get("PROGRAMDATA") or "", r"C:\ProgramData", os.environ.get("PUBLIC") or "", r"C:\Users\Public"]
    last_error = None
    for base in candidates:
        if not base or not base.isascii():
            continue
        target = Path(base) / "TranscriptSimulator" / f"espeak-ng-data-{fingerprint}"
        if (target / ".complete").exists():
            return target
        try:
            tmp = target.with_name(target.name + ".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            shutil.copytree(data_dir, tmp)
            shutil.rmtree(target, ignore_errors=True)
            tmp.rename(target)
            (target / ".complete").write_text("ok", encoding="ascii")
            return target
        except OSError as e:
            last_error = e
            log.warning("could not copy espeak-ng data to %s: %s", base, e)
    raise OSError(f"No ASCII-only folder available for the speech engine's data: {last_error}")


def espeak_config():
    """EspeakConfig whose data path espeak-ng can always open (see the note above)."""
    import espeakng_loader
    from kokoro_onnx import EspeakConfig
    lib, data = espeakng_loader.get_library_path(), Path(espeakng_loader.get_data_path())
    data_path = str(data)
    if not data_path.isascii():
        data_path = str(_ascii_copy(data))
        log.info("espeak-ng data at %s (install path is not ASCII: %s)", data_path, data)
    # The DLL path may stay as is: it is loaded with LoadLibraryW, which handles any characters.
    return EspeakConfig(lib_path=str(lib), data_path=data_path)


class Engine:
    def __init__(self):
        self._kokoro = None
        self._load_lock = threading.Lock()
        self._run_lock = threading.Lock()

    def load(self):
        with self._load_lock:
            if self._kokoro is None:
                if not MODEL_PATH.exists() or not VOICES_PATH.exists():
                    raise FileNotFoundError(t("model.missing", path=MODEL_PATH.parent))
                from kokoro_onnx import Kokoro
                self._kokoro = Kokoro(str(MODEL_PATH), str(VOICES_PATH), espeak_config=espeak_config())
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
