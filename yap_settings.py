"""What the yap window can show and change, shared by every platform, plus the Windows/macOS window.

Linux draws a native GTK window (yap_window.py). Windows and macOS show ui/settings.html through pywebview (the
system WebView2 / WKWebView). Every change is saved right away; the running app notices the new config file.
"""

import base64
import html
import os
import re
import sys
import threading
import time
import webbrowser

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, HERE)
import whisper_core as core  # noqa: E402

UI = os.path.join(HERE, "ui")
SIZE = (440, 600)
KEYS_URL = "https://console.groq.com/keys"
ABOUT = {  # what each switch does, shown while the pointer rests on its row
    "tidy": "Removes um and uh, fixes slips (\"7, no, 8\" becomes 8) and turns spoken lists into real ones.",
    "alt": "Hold it as well while you talk, and only that dictation is tidied up. Without it, your words are typed as you said them.",
    "casual": "Keeps slang and Hinglish the way you say it.",
    "clipboard": "Copies every dictation too, as well as typing it.",
    "back": "Switch tabs or windows while you talk: the text still goes to the field you started in.",
    "groq": "Turns your voice into text in its cloud. The fastest and most accurate way. Off: nothing you say leaves this "
            "computer.",
    "offline": "A voice model on this computer takes over whenever Groq can't. 500 MB.",
    "history": "Kept in a file on this computer that only you can read.",
}


class Settings:
    """Reads and writes the config. The window never needs to know the config's keys."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cfg = core.load_config()
        self.linux = sys.platform.startswith("linux")
        self.hint = self.cfg.get("whisper_prompt", "")  # so "Casual speech" off and on keeps a custom one

    def state(self) -> dict:
        c = self.cfg = core.load_config()
        return {
            "groq": bool(core.groq_key(c)),
            "has_key": bool(c.get("groq_api_key", "").strip()),
            "tidy": bool(c.get("use_llm")),
            "alt": bool(c.get("tidy_key")) and not c.get("use_llm"),
            "casual": bool(c.get("whisper_prompt", "").strip()),
            "clipboard": bool(c.get("copy_to_clipboard")),
            "history": bool(c.get("keep_history", True)),
            "hotkey": c.get("hotkey") if c.get("hotkey") in core.HOTKEYS else "ctrl+shift",
            "words": c.get("dictionary") or [],
            "offline": bool(c.get("local_voice")),
            "back": bool(c.get("return_to_field")),
            "needs_setup": core.needs_setup(c),
            "version": core.__version__,
        }

    def set(self, name, value):
        """Change one thing and save."""
        with self.lock:
            c = self.cfg = core.load_config()
            if name == "key":
                c["groq_api_key"], c["force_local"] = value.strip(), False
            elif name == "groq" and self.linux:
                # Off: never contact Groq. Then the model on this computer has to be on.
                c["force_local"] = not value
                if not value and not c.get("local_voice"):
                    self._offline(c, True)
            elif name == "tidy":
                c["use_llm"] = value
                if value:
                    c["intent_correction"], c["tidy_key"] = True, False
            elif name == "alt":  # instead of "always": both on would leave nothing for the key to do
                c["tidy_key"] = value
                if value:
                    c["intent_correction"], c["use_llm"] = True, False
            elif name == "casual":
                self.hint = c.get("whisper_prompt", "") or self.hint
                c["whisper_prompt"] = (self.hint or core.CASUAL_HINT) if value else ""
            elif name == "clipboard":
                c["copy_to_clipboard"] = value
            elif name == "history":
                c["keep_history"] = value
            elif name == "hotkey" and value in core.HOTKEYS:
                c["hotkey"] = value
            elif name == "words":
                c["dictionary"] = [{"word": str(w["word"])[:80], "sounds": str(w.get("sounds", ""))[:200]}
                                   for w in value[:500]]
            elif name == "offline" and self.linux:
                if value or core.groq_key(c):  # one of the two has to listen
                    self._offline(c, value)
            elif name == "back" and self.linux:
                import yap_shell

                c["return_to_field"] = value
                yap_shell.turn_on(c) if value else yap_shell.turn_off(c)
            core.save_config(c)
        return True

    @staticmethod
    def _offline(c, on):
        import yap_local

        c["local_voice"] = on
        yap_local.start_download() if on else yap_local.stop_download()

    @staticmethod
    def check_key(key: str) -> str:
        """"" if the key works, else what's wrong."""
        return core.check_groq_key(key.strip()) if key.strip() else "Paste your key first."

    @staticmethod
    def history() -> list:
        return core.load_history()

    @staticmethod
    def delete_history(t=None):
        core.delete_history(t)
        return True


class Api(Settings):
    """What the page in ui/settings.html may call (Windows, macOS)."""

    def __init__(self):
        super().__init__()
        self._window = None

    def open_keys_page(self):
        webbrowser.open(KEYS_URL)

    def ready(self):
        """The page has drawn the user's settings: now show the window (no empty flash)."""
        self._window.show()


def page_html() -> str:
    """The page as one string: icons, explanations and the font are filled in, so nothing else has to be loaded."""
    def read(*path):
        with open(os.path.join(UI, *path), "rb") as f:
            return f.read()

    def fill(match):
        kind, name = match.groups()
        if kind == "about":
            return html.escape(ABOUT[name])
        return " ".join(read("icons", f"yap-{name}.svg").decode().replace("#ffffff", "currentColor").split())

    alt = "Option" if sys.platform == "darwin" else "Alt"
    page = re.sub(r"\{\{(icon|about):(\w+)\}\}", fill, read("settings.html").decode().replace("{{alt}}", alt))
    return page.replace("__INTER__", "data:font/ttf;base64," + base64.b64encode(read("inter.ttf")).decode())


def _let_macos_quit():
    """macOS ends an app's event loop only when one more event arrives, so send one after the window has closed.

    Without it the process stays, unseen, until the mouse moves.
    """
    from AppKit import NSApp, NSEvent
    from PyObjCTools import AppHelper

    make = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_
    AppHelper.callAfter(lambda: NSApp.postEvent_atStart_(make(15, (0, 0), 0, 0, 0, None, 0, 0, 0), True))  # 15: our own


def run_settings(test=False) -> bool:
    """Windows/macOS: show the window until it is closed. True once yap has what it needs.

    `test` closes it as soon as the page has drawn itself (the release workflow opens the real window this way).
    """
    import webview

    drawn = threading.Event()

    class TestApi(Api):
        def ready(self):
            super().ready()
            drawn.set()
            # After a moment for a picture, and not from here: the page still waits for this call to return.
            closing = threading.Timer(6, self._window.destroy)
            closing.daemon = True
            closing.start()

    api = TestApi() if test else Api()
    width, height = SIZE[0], 567  # fewer rows than on Linux
    try:
        height = min(height, int(webview.screens[0].height * 0.85))
    except Exception:  # noqa: BLE001 (screen info unavailable: keep the default size)
        pass
    api._window = webview.create_window("yap", html=page_html(), js_api=api, width=width, height=height,
                                        min_size=(380, 480), background_color="#08090a", hidden=True)
    if sys.platform == "darwin":
        api._window.events.closed += _let_macos_quit
    if test:
        threading.Timer(60, lambda: drawn.is_set() or os._exit(1)).start()
    webview.start()
    return drawn.is_set() if test else not core.needs_setup(core.load_config())


if __name__ == "__main__":
    sys.exit(0 if run_settings() else 1)
