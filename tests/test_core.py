"""Checks for the parts that need no microphone, desktop or network: python tests/test_core.py"""

import http.client
import os
import socket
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


def speech(loud, seconds=3.0):
    """Sound with short pauses, as in talking."""
    return b"".join((tone(17, loud) + quiet(8)) * int(seconds * 2))


def test_slow_groq_is_asked_twice():
    assert core.first_answer([after(1.0, "late"), after(0.05, "fast")], None, 0.1) == ("fast", "Groq")
    t0 = time.monotonic()  # the second model is asked early, the one on this computer only when both are slow
    assert core.first_answer([after(2, "late"), after(0.1, "fast")], after(0, "local"), 1, 0.1) == ("fast", "Groq")
    assert time.monotonic() - t0 < 0.6


def test_backup_steps_in():
    offline, limit = core.OfflineError("offline"), core.LimitError("HTTP 429", 60)
    here = "this computer"

    def ask(groq, backup, slow_after):
        return core.first_answer([groq, groq], backup, slow_after)
    assert ask(after(0, "groq"), after(0, "local"), 1) == ("groq", "Groq")  # never needed when Groq answers
    assert ask(after(0, offline), after(0, "local"), 1) == ("local", here)
    assert ask(after(0, limit), after(0, "local"), 1) == ("local", here)
    assert ask(after(2, "stalled"), after(0, "local"), 0.05) == ("local", here)
    for error, backup in ((offline, None), (core.TranscriptionError("HTTP 401"), after(0, "local"))):
        try:
            ask(after(0, error), backup, 1)
            raise AssertionError("no error")
        except core.TranscriptionError as e:
            assert e is error  # a rejected key is always reported: the user has to fix it


def test_surprises_never_hang():
    assert core.first_answer([after(0, KeyError("odd"))], after(0, "local"), 1)[0] == "local"
    try:
        core.first_answer([after(0, KeyError("odd"))], None, 1)
        raise AssertionError("no error")
    except core.TranscriptionError:
        pass


def test_the_most_telling_error_is_shown():
    try:
        broken, limited = core.OfflineError("broken"), core.LimitError("HTTP 429", 60)
        core.first_answer([after(0, broken), after(0, limited)], None, 1)
        raise AssertionError("no error")
    except core.LimitError:
        pass


class FakeGroq(core._KeepAliveClient):
    """A small server that takes a transcription request and remembers what arrived."""

    def __init__(self, break_first=False, limited=()):
        super().__init__("test")
        self.got, self.break_first, self.limited = [], break_first, limited
        self.server = socket.create_server(("127.0.0.1", 0))
        threading.Thread(target=self._serve, daemon=True).start()

    def _open(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.getsockname()[1], timeout=5)
        conn.connect()
        return conn

    def _serve(self):
        while True:
            conn, _ = self.server.accept()
            threading.Thread(target=self._talk, args=(conn,), daemon=True).start()

    def _talk(self, conn):
        f = conn.makefile("rb")
        while line := f.readline():
            head = {}
            while (h := f.readline().strip()):
                name, value = h.decode().split(": ", 1)
                head[name.lower()] = value
            chunked = "transfer-encoding" in head
            if chunked and self.break_first:
                f.read(3000)
                conn.shutdown(socket.SHUT_RDWR)
                return
            body = b""
            if chunked:
                while (n := int(f.readline() or b"-1", 16)):
                    if n < 0:
                        return  # cancelled
                    body += f.read(n)
                    f.readline()
                f.readline()
            else:
                body = f.read(int(head["content-length"]))
            wav = body.split(b"audio/wav\r\n\r\n")[1].rsplit(b"\r\n--", 1)[0]
            model = body.split(b'name="model"')[1].split()[0].decode()
            self.got.append(("streamed" if chunked else "whole", wav[44:], body, model))
            if model in self.limited:
                conn.sendall(b"HTTP/1.1 429 Too Many\r\nRetry-After: 500\r\nContent-Length: 0\r\n\r\n")
                continue
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\nHello.")


def dictate(groq, pcm, end="finish", backup=None):
    core.GROQ, cfg = groq, {**core.BASE_CONFIG, "groq_api_key": "k", "use_llm": False, "whisper_prompt": "Nah bro."}
    upload = core.Upload(cfg)
    for i in range(0, len(pcm), core.FRAME_BYTES):
        upload.feed(pcm[i:i + core.FRAME_BYTES])
        time.sleep(0.001)
    try:
        return core.transcribe(pcm, cfg, backup, upload=upload) if end == "finish" else None
    finally:
        upload.cancel()


def test_voice_is_sent_while_talking():
    loud, soft, click = speech(9000), speech(1500), b"".join(tone(3, 9000))
    calm = b"".join(quiet(25))
    groq = FakeGroq()
    assert dictate(groq, loud) == "Hello."
    assert [(how, pcm == loud + core.PADDING) for how, pcm, *_ in groq.got] == [("streamed", True)]
    assert b'name="prompt"\r\n\r\nNah bro.\r\n' in groq.got[0][2]
    dictate(groq, click + calm + loud)  # the click of a waking microphone is left out here too
    assert groq.got[-1][:2] == ("streamed", calm + loud + core.PADDING)
    dictate(groq, soft)
    assert groq.got[-1][0] == "streamed" and core.rms(groq.got[-1][1]) > 3 * core.rms(soft)
    dictate(groq, speech(9000, 0.5))  # too short for a head start
    assert groq.got[-1][0] == "whole" and len(groq.got) == 4
    assert dictate(groq, b"".join(quiet(150))) == "" and len(groq.got) == 4, "silence is never sent"


def test_whole_recording_is_sent_if_the_head_start_fails():
    groq = FakeGroq(break_first=True)
    assert dictate(groq, speech(9000)) == "Hello."
    assert [how for how, *_ in groq.got] == ["whole"]


def test_free_limits():
    fast, big = core.MODELS
    groq, asked = FakeGroq(limited=[fast]), lambda g: [(how, model) for how, _, _, model in g.got]
    try:
        for _ in range(2):
            assert dictate(groq, speech(9000)) == "Hello."
        assert asked(groq) == [("streamed", fast), ("whole", big), ("streamed", big)], "the second time it knows"
        core._limited.clear()
        groq = FakeGroq(limited=core.MODELS)
        for _ in range(2):
            assert dictate(groq, speech(9000), backup=after(0, "local")) == "local"
        assert asked(groq) == [("streamed", fast), ("whole", big)], "then it doesn't even ask"
        try:
            dictate(groq, speech(9000))
            raise AssertionError("no error")
        except core.LimitError as e:
            assert e.wait == 500
    finally:
        core._limited.clear()


def test_cancelled_dictation_is_never_finished():
    groq = FakeGroq()
    dictate(groq, speech(9000), end="cancel")
    time.sleep(0.2)
    assert groq.got == []


def test_dictionary():
    cfg = {"dictionary": [{"word": "Groq", "sounds": "grok, grock"}, {"word": "yap", "sounds": ""}]}
    assert core.apply_dictionary("Grok, Yap and grocker", cfg) == "Groq, yap and grocker"


def test_no_model_is_told_the_names():
    cfg = {"dictionary": [{"word": "Zorblax", "sounds": "sore blacks"}], "use_llm": True, "intent_correction": True,
           "whisper_prompt": "Nah bro."}
    assert core.full_prompt(cfg) == "Nah bro."
    for text in ("", "Thank you.", "Can you send me the file?", "Black shoes and more."):
        assert core.names_nearby(text, cfg) == [], text
    assert core.names_nearby("Ask Zorblacks about it.", cfg) == ["Zorblax"]
    asked, real = [], core.llm_cleanup
    core.llm_cleanup = lambda text, _key, prompt, _model: asked.append(prompt) or text
    core.tidy("Can you send me the file?", "k", cfg)
    assert not asked, "nothing to fix: no request"
    core.tidy("Um, can you send me the the file?", "k", cfg)
    core.tidy("Ask Zorblacks about it.", "k", cfg)
    core.llm_cleanup = real
    assert ["Zorblax" in p for p in asked] == [False, True]
    assert not core.needs_rewrite("Can you send me the file?", cfg)
    assert core.apply_dictionary("", cfg) == "" and core.apply_dictionary("Hi there.", cfg) == "Hi there."
    assert core.apply_dictionary("Ask sore blacks.", cfg) == "Ask Zorblax."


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
    t, rng = np.arange(24000) / 16000, np.random.default_rng(2)
    tone = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 8)) * (np.sin(2 * np.pi * 3 * t) > 0)  # syllables
    for level, heard in ((40, True), (2, False)):  # a soft voice or a low mic level, then nothing but hiss
        assert core.should_transcribe((level * tone + rng.normal(0, 4, t.size)).astype(np.int16).tobytes()) is heard, level
    rumble = 40 * np.sin(2 * np.pi * 40 * t) * (1 + np.sin(5 * t))
    talk = 25 * sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 8)) * (0.55 + 0.45 * np.sin(2 * np.pi * 4 * t))
    for sound, heard in ((talk + rumble, True), (rumble, False)):  # all voice, no pause around it; then only a rumble
        assert core.should_transcribe((sound + rng.normal(0, 4, t.size)).astype(np.int16).tobytes()) is heard, heard
    taps = rng.normal(0, 4, t.size)
    for at in range(2000, 22000, 4000):
        taps[at:at + 600] += 100 * np.exp(-np.arange(600) / 90) * np.sin(np.arange(600) * 0.4)
    assert not core.should_transcribe(taps.astype(np.int16).tobytes()), "typing isn't talking"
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
    level, t, out = Leveler(), np.arange(FRAME * 40) / core.SAMPLE_RATE, []
    rumble = 1000 * np.sin(2 * np.pi * 25 * t)
    for i in range(40):
        out.append(core.rms(level(rumble[i * FRAME:(i + 1) * FRAME].astype(np.int16).tobytes())))
    assert max(out[5:]) < 90, "rumble is taken out"


class FakeEngine:
    def __init__(self, delay=0.0):
        self.heard, self.delay = [], delay

    def run(self, pcm, vocab=()):
        time.sleep(self.delay)
        self.heard.append(round(len(pcm) / core.FRAME_BYTES))
        return f"[{len(self.heard)}]"


def speak(phrases, frames):
    for f in frames:
        phrases.feed(f, core.rms(f))


def test_phrases():
    engine = FakeEngine()
    phrases = yap_local.Phrases(engine=engine)
    speak(phrases, quiet(20) + tone(300) + quiet(60))
    time.sleep(0.2)
    before = len(engine.heard)
    assert before >= 1, "a finished phrase is transcribed during the recording"
    speak(phrases, tone(100))
    assert phrases.finish().count("[") == 2, "two long phrases stay separate"

    phrases = yap_local.Phrases(engine=FakeEngine())
    speak(phrases, tone(60) + quiet(60) + tone(60))
    assert phrases.finish().count("[") == 1, "two short phrases are heard as one"

    phrases = yap_local.Phrases(engine=FakeEngine())
    speak(phrases, quiet(100))
    assert phrases.finish() == ""


def test_phrases_cancel():
    phrases = yap_local.Phrases(engine=FakeEngine(0.05))
    speak(phrases, tone(50))
    phrases.cancel()
    phrases.thread.join(1)
    assert not phrases.thread.is_alive()


def test_extras_are_off_by_default():
    assert core.BASE_CONFIG["local_voice"] is False and core.BASE_CONFIG["return_to_field"] is False
    assert core.needs_setup({}) and not core.needs_setup({"local_voice": True})
    try:
        import yap_insert
    except (ImportError, ValueError):  # no GTK here (Windows, macOS, CI)
        return
    fields = yap_insert.Fields()
    assert fields.listener is None and fields.current(1) is None  # nothing is watched until it's switched on


def test_settings():
    import yap_settings

    core.CONFIG_PATH = os.path.join(tempfile.mkdtemp(), "config.json")
    settings = yap_settings.Settings()
    assert settings.state()["needs_setup"] and settings.state()["tidy"] and not settings.state()["casual"]
    settings.set("casual", True)
    assert core.load_config()["whisper_prompt"] == core.CASUAL_HINT
    core.save_config({**core.load_config(), "whisper_prompt": "my own", "force_local": True, "groq_api_key": "old"})
    settings.set("casual", False)
    settings.set("casual", True)
    assert core.load_config()["whisper_prompt"] == "my own", "a custom hint survives off and on"
    assert not settings.state()["groq"] and settings.state()["has_key"]  # force_local: Groq isn't used
    settings.set("key", " new ")
    assert settings.state()["groq"] and not settings.state()["needs_setup"]
    assert core.load_config()["groq_api_key"] == "new"


def test_groq_can_be_switched_off():
    import yap_settings

    core.CONFIG_PATH = os.path.join(tempfile.mkdtemp(), "config.json")
    settings, downloads = yap_settings.Settings(), []
    settings.linux = True
    yap_local.start_download, yap_local.stop_download = lambda: downloads.append("start"), lambda: downloads.append("stop")

    def switches():
        s = settings.state()
        return s["groq"], s["offline"]
    settings.set("key", "gsk_x")
    assert switches() == (True, False)
    settings.set("groq", False)
    assert switches() == (False, True) and downloads == ["start"], "the model on this computer takes over"
    assert core.groq_key(core.load_config()) == "" and not settings.state()["needs_setup"]
    settings.set("offline", False)
    assert switches() == (False, True), "both off would leave nobody listening"
    settings.set("groq", True)
    assert switches() == (True, True)
    assert core.groq_key(core.load_config()) == "gsk_x", "the key is still there"
    settings.set("offline", False)
    assert switches() == (True, False) and downloads == ["start", "stop"]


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
