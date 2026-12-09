"""Builds assets/noise_babble.wav: crowd chatter made of 8 overlapping Kokoro voices with a
little room reverb. Run once (needs the TTS model): .venv\\Scripts\\python.exe tools\\make_babble.py"""
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import engine  # noqa: E402

SECONDS = 20
VOICES = ["af_heart", "am_michael", "bf_emma", "am_fenrir", "af_bella", "bm_george", "af_nicole", "am_puck"]
LINES = [
    "Did you see the game last night? It went into overtime.",
    "I think the parking lot was completely full this morning.",
    "She said she would call back after lunch, but I have not heard anything.",
    "We are thinking about going to the lake this weekend if the weather holds.",
    "Can you believe how expensive everything has gotten lately?",
    "My daughter just started a new school and she loves it.",
    "I have been waiting here for almost forty minutes now.",
    "They are renovating the kitchen, so the whole house is a mess.",
    "Do you know if the cafeteria is still open?",
    "He told me the train was delayed again because of the snow.",
    "I need to pick up some groceries on the way home.",
    "Honestly, I prefer the old version of the app.",
    "We should get coffee sometime next week.",
    "The traffic on the highway was terrible today.",
    "I forgot my charger at home, can I borrow yours?",
    "They finally fixed the elevator on the second floor.",
]


def main():
    sr = engine.SAMPLE_RATE
    rng = np.random.default_rng(7)
    eng = engine.Engine()
    n = SECONDS * sr
    mix = np.zeros(n + sr * 2, dtype=np.float32)
    for v, voice in enumerate(VOICES):
        track = [np.zeros(int(rng.uniform(0, 2.5) * sr), dtype=np.float32)]
        length = len(track[0])
        while length < n:
            line = LINES[rng.integers(len(LINES))]
            audio = eng.synth(line, voice, speed=float(rng.uniform(0.95, 1.1)))
            gap = np.zeros(int(rng.uniform(0.3, 1.5) * sr), dtype=np.float32)
            track += [audio, gap]
            length += len(audio) + len(gap)
            print(f"  {voice}: {length / sr:.1f}s", flush=True)
        track = np.concatenate(track)[: n + sr * 2]
        level = rng.uniform(0.5, 1.0)  # some people are nearer than others
        mix[: len(track)] += track * level
    # Small-room reverb: exponentially decaying noise impulse response (~0.35 s).
    ir_len = int(0.35 * sr)
    ir = rng.normal(size=ir_len).astype(np.float32) * np.exp(-np.arange(ir_len) / (0.08 * sr))
    ir[0] = 1.0
    size = len(mix) + ir_len
    wet = np.fft.irfft(np.fft.rfft(mix, size) * np.fft.rfft(ir / np.abs(ir).sum() * 4, size), size)[: len(mix)]
    out = 0.6 * mix + 0.4 * wet
    out = out[sr: sr + n]  # drop the ramp-up so the bed starts already busy
    out = out / np.max(np.abs(out)) * 0.9
    dest = ROOT / "assets" / "noise_babble.wav"
    dest.parent.mkdir(exist_ok=True)
    sf.write(str(dest), out.astype(np.float32), sr, subtype="PCM_16")
    print("wrote", dest, f"{dest.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
