"""Checks for the Windows/macOS app (yap.py) without a microphone, keyboard or screen: python tests/test_app.py"""

import os
import sys
import tempfile
import threading
import time
import types

os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp()  # never the real settings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_core import FakeGroq, core, speech  # noqa: E402

typed, streams = [], []


class Key:
    def __getattr__(self, name):
        return name


class Controller:
    def type(self, text):
        typed.append(text)

    def tap(self, key):
        typed.append(f"<{key}>")

    def pressed(self, _key):
        import contextlib
        return contextlib.nullcontext()


class Listener(threading.Thread):
    def __init__(self, on_press, on_release):
        super().__init__(daemon=True)
        Listener.press, Listener.release = staticmethod(on_press), staticmethod(on_release)


class Stream:
    """A microphone that plays `Stream.sound`, 20 ms at a time (but ten times faster)."""
    sound, broken, name = b"", 0, "Built-in Microphone"

    def __init__(self, callback, **_):
        if Stream.broken:
            Stream.broken -= 1
            raise OSError("no such device")
        self.callback, self.on = callback, False
        streams.append(self)

    def start(self):
        self.on = True
        threading.Thread(target=self._play, daemon=True).start()

    def _play(self):
        for i in range(0, len(Stream.sound), 640):
            if not self.on:
                return
            self.callback(Stream.sound[i:i + 640], 320, None, None)
            time.sleep(0.002)

    def stop(self):
        self.on = False

    def close(self):
        pass


Key = Key()
sys.modules["pynput"] = types.SimpleNamespace(
    keyboard=types.SimpleNamespace(Key=Key, Controller=Controller, Listener=Listener))
sys.modules["sounddevice"] = types.SimpleNamespace(RawInputStream=Stream, _terminate=lambda: None, _initialize=lambda: None,
                                                   query_devices=lambda kind: {"name": Stream.name})
sys.modules["tkinter"] = types.SimpleNamespace(Tk=object, font=None)
import yap  # noqa: E402

pill = []


class Pill:
    def __init__(self, _root):
        self.show = lambda: pill.append("show")
        self.hide = lambda: pill.append("hide")
        self.message, self.update_level = pill.append, lambda level: None


class Root:
    @staticmethod
    def after(_ms, call, *args):
        call(*args)


yap.WaveformPill = Pill
yap.CFG.update(core.BASE_CONFIG, groq_api_key="k", use_llm=False, hotkey_hold_ms=20)
core.warm_connections = lambda *_a, **_k: None
core.reload_config = lambda _cfg: False
core.HISTORY_PATH = os.path.join(tempfile.mkdtemp(), "history.jsonl")
app = yap.App(Root)
app.start_hotkey_listener()


def hold(seconds, *other):
    """Hold Ctrl+Shift, maybe press something else, let go, and wait until yap is done."""
    typed.clear(), pill.clear(), streams.clear()
    core.GROQ = FakeGroq()
    Listener.press("ctrl_l")
    Listener.press("shift")
    time.sleep(seconds)
    for key in other:
        Listener.press(key)
        Listener.release(key)
    Listener.release("shift")
    Listener.release("ctrl_l")
    until = time.monotonic() + 5
    while (app.busy or any(s.on for s in streams)) and time.monotonic() < until:
        time.sleep(0.01)
    assert not app.busy and not any(s.on for s in streams), "still listening"
    return core.GROQ.got


def test_dictation():
    Stream.sound = speech(9000)
    got = hold(0.5)
    assert typed == ["Hello. "] and pill == ["show", "hide"]
    assert [how for how, *_ in got] == ["streamed"], "the voice is sent while talking"
    assert got[0][1].startswith(Stream.sound[:6400]), "nothing is missing at the start"
    assert core.load_history()[0]["text"] == "Hello."


def test_shortcuts_are_left_alone():
    assert hold(0.0, "t") == [] and not typed and not pill


class KeyCode:
    """As in pynput: a letter key is known by what it writes, which changes with Shift."""

    def __init__(self, char, vk):
        self.char, self.vk = char, vk


def test_a_capital_letter_does_not_block_the_shortcut():
    Listener.press("shift")
    Listener.press(KeyCode("A", 65))
    Listener.release("shift")
    Listener.release(KeyCode("a", 65))  # Shift was let go first
    hold(0.4)
    assert typed == ["Hello. "]


def test_a_lost_release_does_not_block_the_shortcut():
    before, yap.is_down = yap.is_down, lambda key: key != 76
    try:
        Listener.press(KeyCode("l", 76))  # Win+L: the lock screen gets the release
        hold(0.4)
    finally:
        yap.is_down = before
    assert typed == ["Hello. "]


def test_first_start_listens_while_the_window_is_open():
    """The window has a box to try yap, so the shortcut must work as soon as the key is saved."""
    steps, first = [], yap.App(type("R", (), {"after": lambda _s, _ms, call: steps.append("wait"),
                                             "destroy": lambda _s: steps.append("quit")})())
    first.start_hotkey_listener = lambda: steps.append("listen")
    first.window = type("W", (), {"poll": lambda _s: None})()
    key = yap.CFG.pop("groq_api_key")
    try:
        first.begin()
        assert steps == ["wait"]
        yap.CFG["groq_api_key"] = key
        first.begin()
        assert steps == ["wait", "listen"]
        yap.CFG["groq_api_key"] = ""
        first.window = None
        first.begin()
        assert steps[-1] == "quit"
    finally:
        yap.CFG["groq_api_key"] = key


def test_alt_tidies_up_only_that_dictation():
    asked, transcribe = [], core.transcribe
    core.transcribe = lambda pcm, cfg, **_k: asked.append(cfg["use_llm"]) or ""
    yap.CFG["tidy_key"] = True
    try:
        hold(0.1)
        hold(0.1, "alt_l")  # pressed while talking
        Listener.press("alt_l")
        hold(0.1)
        Listener.release("alt_l")
        hold(0.1)
        assert asked == [False, True, True, False]
    finally:
        core.transcribe, yap.CFG["tidy_key"] = transcribe, False
    hold(0.0, "alt_l")
    assert not typed and not pill, "switched off, it's a shortcut like any other"


def test_bluetooth_headsets_wait_for_the_real_start():
    Stream.name = "AirPods Pro"
    hold(0.0, "t")
    assert not streams
    hold(0.4)
    Stream.name = "Built-in Microphone"
    assert typed == ["Hello. "]


def test_esc_cancels():
    assert hold(0.4, "esc") == [] and not typed and pill == ["show", "hide"]


def test_a_changed_headset_is_found_again():
    Stream.broken = 1
    hold(0.4)
    assert typed == ["Hello. "]


def test_problems_are_explained():
    Stream.broken = 2
    hold(0.3)
    assert pill[-1] == "No microphone found" and not typed
    Stream.sound = bytes(64000)
    hold(0.3)
    assert pill[-1] == "Your microphone is silent or muted"
    Stream.sound = speech(9000)
    transcribe, core.transcribe = core.transcribe, lambda *_a, **_k: 1 / 0
    hold(0.3)
    core.transcribe = transcribe
    assert pill[-1] == "Something went wrong, try again"
    hold(0.4)
    assert typed == ["Hello. "], "and it works again afterwards"


def test_lists_are_typed_without_sending():
    typed.clear()
    app.type_text("To buy:\n1) Milk")
    assert typed == ["To buy:", "<enter>", "1) Milk "]


def test_page_is_complete():
    import yap_settings

    page = yap_settings.page_html()
    assert "{{" not in page.split("<script>")[0] and "__INTER__" not in page and page.count("<svg") >= 8


if __name__ == "__main__":
    failed = 0
    for name, test in [(n, t) for n, t in globals().items() if n.startswith("test_")]:
        try:
            test()
            print("ok  ", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, repr(e))
    sys.exit(bool(failed))
