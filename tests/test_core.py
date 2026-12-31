"""Checks for the parts that need no microphone, desktop or network: python tests/test_core.py"""

import http.client
import os
import socket
import sys
import tempfile
import threading
import time
import wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import whisper_core as core  # noqa: E402
import yap_local  # noqa: E402

FRAME = core.FRAME_BYTES // 2
with wave.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "voice.wav")) as f:
    VOICE = np.frombuffer(f.readframes(f.getnframes()), np.int16)[2400:-4800].astype(np.float32)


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
    """Somebody talks, with this peak."""
    x = np.resize(VOICE, int(seconds * 50) * FRAME) * loud / np.percentile(np.abs(VOICE), 99.9)
    return np.clip(x, -32768, 32767).astype(np.int16).tobytes()


def frames(pcm):
    return [pcm[i:i + core.FRAME_BYTES] for i in range(0, len(pcm), core.FRAME_BYTES)]


def alike(a, b):
    """The same recording, apart from how loud each part is?"""
    a, b = (np.frombuffer(x, np.int16).astype(float) for x in (a, b))
    return len(a) == len(b) and np.corrcoef(a, b)[0, 1] > 0.9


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
    assert [(how, alike(pcm, loud + core.PADDING)) for how, pcm, *_ in groq.got] == [("streamed", True)]
    assert b'name="prompt"\r\n\r\nNah bro.\r\n' in groq.got[0][2]
    dictate(groq, click + calm + loud)  # the click of a waking microphone is left out here too
    assert groq.got[-1][0] == "streamed" and alike(groq.got[-1][1], calm + loud + core.PADDING)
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
    t, rng = np.arange(48000) / 16000, np.random.default_rng(2)
    hiss = rng.normal(0, 4, t.size)

    def heard(sound):
        return core.should_transcribe((sound + hiss).astype(np.int16).tobytes())

    voice = np.frombuffer(speech(1000), np.int16) / 1000
    rumble = 40 * np.sin(2 * np.pi * 40 * t) * (1 + np.sin(5 * t))
    for level in (9000, 300, 80, 40):
        assert heard(level * voice), f"a voice at {level}"
    assert heard(200 * voice + rumble), "a soft voice in a rumble"
    taps = np.zeros(t.size)
    for at in range(2000, 46000, 4000):
        taps[at:at + 600] = 2000 * np.exp(-np.arange(600) / 90) * np.sin(np.arange(600) * 0.4)
    for name, sound in {"silence": 0 * t, "hiss": rng.normal(0, 300, t.size), "a rumble": rumble, "typing": taps,
                        "a hum": 500 * np.sin(2 * np.pi * 120 * t), "a beep": 3000 * np.sin(2 * np.pi * 440 * t)}.items():
        assert not heard(sound), f"{name} isn't talking"
    try:
        core.transcribe(b"\0" * 64000, {"groq_api_key": "x"})
        raise AssertionError("a muted microphone must be reported")
    except core.NoSoundError:
        pass


def test_thank_you():
    """Whisper writes it for a cough. Somebody who says it takes longer."""
    assert core.filter_text("Thank you.", speech(9000, 1)) == "Thank you."
    assert core.filter_text("Thank you.", b"".join(quiet(100))) == ""
    assert core.filter_text("See you.", b"".join(quiet(100))) == "See you."


def test_dictations_do_not_stick_together():
    more = core.ready_for_more
    assert more("Hello.") + more("How are you?") == "Hello. How are you? "
    assert more("see you") == "see you " and more("To buy:\n1) Milk\n2) Eggs").endswith("Eggs ")
    assert more("john@gmail.com") == "john@gmail.com" and more("") == ""
    try:
        import yap_insert
    except (ImportError, ValueError):
        return  # not Linux
    assert yap_insert.join(" ", more("Hello.")) == "Hello. ", "never two spaces"


def test_exams():
    for heard, right in (("I'm preparing for JEEE.", "I'm preparing for JEE."), ("J double E mains", "JEE mains"),
                         ("J.E.E. is hard", "JEE. is hard"), ("jee advanced", "JEE advanced"),
                         ("JEEE and neat", "JEE and NEET"), ("neat or JEE", "NEET or JEE"), ("My neat exam", "My NEET exam"),
                         ("neat UG", "NEET UG"), ("N-E-E-T", "NEET"), ("NEET", "NEET")):
        assert core.spell_exams(heard) == right, core.spell_exams(heard)
    for same in ("That's neat.", "neat and clean", "Haan jee, theek hai.", "Gee, thanks", "a jeep"):
        assert core.spell_exams(same) == same, core.spell_exams(same)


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


def test_hotkey_with_extra_key():
    log = []
    hk = core.HoldHotkey(30, lambda: log.append("start"), lambda: log.append(hk.with_extra), extra="alt")

    def wait():
        time.sleep(0.08)
        end = time.monotonic() + 3
        while hk.timer and time.monotonic() < end:  # a busy computer runs the timer late
            time.sleep(0.02)
        time.sleep(0.02)

    def dictate(*steps):
        log.clear()
        for step in steps:
            (hk.release if step[0] == "-" else hk.press)(step.strip("-")) if step else wait()
        return log
    assert dictate("ctrl", "shift", "", "-shift", "-ctrl") == ["start", False]
    assert dictate("alt", "ctrl", "shift", "", "-shift", "-ctrl", "-alt") == ["start", True], "Alt first"
    assert dictate("ctrl", "shift", "", "alt", "", "-alt", "", "-shift", "-ctrl") == ["start", True], "Alt while talking"
    assert dictate("ctrl", "shift", "", "-shift", "-ctrl") == ["start", False], "only for that one"
    assert dictate("ctrl", "shift", "alt", "other", "", "-other", "-alt", "-shift", "-ctrl") == [], "Ctrl+Shift+Alt+T"
    hk.press("alt"), hk.set_extra(""), hk.release("alt")
    assert hk.extra == "alt", "not while it's held"
    hk.set_extra("")
    assert dictate("ctrl", "shift", "alt", "", "-alt", "-shift", "-ctrl") == [], "off: it's a shortcut again"
    assert dictate("ctrl", "shift", "", "-shift", "-ctrl") == ["start", False]
    assert core.tidy_key({}) == "" and core.tidy_key({"tidy_key": True, "hotkey": "ctrl+shift"}) == "alt"
    assert core.tidy_key({"tidy_key": True, "hotkey": "ctrl+alt"}) == "shift"


def test_tidy_always_or_with_alt():
    import yap_settings

    core.CONFIG_PATH = os.path.join(tempfile.mkdtemp(), "config.json")
    settings = yap_settings.Settings()

    def switches():
        return settings.state()["tidy"], settings.state()["alt"]
    assert switches() == (True, False)
    settings.set("alt", True)
    assert switches() == (False, True)
    settings.set("tidy", True)
    assert switches() == (True, False)
    settings.set("tidy", False)
    assert switches() == (False, False)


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


def speak(phrases, parts):
    for f in parts:
        phrases.feed(f, core.rms(f))


def test_phrases():
    engine = FakeEngine()
    phrases = yap_local.Phrases(engine=engine)
    speak(phrases, quiet(20) + frames(speech(9000, 6)) + quiet(60))
    time.sleep(0.2)
    assert len(engine.heard) == 1, "a finished phrase is transcribed during the recording"
    speak(phrases, frames(speech(9000, 2)))
    assert phrases.finish().count("[") == 2, "a long phrase stays separate"

    phrases = yap_local.Phrases(engine=FakeEngine())
    speak(phrases, frames(speech(300, 1.5)) + quiet(60) + frames(speech(300, 1.5)))
    assert phrases.finish().count("[") == 1, "two short phrases are heard as one"

    engine = FakeEngine()
    phrases = yap_local.Phrases(engine=engine)
    speak(phrases, frames(speech(9000, 30)))
    phrases.finish()
    assert len(engine.heard) == 2 and sum(engine.heard) == 1500, "nothing is lost where a long phrase is split"

    phrases = yap_local.Phrases(engine=FakeEngine())
    speak(phrases, quiet(100) + tone(3) + quiet(50))
    assert phrases.finish() == ""


def test_phrases_become_sentences():
    for phrases, whole in (
        (("I think we should.", "Move it to Monday."), "I think we should move it to Monday."),
        (("Tell her that the", "Report is ready."), "Tell her that the report is ready."),
        (("Send it to", "India by Friday."), "Send it to India by Friday."),
        (("I talked to", "", "NASA about it."), "I talked to NASA about it."),
        (("That's done.", "Now the next one."), "That's done. Now the next one."),
        (("I know what it is.", "We can start."), "I know what it is. We can start."),
        (("Crime is rampant",), "Crime is rampant."),
        (("See you",), "See you"),
        ((), ""),
    ):
        assert yap_local.join(phrases) == whole, yap_local.join(phrases)


def test_a_new_voice_model_replaces_the_old_one():
    before = {n: getattr(yap_local, n) for n in ("DIR", "LIB", "MODEL", "OLD_MODEL", "PROGRESS", "supported")}
    popen, started = yap_local.subprocess.Popen, []
    with tempfile.TemporaryDirectory() as d:
        try:
            for name in ("LIB", "MODEL", "OLD_MODEL", "PROGRESS"):
                setattr(yap_local, name, os.path.join(d, name))
            yap_local.DIR, yap_local.supported = d, lambda: True
            os.mkdir(yap_local.LIB)
            assert not yap_local.installed() and yap_local.progress()["state"] == "none"
            for path in (os.path.join(yap_local.LIB, "libtranscribe.so"), yap_local.OLD_MODEL):
                open(path, "w").close()
            assert yap_local.model() == yap_local.OLD_MODEL and yap_local.progress()["state"] == "ready"

            def fake(args, **_kw):
                started.append(args)
                return type("P", (), {"pid": os.getpid()})

            yap_local.subprocess.Popen = fake
            yap_local.start_download()
            assert len(started) == 1 and yap_local.installed(), "the old one works while the new one downloads"
            open(yap_local.MODEL, "w").close()
            assert yap_local.model() == yap_local.MODEL and yap_local.progress()["state"] == "ready"
            yap_local.start_download()
            assert len(started) == 1
        finally:
            yap_local.subprocess.Popen = popen
            for name, value in before.items():
                setattr(yap_local, name, value)


def test_phrases_cancel():
    phrases = yap_local.Phrases(engine=FakeEngine(0.05))
    speak(phrases, frames(speech(9000, 1)))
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
