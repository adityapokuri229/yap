"""Windows only: start yap like a new user and press real keys. python tests/windows_keys.py

There is no microphone on the build computer, so "No microphone found" in the log means that the shortcut worked.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time

from pynput.keyboard import Controller, Key

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
keys, lines = Controller(), []


def dictate(why, *more):
    before = len(lines)
    with keys.pressed(*more, Key.ctrl_l, Key.shift_l):
        time.sleep(1)
    for _ in range(50):
        if any("microphone" in x.lower() or "skipped" in x for x in lines[before:]):
            print("ok  ", why, flush=True)
            time.sleep(1)
            return
        time.sleep(0.1)
    sys.exit(f"FAIL {why}: nothing happened\n{''.join(lines)}")


home = tempfile.mkdtemp()
app = subprocess.Popen([sys.executable, os.path.join(ROOT, "yap.py")], stderr=subprocess.PIPE, text=True,
                       env={**os.environ, "HOME": home, "USERPROFILE": home, "PYTHONUTF8": "1"})
threading.Thread(target=lambda: [lines.append(x) for x in app.stderr], daemon=True).start()
try:
    time.sleep(8)
    assert app.poll() is None, "yap ended: " + "".join(lines)
    config = os.path.join(home, ".config", "yap", "config.json")
    with open(config, encoding="utf-8") as f:
        settings = json.load(f)
    with open(config, "w", encoding="utf-8") as f:
        json.dump({**settings, "groq_api_key": "gsk_test"}, f)  # what the window does with a pasted key
    time.sleep(2)
    dictate("the shortcut works while the first window is open")
    keys.press(Key.shift_l)
    keys.press("h")
    keys.release(Key.shift_l)
    keys.release("h")
    dictate("and after a capital letter")
    keys.press(Key.ctrl_l)
    keys.press("c")
    keys.release(Key.ctrl_l)
    keys.release("c")
    dictate("and after Ctrl+C")
    with open(config, "w", encoding="utf-8") as f:
        json.dump({**settings, "groq_api_key": "gsk_test", "use_llm": False, "tidy_key": True}, f)
    dictate("and with Alt, once that is switched on", Key.alt_l)
    dictate("and without Alt again")
finally:
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)
