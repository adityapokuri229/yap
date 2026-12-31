"""macOS only: hold the real keys and see whether the text arrives in TextEdit. Used by .github/workflows/check.yml

`app` runs yap with a made-up microphone and answer; without it, this presses the keys and reads the document.
"""

import os
import subprocess
import sys
import time

LOG = "/tmp/yap-mac-keys.log"
TEXT = "Hello from yap. It's 5 PM\nSecond line"


def app():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    out = open(LOG, "a", buffering=1)
    sys.stdout = sys.stderr = out
    import faulthandler
    faulthandler.enable(out)
    import HIServices
    import Quartz
    import whisper_core as core

    core.load_config = lambda *a, **k: {**core.BASE_CONFIG, "groq_api_key": "gsk_test", "use_llm": False,
                                        "keep_history": False, "hotkey_hold_ms": 150, "bar_count": 8, "width": 88, "height": 26}
    core.reload_config = lambda cfg: None
    core.transcribe = lambda *a, **k: TEXT
    core.warm_connections = lambda cfg: None
    core.log = lambda *a: print("log:", *a)
    import yap

    class Mic:
        def __init__(self):
            self.error, self.cancelled = None, False

        bluetooth = staticmethod(lambda: False)

        def attach(self, listener):
            print("recording")
            listener(b"\1\2" * 320)

        def close(self):
            return b""

    yap.Mic = Mic
    message = yap.WaveformPill.message
    yap.WaveformPill.message = lambda self, text: (print("pill:", text), message(self, text))
    print("started", sys.argv[1:], "accessibility", HIServices.AXIsProcessTrusted(), "listen", Quartz.CGPreflightListenEventAccess(),
          "post", Quartz.CGPreflightPostEventAccess())
    root = yap.tk.Tk()
    a = yap.App(root)
    typed = a.type_text
    a.type_text = lambda text: (print("typing"), typed(text), print("typed"))
    a.begin()
    root.mainloop()


def front():
    asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
    return subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True).stdout.strip()


def press(why, arrives=True):
    from pynput.keyboard import Controller, Key

    path = f"/tmp/yap-{time.time():.0f}.txt"
    open(path, "w").close()
    subprocess.run(["open", "-a", "TextEdit", path], check=True)
    for _ in range(20):
        time.sleep(0.5)
        if "TextEdit" in front():
            break
    time.sleep(1)
    keys = Controller()
    for key in (Key.caps_lock, Key.caps_lock, Key.media_volume_up):  # must not end yap either
        keys.tap(key)
    with keys.pressed(Key.ctrl_l, Key.shift_l):
        time.sleep(1)
        active = front()
    time.sleep(2)
    with keys.pressed(Key.cmd):
        keys.tap("s")
    time.sleep(1)
    got = open(path).read().replace("\u2019", "'")
    copied = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout
    ok = "TextEdit" in active and (got == TEXT + " " if arrives else got == "" and copied == TEXT)
    print("ok  " if ok else "FAIL", why, "" if ok else f"\nactive {active}, document {got!r}, copied {copied!r}\n{open(LOG).read()}", flush=True)
    return ok


if __name__ == "__main__":
    if "app" in sys.argv or getattr(sys, "frozen", False):
        app()
    else:
        sys.exit(0 if press(sys.argv[1], "blocked" not in sys.argv) else 1)
