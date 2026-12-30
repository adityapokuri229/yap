"""What the yap window can show and change, shared by every platform, plus the Windows/macOS window.

Linux draws a native GTK window (yap_window.py). Windows and macOS show ui/settings.html through pywebview (the
system WebView2 / WKWebView). Every change is saved right away; the running app notices the new config file.
"""

import base64
import os
import sys
import threading
import webbrowser

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, HERE)
import whisper_core as core  # noqa: E402

UI = os.path.join(HERE, "ui")
SIZE = (440, 660)
KEYS_URL = "https://console.groq.com/keys"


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
            "key": core.groq_key(c),
            "tidy": bool(c.get("use_llm")),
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
            elif name == "tidy":
                c["use_llm"] = value
                if value:
                    c["intent_correction"] = True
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
                import yap_local

                c["local_voice"] = value
                yap_local.start_download() if value else yap_local.stop_download()
            elif name == "back" and self.linux:
                import yap_shell

                c["return_to_field"] = value
                yap_shell.turn_on(c) if value else yap_shell.turn_off(c)
            core.save_config(c)
        return True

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
    with open(os.path.join(UI, "settings.html"), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(UI, "geist.ttf"), "rb") as f:
        return html.replace("__GEIST__", "data:font/ttf;base64," + base64.b64encode(f.read()).decode())


def run_settings() -> bool:
    """Windows/macOS: show the window until it is closed. True once yap has what it needs."""
    import webview

    api = Api()
    width, height = SIZE
    try:
        height = min(height, int(webview.screens[0].height * 0.85))
    except Exception:  # noqa: BLE001 (screen info unavailable: keep the default size)
        pass
    api._window = webview.create_window("yap", html=page_html(), js_api=api, width=width, height=height,
                                        min_size=(380, 480), background_color="#08090a", hidden=True)
    webview.start()
    return not core.needs_setup(core.load_config())


if __name__ == "__main__":
    sys.exit(0 if run_settings() else 1)
