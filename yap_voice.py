"""Is anyone talking? Silero VAD v6.2, a small trained voice detector, in plain numpy so that it runs on every system.

It tells a voice from typing, a fan or a breath, where loudness alone can't. The network (STFT, four convolutions, one
LSTM) gives the chance of speech for every 32 ms. The limits and the handling of pauses are those of Hex
(github.com/anomalyco/hex, MIT). Weights: ui/voice.npz (github.com/snakers4/silero-vad, MIT).
"""

import os
import sys

import whisper_core as core

np = core.np  # loads on first use

RATE = 16000
FRAME = 512  # 32 ms
CONTEXT = 64  # samples of the frame before
SPEECH = 0.4  # the chance that counts as speech; 0.5 misses whispers
STILL_SPEECH = SPEECH - 0.15  # a word goes on until the chance falls below this
MIN_SPEECH = 0.16 * RATE  # a short "ok" lasts longer, a click doesn't
MIN_SILENCE = 0.1 * RATE

_weights = None


def _load() -> dict:
    global _weights
    if _weights is None:
        here = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.realpath(__file__))
        with np.load(os.path.join(here, "ui", "voice.npz")) as f:
            _weights = {name: f[name].astype(np.float32) for name in f.files}
    return _weights


def _conv(x, weight, bias, stride):
    """x: (frames, channels, time). Kernel 3, one zero of padding on both sides, then ReLU."""
    x = np.pad(x, ((0, 0), (0, 0), (1, 1)))
    at = range(0, x.shape[2] - 2, stride)
    parts = np.stack([x[:, :, i:i + 3] for i in at], axis=1)  # (frames, time, channels, 3)
    y = parts.reshape(len(x) * len(at), -1) @ weight.reshape(len(weight), -1).T + bias
    return np.maximum(y, 0).reshape(len(x), len(at), -1).transpose(0, 2, 1)


class Detector:
    """Follows one recording. `feed` takes 16 kHz samples (-1 to 1) and returns the chance of speech per 32 ms."""

    def __init__(self):
        self.w = _load()
        self.rest = np.zeros(0, np.float32)
        self.context = np.zeros(CONTEXT, np.float32)
        self.h = np.zeros(128, np.float32)
        self.c = np.zeros(128, np.float32)

    def feed(self, samples) -> list:
        x = np.concatenate([self.rest, np.asarray(samples, np.float32)])
        n = len(x) // FRAME
        self.rest = x[n * FRAME:]
        if not n:
            return []
        w = self.w
        joined = np.concatenate([self.context, x[:n * FRAME]])
        self.context = joined[-CONTEXT:]
        x = joined[np.arange(n)[:, None] * FRAME + np.arange(FRAME + CONTEXT)]
        x = np.concatenate([x, x[:, -2:-CONTEXT - 2:-1]], axis=1)  # mirrored at the end
        windows = np.stack([x[:, i:i + 256] for i in range(0, 385, 128)], axis=1)
        spectrum = windows @ w["stft"].T
        x = np.sqrt(spectrum[..., :129] ** 2 + spectrum[..., 129:] ** 2).transpose(0, 2, 1)
        for i, stride in enumerate((1, 2, 2, 1)):
            x = _conv(x, w[f"conv{i}"], w[f"bias{i}"], stride)
        return self._remember(x[:, :, 0])

    def _remember(self, x) -> list:
        w, h, c, chances = self.w, self.h, self.c, []
        inputs = x @ w["lstm_in"].T + w["lstm_bias"]
        for row in inputs:
            gates = row + w["lstm_h"] @ h
            keep = 1 / (1 + np.exp(-gates))
            c = keep[128:256] * c + keep[:128] * np.tanh(gates[256:384])
            h = keep[384:] * np.tanh(c)
            chances.append(float(1 / (1 + np.exp(-(np.maximum(h, 0) @ w["head"] + w["head_bias"][0])))))
        self.h, self.c = h, c
        return chances


def segments(chances) -> list:
    """[(first sample, sample after the last)] of everything that was said."""
    found, start, quiet = [], None, None
    for i, chance in enumerate(chances):
        at = i * FRAME
        if chance >= SPEECH:
            quiet = None
            if start is None:
                start = at
        elif start is not None and chance < STILL_SPEECH:
            quiet = at if quiet is None else quiet
            if at - quiet >= MIN_SILENCE:
                found.append((start, quiet))
                start = quiet = None
    if start is not None:
        found.append((start, len(chances) * FRAME))
    return [(a, b) for a, b in found if b - a > MIN_SPEECH]


def anyone(pcm: bytes) -> bool:
    """Is anyone talking in this recording? Stops looking at the first words, so a long recording costs no time."""
    x, detector, chances = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768, Detector(), []
    for i in range(0, len(x), 16 * FRAME):
        part = x[i:i + 16 * FRAME]
        chances += detector.feed(np.pad(part, (0, -len(part) % FRAME)))
        if segments(chances):
            return True
    return False


def speech(pcm: bytes) -> list:
    """The spoken parts of a recording (16 kHz mono s16), as sample positions."""
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
    x = np.pad(x, (0, -len(x) % FRAME))
    return segments(Detector().feed(x))
