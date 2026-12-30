"""Microphone capture for the Linux app: one short-lived `parecord` per dictation."""

import math
import subprocess
import threading
import time

import numpy as np

import whisper_core as core

FRAME = core.FRAME_BYTES  # 20 ms
SKIP_FRAMES = 2  # the click some mics make when they open
TAIL_MAX_S = core.TAIL_S  # keep listening this long after the keys are released...
TAIL_QUIET_FRAMES = 7  # ...or until this many frames in a row are quiet


class Leveler:
    """Removes the slow voltage drift of a mic that just woke up, which looks like loud sound but isn't, and the
    rumble below 80 Hz: laptops have a lot of it, and it hides a soft voice."""

    def __init__(self):
        self.mean = None
        w = math.tan(math.pi * 80 / core.SAMPLE_RATE)  # a second-order Butterworth high-pass
        n = 1 / (1 + math.sqrt(2) * w + w * w)
        self.gain, self.a1, self.a2 = n, 2 * (w * w - 1) * n, (1 - math.sqrt(2) * w + w * w) * n
        self.z1 = self.z2 = 0.0

    def __call__(self, frame: bytes) -> bytes:
        x = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
        mean, previous = float(x.mean()), self.mean
        self.mean = mean
        x -= np.linspace(mean if previous is None else previous, mean, x.size, dtype=np.float32)
        return np.clip(self._high_pass(x), -32768, 32767).astype(np.int16).tobytes()

    def _high_pass(self, x):
        gain, a1, a2, z1, z2, out = self.gain, self.a1, self.a2, self.z1, self.z2, []
        for v in x.tolist():
            y = gain * v + z1
            z1 = -2 * gain * v - a1 * y + z2
            z2 = gain * v - a2 * y
            out.append(y)
        self.z1, self.z2 = z1, z2
        return np.rint(out)


class Mic:
    """Starts capturing immediately. Frames are kept, and passed to everyone who is attached."""

    def __init__(self):
        self.frames = []
        self.levels = []
        self.listeners = []
        self.lock = threading.Lock()
        self.stopped = False
        self.proc = subprocess.Popen(
            ["parecord", "--raw", f"--rate={core.SAMPLE_RATE}", "--channels=1", "--format=s16le",
             "--latency-msec=20", "--client-name=yap", "--stream-name=Dictation"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        skipped, level_out = 0, Leveler()
        while not self.stopped:
            data = self.proc.stdout.read(FRAME)
            if len(data) < FRAME:
                break
            if skipped < SKIP_FRAMES:
                skipped += 1
                continue
            if any(data):  # keep a muted mic's exact zeros recognisable
                data = level_out(data)
            level = core.rms(data)
            with self.lock:
                self.frames.append(data)
                self.levels.append(level)
                for on_frame in self.listeners:
                    on_frame(data, level)

    def attach(self, on_frame):
        """Call on_frame(frame, rms) for everything captured so far, then for every new frame."""
        with self.lock:
            for data, level in zip(self.frames, self.levels):
                on_frame(data, level)
            self.listeners.append(on_frame)

    def _still_talking(self) -> bool:
        with self.lock:
            tail, levels = self.levels[-TAIL_QUIET_FRAMES:], list(self.levels[-500:])
        if len(tail) < TAIL_QUIET_FRAMES:
            return True
        limit = core.speech_threshold(levels)
        if sum(v > limit for v in levels) < 10:  # a soft voice: go by the background instead
            limit = min(limit, max(6, 3 * sorted(levels)[len(levels) // 20]))
        return max(tail) > limit

    def finish(self) -> bytes:
        """Stop once the last word has ended (at most TAIL_MAX_S from now) and return the audio."""
        end = time.monotonic() + TAIL_MAX_S
        while time.monotonic() < end and self.proc.poll() is None and self._still_talking():
            time.sleep(0.02)
        self.close()
        return b"".join(self.frames)

    def close(self):
        self.stopped = True
        if self.proc.poll() is None:
            self.proc.terminate()
        self.thread.join(timeout=1)
        try:
            self.proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def bluetooth_mic() -> bool:
    """Opening a Bluetooth mic switches the headset to call quality, so never open one early."""
    try:
        out = subprocess.run(["pactl", "get-default-source"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.TimeoutExpired):
        return True
    return "bluez" in out
