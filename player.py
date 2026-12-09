"""Plays generated segments to audio devices: 'mic' lines to the virtual cable,
'speaker' lines to the speakers, optionally everything to a monitor device."""
from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

from engine import SAMPLE_RATE, gap_after


class com_thread:
    """WASAPI streams opened from a worker thread need COM initialised in that thread."""

    def __enter__(self):
        try:
            import ctypes
            self._ok = ctypes.windll.ole32.CoInitializeEx(None, 0) in (0, 1)  # S_OK / S_FALSE
        except Exception:
            self._ok = False
        return self

    def __exit__(self, *_):
        if self._ok:
            import ctypes
            ctypes.windll.ole32.CoUninitialize()


def _wasapi_index():
    return next((i for i, h in enumerate(sd.query_hostapis()) if "WASAPI" in h["name"]), None)


def reinit_devices() -> None:
    """Re-scan devices (e.g. after installing VB-Cable) without restarting the app."""
    sd._terminate()
    sd._initialize()


def output_devices() -> tuple[list[tuple[int, str]], int | None]:
    """(index, name) of output devices — WASAPI only, which has full, unique names."""
    api = _wasapi_index()
    devices = [(i, d["name"]) for i, d in enumerate(sd.query_devices())
               if d["max_output_channels"] > 0 and (api is None or d["hostapi"] == api)]
    if api is not None:
        default = sd.query_hostapis(api)["default_output_device"]
    else:
        default = sd.default.device[1]
    return devices, (default if default is not None and default >= 0 else None)


def _stream_kwargs(device: int) -> dict:
    kwargs = dict(device=device, samplerate=SAMPLE_RATE, channels=1, dtype="float32")
    if sd.query_devices(device)["hostapi"] == _wasapi_index():
        # Let Windows convert our 24 kHz mono to whatever the device runs at.
        kwargs["extra_settings"] = sd.WasapiSettings(auto_convert=True)
    return kwargs


def play_once(audio: np.ndarray, device: int | None) -> None:
    """Blocking playback of a short clip (voice preview); call from a worker thread."""
    with com_thread():
        if device is None:
            sd.play(audio, SAMPLE_RATE, blocking=True)
        else:
            kw = _stream_kwargs(device)
            sd.play(audio, SAMPLE_RATE, device=device, extra_settings=kw.get("extra_settings"), blocking=True)


class DeviceOut:
    """An always-running output stream that plays whatever buffer it is handed."""

    def __init__(self, device: int):
        self._lock = threading.Lock()
        self._buf: np.ndarray | None = None
        self._pos = 0
        self.paused = False
        self.done = threading.Event()
        self.done.set()
        self.stream = sd.OutputStream(callback=self._callback, latency="low", **_stream_kwargs(device))
        self.stream.start()

    def _callback(self, out, frames, _time, _status):
        with self._lock:
            if self._buf is None or self.paused:
                out.fill(0)
                return
            n = min(frames, len(self._buf) - self._pos)
            out[:n, 0] = self._buf[self._pos:self._pos + n]
            out[n:] = 0
            self._pos += n
            if self._pos >= len(self._buf):
                self._buf = None
                self.done.set()

    def play(self, audio: np.ndarray) -> None:
        with self._lock:
            self._buf, self._pos = audio, 0
            self.done.clear()

    def stop(self) -> None:
        with self._lock:
            self._buf = None
            self.done.set()

    def close(self) -> None:
        self.stop()
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            pass


class Playback(threading.Thread):
    """Plays one item from start to end. Posts (kind, payload) tuples to `events`:
    countdown(n), segment(i), error(msg), finished(stopped: bool)."""

    def __init__(self, item: dict, item_dir: Path, devices: dict, start_delay: int,
                 events: queue.Queue, start_index: int = 0):
        super().__init__(daemon=True)
        self.item, self.item_dir, self.devices = item, item_dir, devices
        self.start_delay, self.events, self.start_index = start_delay, events, start_index
        self._stop_evt = threading.Event()
        self._pause_evt = threading.Event()
        self._outs: dict[int, DeviceOut] = {}
        self.elapsed = 0.0

    # -- controls (called from the UI thread)
    def stop(self) -> None:
        self._stop_evt.set()
        for o in list(self._outs.values()):
            o.stop()

    def toggle_pause(self) -> bool:
        if self._pause_evt.is_set():
            self._pause_evt.clear()
        else:
            self._pause_evt.set()
        for o in list(self._outs.values()):
            o.paused = self._pause_evt.is_set()
        return self._pause_evt.is_set()

    @property
    def paused(self) -> bool:
        return self._pause_evt.is_set()

    # -- internals
    def _out(self, device: int) -> DeviceOut:
        if device not in self._outs:
            self._outs[device] = DeviceOut(device)
            self._outs[device].paused = self.paused
        return self._outs[device]

    def _tick(self, last: float, count: bool) -> float:
        time.sleep(0.02)
        now = time.monotonic()
        if count and not self.paused:
            self.elapsed += now - last
        return now

    def _wait(self, seconds: float, count: bool = True) -> bool:
        remaining, last = seconds, time.monotonic()
        while remaining > 0:
            if self._stop_evt.is_set():
                return False
            now = self._tick(last, count)
            if not self.paused:
                remaining -= now - last
            last = now
        return not self._stop_evt.is_set()

    def _play(self, audio: np.ndarray, outs: list[DeviceOut]) -> bool:
        for o in outs:
            o.play(audio)
        last = time.monotonic()
        while not all(o.done.is_set() for o in outs):
            if self._stop_evt.is_set():
                return False
            last = self._tick(last, True)
        return not self._stop_evt.is_set()

    def run(self) -> None:
        with com_thread():
            self._run()

    def _run(self) -> None:
        stopped = False
        try:
            segs = self.item["segments"]
            routes = {name: cfg["route"] for name, cfg in self.item["speakers"].items()}
            # Open every stream up front so the first line does not start late.
            needed = {self.devices[routes.get(s["speaker"], "mic")] for s in segs if "text" in s}
            if self.devices.get("monitor") is not None:
                needed.add(self.devices["monitor"])
            for d in needed:
                self._out(d)

            for n in range(int(self.start_delay), 0, -1):
                self.events.put(("countdown", n))
                if not self._wait(1, count=False):
                    stopped = True
                    return
            self.elapsed = sum(s.get("pause", 0) + s.get("duration", 0) + gap_after(self.item, i)
                               for i, s in enumerate(segs[:self.start_index]))

            for i in range(self.start_index, len(segs)):
                seg = segs[i]
                self.events.put(("segment", i))
                if "pause" in seg:
                    ok = self._wait(seg["pause"])
                else:
                    audio, _ = sf.read(str(self.item_dir / f"{seg['key']}.wav"), dtype="float32")
                    if audio.ndim > 1:
                        audio = audio[:, 0]
                    targets = {self.devices[routes.get(seg["speaker"], "mic")]}
                    if self.devices.get("monitor") is not None:
                        targets.add(self.devices["monitor"])
                    ok = self._play(audio, [self._out(d) for d in targets])
                if ok:
                    ok = self._wait(gap_after(self.item, i))
                if not ok:
                    stopped = True
                    return
        except Exception as e:  # device unplugged, file missing, ...
            stopped = True
            self.events.put(("error", str(e)))
        finally:
            for o in self._outs.values():
                o.close()
            self.events.put(("finished", stopped))
