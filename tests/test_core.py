"""Checks for the parts that need no microphone, desktop or network: python tests/test_core.py"""

import os
import sys
import tempfile
import threading
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import whisper_core as core  # noqa: E402
import yap_local  # noqa: E402

FRAME = core.FRAME_BYTES // 2


def after(seconds, value):
    def job():
        time.sleep(seconds)
        if isinstance(value, Exception):
            raise value
        return value
    return job


def tone(frames, loud=3000):
    return [(loud * np.sin(np.arange(FRAME) * 0.2)).astype(np.int16).tobytes()] * frames


def quiet(frames):
    return [np.full(FRAME, 5, np.int16).tobytes()] * frames


def test_slow_groq_is_asked_twice():
    answers = [after(1.0, "late"), after(0.05, "fast")]
    assert core.first_success(answers, 0.1) == "fast"


def test_bad_key_is_not_retried():
    calls = []

    def bad():
        calls.append(1)
        raise core.TranscriptionError("HTTP 401")
    try:
        core.first_success([bad, bad], 0.1)
        raise AssertionError("no error")
    except core.TranscriptionError:
        assert len(calls) == 1


def test_first_engine_wins():
    pick = core._pick_text
    offline = core.OfflineError("offline")
    assert pick(after(0.3, "groq"), after(0.05, "local"), False)[0] == "local"
    assert pick(after(0.3, "groq"), after(0.05, "local"), True)[0] == "groq"  # mixed languages wait for Groq
    assert pick(after(0, offline), after(0.05, "local"), True)[0] == "local"
    assert pick(after(0.1, "groq"), after(0, ""), False)[0] == "groq"  # nothing heard locally: ask Groq


def test_dictionary():
    cfg = {"dictionary": [{"word": "Groq", "sounds": "grok, grock"}, {"word": "yap", "sounds": ""}]}
    assert core.apply_dictionary("Grok, Yap and grocker", cfg) == "Groq, yap and grocker"


def test_cleanup_only_when_useful():
    for text in ("Meet at 7pm, sorry, 8pm.", "I need to buy bananas, apples.", "Um, so I was thinking"):
        assert core.needs_rewrite(text, {}), text
    for text in ("I'll be there soon.", "Can you send me the file?"):
        assert not core.needs_rewrite(text, {}), text


def test_silence_and_quiet_voices():
    noise = np.random.default_rng(1).normal(0, 20, 16000).astype(np.int16)
    assert not core.should_transcribe(noise.tobytes())
    voice = noise.copy()
    voice[4000:11000] += (210 * np.sin(np.arange(7000) * 0.2)).astype(np.int16)
    assert core.should_transcribe(voice.tobytes())
    try:
        core.transcribe(b"\0" * 64000, {"groq_api_key": "x"})
        raise AssertionError("a muted microphone must be reported")
    except core.NoSoundError:
        pass


def test_hotkey():
    log = []
    hk = core.HoldHotkey(30, lambda: log.append("start"), lambda: log.append("stop"),
                         on_arm=lambda: log.append("arm"), on_disarm=lambda: log.append("disarm"))
    hk.press("ctrl"), hk.press("shift"), time.sleep(0.1), hk.release("shift"), hk.release("ctrl")
    assert log == ["arm", "start", "stop"], log
    log.clear()
    hk.press("ctrl"), hk.press("shift"), hk.press("other"), time.sleep(0.1)  # Ctrl+Shift+T
    hk.release("other"), hk.release("shift"), hk.release("ctrl")
    assert log == ["arm", "disarm"], log


def test_history():
    core.HISTORY_PATH = os.path.join(tempfile.mkdtemp(), "history.jsonl")
    core.add_history("one")
    time.sleep(0.01)
    core.add_history("दो", "Firefox")
    items = core.load_history()
    assert [i["text"] for i in items] == ["दो", "one"]
    core.delete_history(items[0]["t"])
    assert [i["text"] for i in core.load_history()] == ["one"]
    core.delete_history()
    assert core.load_history() == []


def test_mic_drift():
    try:
        from yap_audio import Leveler
    except ImportError:
        return
    voice = 2000 * np.sin(np.arange(FRAME * 40) * 0.3)
    drift = 20000 * np.exp(-np.arange(FRAME * 40) / 3000)
    level, out = Leveler(), []
    for i in range(40):
        out.append(core.rms(level((voice + drift)[i * FRAME:(i + 1) * FRAME].astype(np.int16).tobytes())))
    assert all(1200 < x < 1700 for x in out[2:]), out


class FakeEngine:
    def __init__(self, delay=0.0):
        self.heard, self.delay = [], delay

    def run(self, pcm, vocab=()):
        time.sleep(self.delay)
        self.heard.append(round(len(pcm) / core.FRAME_BYTES))
        return f"[{len(self.heard)}]"


def speak(live, frames):
    for f in frames:
        live.feed(f, core.rms(f))


def test_live_phrases():
    engine = FakeEngine()
    live = yap_local.Live(engine=engine)
    speak(live, quiet(20) + tone(300) + quiet(60))
    time.sleep(0.2)
    before = len(engine.heard)
    assert before >= 1, "a finished phrase is transcribed during the recording"
    speak(live, tone(100))
    assert live.finish().count("[") == 2, "two long phrases stay separate"

    live = yap_local.Live(engine=FakeEngine())
    speak(live, tone(60) + quiet(60) + tone(60))
    assert live.finish().count("[") == 1, "two short phrases are heard as one"

    live = yap_local.Live(engine=FakeEngine())
    speak(live, quiet(100))
    assert live.finish() == ""


def test_live_cancel():
    live = yap_local.Live(engine=FakeEngine(0.05))
    speak(live, tone(50))
    live.cancel()
    live.thread.join(1)
    assert not live.thread.is_alive()


def test_extras_are_off_by_default():
    assert core.BASE_CONFIG["local_voice"] is False and core.BASE_CONFIG["return_to_field"] is False
    assert core.needs_setup({}) and not core.needs_setup({"local_voice": True})
    try:
        import yap_insert
    except (ImportError, ValueError):  # no GTK here (Windows, macOS, CI)
        return
    fields = yap_insert.Fields()
    assert fields.listener is None and fields.current(1) is None  # nothing is watched until it's switched on


if __name__ == "__main__":
    failed = 0
    for name, test in [(n, t) for n, t in globals().items() if n.startswith("test_")]:
        try:
            test()
            print("ok  ", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, repr(e))
    assert threading.active_count() < 50
    sys.exit(bool(failed))
