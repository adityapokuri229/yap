#!/usr/bin/env python3
"""The yap window (history, dictionary, settings): ui/settings.html in a native window.

Linux uses the system WebKitGTK through PyGObject (already needed by the app); Windows and
macOS use pywebview (the system WebView2 / WKWebView). No browser engine is bundled.
Run it with `yap --setup`, from the app menu, or `python3 yap_settings.py`.
"""

import base64
import json
import os
import shutil
import sys
import threading
import webbrowser

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, HERE)
import whisper_core as core  # noqa: E402

UI = os.path.join(HERE, "ui")
STYLES = {
    "plain": "",
    "casual": core.CASUAL_HINT,
    "hinglish": core.HINGLISH_HINT,
}
CLEANUP = {"smart": (True, True), "light": (True, False), "off": (False, False)}
SIZE = (560, 660)


def _font(name):
    with open(os.path.join(UI, name), "rb") as f:
        return "data:font/woff2;base64," + base64.b64encode(f.read()).decode()


def page_html():
    with open(os.path.join(UI, "settings.html"), encoding="utf-8") as f:
        html = f.read()
    return html.replace("__GEIST__", _font("geist-latin.woff2")).replace("__GEIST_MONO__", _font("geist-mono-latin.woff2"))


class Api:
    """Called from the page's JavaScript."""

    def __init__(self, cfg, offline_option, close, show=lambda: None):
        self.cfg, self.offline_option, self._close, self._show = cfg, offline_option, close, show
        self.linux = sys.platform.startswith("linux")

    def state(self):
        c = self.cfg
        prompt = c.get("whisper_prompt", "")
        style = next((k for k, v in STYLES.items() if v == prompt), "custom")
        clean = "off" if not c.get("use_llm") else ("smart" if c.get("intent_correction") else "light")
        return {
            "key": c.get("groq_api_key", ""),
            "mode": "offline" if c.get("force_local") else "online",
            "style": style,
            "custom": prompt if style == "custom" else "",
            "clean": clean,
            "context": c.get("llm_context", ""),
            "clip": "on" if c.get("copy_to_clipboard") else "off",
            "history": "on" if c.get("keep_history", True) else "off",
            "hotkey": c.get("hotkey") if c.get("hotkey") in core.HOTKEYS else "ctrl+shift",
            "dictionary": c.get("dictionary") or [],
            "offline_option": self.offline_option,
            "voice": "on" if c.get("local_voice") else "off",
            "voice_state": self.voice_state(),
            "back": "on" if c.get("return_to_field") else "off",
            "back_state": self.back_state(),
            "linux": self.linux,
            "first_run": core.needs_setup(c),
            "version": core.__version__,
        }

    def test_key(self, key):
        return core.check_groq_key(key) if key else "Paste a key first."

    def save(self, d):
        """Store only what changed, on top of the newest config."""
        new = {}
        if "key" in d:
            new["groq_api_key"] = d["key"]
        if "mode" in d:
            new["force_local"] = d["mode"] == "offline"
        if "style" in d:
            new["whisper_prompt"] = d.get("custom", "") if d["style"] == "custom" else STYLES.get(d["style"], "")
        if "clean" in d:
            new["use_llm"], new["intent_correction"] = CLEANUP.get(d["clean"], (True, True))
        if "context" in d:
            new["llm_context"] = d["context"]
        if "clip" in d:
            new["copy_to_clipboard"] = d["clip"] == "on"
        if "history" in d:
            new["keep_history"] = d["history"] == "on"
        if d.get("hotkey") in core.HOTKEYS:
            new["hotkey"] = d["hotkey"]
        if "dictionary" in d:
            new["dictionary"] = [{"word": str(w["word"])[:80], "sounds": str(w.get("sounds", ""))[:200]}
                                 for w in d["dictionary"][:500]]
        with self.lock:
            self.cfg = {**core.load_config(), **new}
            if self.linux and "voice" in d:
                self._switch_voice(d["voice"] == "on")
            if self.linux and "back" in d:
                self._switch_back(d["back"] == "on")
            core.save_config(self.cfg)
        return True

    lock = threading.Lock()

    def history(self):
        return core.load_history()

    def delete_history(self, t=None):
        core.delete_history(t)
        return True

    # Optional extras (Linux). Each returns None where it isn't available, which hides its switch.

    def voice_state(self):
        """Download state of the on-device voice model."""
        if not self.linux:
            return None
        import yap_local

        return yap_local.progress() if yap_local.supported() else None

    def _switch_voice(self, on):
        import yap_local

        self.cfg["local_voice"] = on
        yap_local.start_download() if on else yap_local.stop_download()

    def voice_remove(self):
        import yap_local

        yap_local.remove()
        return self.voice_state()

    def back_state(self):
        """"off", "waiting" (GNOME loads the extension at the next login) or "ready"."""
        try:
            import yap_shell

            if not self.linux or not yap_shell.on_gnome():
                return None
            return "off" if not self.cfg.get("return_to_field") else "ready" if yap_shell.running() else "waiting"
        except Exception:  # noqa: BLE001 (no session bus or no GNOME schemas)
            return None

    def _switch_back(self, on):
        import yap_shell

        self.cfg["return_to_field"] = on
        yap_shell.turn_on(self.cfg) if on else yap_shell.turn_off(self.cfg)

    def open_url(self, url):
        if url.startswith("https://"):
            webbrowser.open(url)

    def ready(self):
        """The page has drawn the user's settings: now show the window (no empty flash)."""
        self._show()

    def close(self):
        self._close()


def _icon():
    return os.path.join(UI, "icon.png")


def _run_gtk(html, make_api):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")  # else Gdk 4 may load first and clash with GTK 3
    for v in ("4.1", "4.0"):
        try:
            gi.require_version("WebKit2", v)
            break
        except ValueError:
            continue
    from gi.repository import Gtk  # noqa: I001 (GTK 3 first)
    from gi.repository import Gdk, GLib, WebKit2

    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)  # dark title bar
    GLib.set_prgname("yap")  # matches StartupWMClass in yap.desktop, so the menu icon is used
    win = Gtk.Window(title="yap")
    # Stay well below the screen size: GNOME maximizes windows that nearly fill it. The page scrolls.
    width, height = SIZE
    display = Gdk.Display.get_default()
    monitor = display.get_primary_monitor() or display.get_monitor(0) if display else None
    if monitor:
        area = monitor.get_workarea()
        height = min(height, int(area.height * 0.8))
        width = min(width, int(area.width * 0.8))
    win.set_default_size(width, height)
    win.set_size_request(380, 420)
    win.set_position(Gtk.WindowPosition.CENTER)
    if os.path.exists(_icon()):
        win.set_icon_from_file(_icon())
    shown = []

    def show():
        if not shown:
            shown.append(1)
            win.show_all()
            win.present()
        return False

    api = make_api(lambda: GLib.idle_add(win.destroy), lambda: GLib.idle_add(show))
    GLib.timeout_add(4000, show)  # never stay invisible if the page fails to report in

    ucm = WebKit2.UserContentManager()
    view = WebKit2.WebView.new_with_user_content_manager(ucm)
    view.set_background_color(Gdk.RGBA(0.031, 0.035, 0.039, 1))
    settings = view.get_settings()
    settings.set_enable_developer_extras(False)
    try:  # GPU compositing shows blank/garbled frames while it starts up on Wayland; a form doesn't need it
        settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
    except (AttributeError, TypeError):
        pass
    view.connect("context-menu", lambda *_: True)  # no "Reload / Inspect" menu

    def js(code):
        if hasattr(view, "evaluate_javascript"):  # WebKitGTK 2.40+
            view.evaluate_javascript(code, -1, None, None, None, None, None)
        else:
            view.run_javascript(code, None, None, None)

    def reply(call_id, value):
        js(f"window.__reply({call_id}, {json.dumps(value)})")
        return False

    def on_message(_ucm, result):
        js = result.get_js_value() if hasattr(result, "get_js_value") else result
        msg = json.loads(js.to_string())

        def work():
            value = getattr(api, msg["method"])(*msg["args"])
            GLib.idle_add(reply, msg["id"], value)

        threading.Thread(target=work, daemon=True).start()

    ucm.connect("script-message-received::yap", on_message)
    ucm.register_script_message_handler("yap")
    view.connect("load-changed", lambda _v, ev: ev == WebKit2.LoadEvent.FINISHED and js("window.__start()"))
    view.load_html(html, "file:///")
    win.add(view)
    win.connect("destroy", Gtk.main_quit)
    view.show()
    win.realize()  # build it off-screen; show() maps it once the form is filled in (fastest to usable)
    Gtk.main()
    return api


def _run_webview(html, make_api):
    import webview

    holder = {}
    api = make_api(lambda: holder["w"].destroy(), lambda: holder["w"].show())
    width, height = SIZE
    try:
        screen = webview.screens[0]
        width, height = min(width, int(screen.width * 0.8)), min(height, int(screen.height * 0.8))
    except Exception:  # noqa: BLE001 (screen info unavailable: keep the default size)
        pass
    holder["w"] = webview.create_window("yap", html=html, js_api=api, width=width, height=height,
                                        min_size=(380, 420), background_color="#08090a",
                                        hidden=True)
    webview.start()
    return api


def run_settings(cfg=None, offline_option=None):
    """Show the window until it is closed; returns True once yap has what it needs."""
    cfg = core.load_config() if cfg is None else cfg
    if offline_option is None:
        offline_option = sys.platform.startswith("linux") and bool(shutil.which("whisper-cli"))
    html = page_html()

    def make_api(close, show=lambda: None):
        return Api(cfg, offline_option, close, show)

    runner = _run_gtk if sys.platform.startswith("linux") else _run_webview
    return not core.needs_setup(runner(html, make_api).cfg)


if __name__ == "__main__":
    sys.exit(0 if run_settings() else 1)
