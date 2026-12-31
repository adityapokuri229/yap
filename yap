#!/usr/bin/env python3
"""yap for Linux: hold Ctrl+Shift, talk, let go; the text appears where your cursor is.

    yap            run in the background (normally started by systemd)
    yap --setup    open the window

The parts: yap_audio (microphone), whisper_core (Groq, clean-up, config), yap_local (offline model),
yap_insert (typing, or returning text to where you started), yap_shell + extension/ (GNOME), yap_pill (the pill),
yap_window (the window).
"""

import os
import sys

APP = "io.github.adityapokuri229.yap"  # also in yap_shell.py and extension/
OBJECT = "/io/github/adityapokuri229/yap"

if "--setup" in sys.argv[1:]:
    # Ask the running yap to show its window: nothing to load, so it's there at once.
    token = os.environ.get("XDG_ACTIVATION_TOKEN") or os.environ.get("DESKTOP_STARTUP_ID") or ""
    token = "".join(c for c in token if c.isalnum() or c in "-_./:+=")
    ask = ["gdbus", "call", "--session", "--timeout", "4", "--dest", APP, "--object-path", OBJECT,
           "--method", "org.freedesktop.Application.Activate", "{'desktop-startup-id': <'%s'>}" % token]
    if os.spawnvp(os.P_WAIT, ask[0], ask) == 0:
        sys.exit()
    # It isn't running: start it, and show the window from here.
    os.spawnvp(os.P_WAIT, "systemctl", ["systemctl", "--user", "start", "--no-block", "yap"])
    script = os.path.join(os.path.dirname(os.path.realpath(__file__)), "yap_window.py")
    os.execv(sys.executable, [sys.executable, script])

import select
import shutil
import signal
import subprocess
import tempfile
import threading
import time

os.environ["GDK_BACKEND"] = "x11,wayland"  # the pill needs X11 to stay on top; the window opens on Wayland
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import whisper_core as core  # noqa: E402

import evdev  # noqa: E402
from evdev import ecodes  # noqa: E402
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import yap_audio  # noqa: E402
import yap_insert  # noqa: E402
import yap_local  # noqa: E402
import yap_shell  # noqa: E402
from yap_pill import Pill  # noqa: E402

CFG = core.load_config({"model_path": os.path.expanduser("~/whisper.cpp/models/ggml-small.en.bin"), "threads": 8})
KINDS = {ecodes.KEY_LEFTCTRL: "ctrl", ecodes.KEY_RIGHTCTRL: "ctrl", ecodes.KEY_LEFTSHIFT: "shift",
         ecodes.KEY_RIGHTSHIFT: "shift", ecodes.KEY_LEFTALT: "alt", ecodes.KEY_RIGHTALT: "alt",
         ecodes.KEY_LEFTMETA: "super", ecodes.KEY_RIGHTMETA: "super"}
HELD_FOR_S = 180  # how long a "click to insert" pill waits; the text stays in the history anyway


class Dictation:
    """One press of the hotkey, from the first word to the inserted text."""

    def __init__(self, mic, previous):
        self.mic, self.previous = mic, previous
        self.origin = None
        self.upload = None  # sends the voice to Groq while the user talks
        self.phrases = None  # the offline model at work, when Groq can't be reached
        self.recording = True
        self.waiting = not mic.frames  # no sound from the mic yet
        self.cancelled = False
        self.loudest = 0.0
        self.tidy = False  # Alt was held too
        self.finished = threading.Event()


class App:
    def __init__(self):
        self.mods_down = set()
        self.keyboards = {}
        self.lock = threading.Lock()
        self.early_mic = None
        self.may_open_early = False
        self.current = None  # the newest dictation
        self.held = None  # (origin, text) waiting for a click
        self.window = None
        self.network = Gio.NetworkMonitor.get_default()
        self.shell = yap_shell.Shell(self.pill_clicked)
        self.pill = Pill(self.shell, CFG, self.pill_clicked)
        self.inserter = yap_insert.Inserter(self.shell, self.mods_down, self._caps_lock_on)
        self._check_mic()
        self.apply_settings()

    def apply_settings(self):
        """Follow the optional extras (GTK thread)."""
        self.inserter.fields.follow(bool(CFG.get("return_to_field")))
        yap_local.ENGINE.idle_exit_s = yap_local.IDLE_EXIT_S * (1 if core.groq_key(CFG) else 10)  # doing all the work
        if not CFG.get("local_voice"):
            threading.Thread(target=yap_local.ENGINE.stop, daemon=True).start()
        else:  # not downloaded yet, or an update brought a new model
            yap_local.start_download()
        return False

    def _reload(self):
        if core.reload_config(CFG):
            GLib.idle_add(self.apply_settings)

    @property
    def busy(self) -> bool:
        return bool(self.current and not self.current.finished.is_set())

    # ------------------------------------------------------------ hotkey

    def _check_mic(self):
        def check():
            self.may_open_early = not yap_audio.bluetooth_mic()

        threading.Thread(target=check, daemon=True).start()

    def on_arm(self):
        """The keys are down but may still turn into a shortcut: open the mic now so the first word isn't cut."""
        if self.may_open_early and not (self.current and self.current.recording):
            self.early_mic = yap_audio.Mic()

    def on_disarm(self):
        mic, self.early_mic = self.early_mic, None
        if mic:
            threading.Thread(target=mic.close, daemon=True).start()

    def on_start(self):
        self._reload()
        mic, self.early_mic = self.early_mic or yap_audio.Mic(), None
        d = self.current = Dictation(mic, self.current)
        self.held = None
        self.pill.show("rec")
        core.log("recording")
        if core.groq_key(CFG) and self.network.get_network_available():
            core.warm_connections(CFG, on_offline=lambda: self._go_offline(d))
            d.upload = core.Upload(CFG)
            d.mic.attach(d.upload.feed)
        else:
            self._go_offline(d)
        if not d.mic.frames:  # Bluetooth headsets need a second: say so, or the first words are lost
            GLib.timeout_add(400, lambda: d is self.current and d.recording and not d.mic.frames
                             and self.pill.show("work", "Starting microphone…") or False)
        d.mic.attach(lambda frame, level: self._on_frame(d, frame, level))
        d.origin = self.inserter.origin()

    @staticmethod
    def _has_offline_model() -> bool:
        return bool(CFG.get("local_voice")) and yap_local.installed()

    def _go_offline(self, d):
        """Groq can't be reached: let the offline model start on what has been said so far."""
        if d.recording and self._has_offline_model():
            core.log("working without internet")
            yap_local.ENGINE.warm()
            phrases = yap_local.Phrases()
            d.mic.attach(phrases.feed)
            d.phrases = phrases

    def _backup(self, d, pcm):
        """What transcribes when Groq can't, or None."""
        if d.phrases:
            return d.phrases.finish
        if self._has_offline_model():
            return lambda: yap_local.join([yap_local.ENGINE.run(pcm)])
        if self._has_whisper_cpp():
            return lambda: self._whisper_cpp(pcm)
        return None

    def _on_frame(self, d, frame, level):
        if d.waiting:
            d.waiting = False
            if d is self.current and d.recording:
                self.pill.show("rec")
        if d is self.current and d.recording and len(d.mic.levels) % 2:
            quietest = min(d.mic.levels[-2:])  # a one-frame click never shows as a spike
            d.loudest = max(d.loudest, quietest)
            self.pill.level(min(1.0, quietest / min(1500, max(150, d.loudest * 1.3))))  # soft voices move it too

    def on_stop(self):
        d = self.current
        if d and d.recording:
            d.recording = False
            d.tidy = self.hotkey.with_extra
            self.pill.show("work")
            threading.Thread(target=self._finish, args=(d,), daemon=True).start()

    def on_cancel(self):
        d = self.current
        if d and d.recording:
            d.recording, d.cancelled = False, True
            self.pill.hide()
            threading.Thread(target=self._finish, args=(d,), daemon=True).start()

    # ------------------------------------------------------------ after the recording

    def _finish(self, d):
        try:
            if d.cancelled:
                d.mic.close()
                if d.phrases:
                    d.phrases.cancel()
                core.log("cancelled")
                return
            t0 = time.monotonic()
            pcm = d.mic.finish()
            if not core.groq_key(CFG) and CFG.get("local_voice") and not yap_local.installed():
                raise core.TranscriptionError(f"Voice model downloading, {yap_local.progress()['percent']}%")
            text = core.transcribe(pcm, {**CFG, "use_llm": CFG.get("use_llm") or d.tidy}, self._backup(d, pcm), offline=bool(d.phrases), upload=d.upload)
            if not text:
                long_enough = len(pcm) > core.BYTES_PER_SEC * 0.6
                self._show_if_newest(d, "note", "Didn't catch that" if long_enough else "", 1.3)
                return
            if d.previous:
                d.previous.finished.wait(20)  # two quick dictations: keep them in order
            self._deliver(d, text)
            core.log(f"done {(time.monotonic() - t0) * 1000:.0f} ms after release")
        except core.TranscriptionError as e:
            core.log(str(e))
            self._show_if_newest(d, "error", core.short_error(e), 4)
        except Exception as e:  # noqa: BLE001 (never leave the pill hanging)
            core.log(f"failed: {e!r}")
            self._show_if_newest(d, "error", "Something went wrong", 3)
        finally:
            if d.upload:
                d.upload.cancel()
            d.previous = None
            d.finished.set()
            self._check_mic()

    def _show_if_newest(self, d, state, text, seconds):
        if d is self.current:
            self.pill.show(state, text, seconds) if text else self.pill.hide()

    def _deliver(self, d, text):
        if CFG.get("keep_history", True):
            core.add_history(text, d.origin.app if d.origin else "")
        if CFG.get("copy_to_clipboard"):
            self.copy(text)
        if self.inserter.deliver(d.origin, text):
            if d is self.current:
                self.pill.hide()
        elif d is self.current:
            self._hold(d.origin, text)

    def _hold(self, origin, text):
        core.log("the app refused text in the background; waiting for a click")
        self.held = (origin, text)
        self.pill.show("ready", "Click to insert", HELD_FOR_S)

    def pill_clicked(self, button):
        """Left click inserts the waiting text, any other button dismisses it."""
        held, self.held = self.held, None
        if not held:
            return
        if button != 1:
            self.pill.hide()
            return

        def insert():
            if self.inserter.deliver_on_click(*held):
                self.pill.hide()
            elif not self.busy:
                self._hold(*held)

        threading.Thread(target=insert, daemon=True).start()

    def copy(self, text):
        text = core.plain_punctuation(text)
        if self.shell.ready:
            self.shell.copy(text)
            return

        # Not wl-copy: on GNOME it takes keyboard focus for ~0.1 s, so the first letters typed get lost.
        def gtk_copy():
            clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clip.set_text(text, -1)
            clip.store()

        GLib.idle_add(gtk_copy)

    # ------------------------------------------------------------ whisper.cpp (older offline engine)

    @staticmethod
    def _has_whisper_cpp() -> bool:
        return bool(shutil.which("whisper-cli")) and os.path.exists(os.path.expanduser(CFG["model_path"]))

    @staticmethod
    def _whisper_cpp(pcm: bytes) -> str:
        prompt = core.full_prompt(CFG)
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            tmp.write(core.to_wav(core.boost_quiet(pcm) + bytes(core.BYTES_PER_SEC // 2)))
            tmp.flush()
            cmd = ["whisper-cli", "-m", os.path.expanduser(CFG["model_path"]), "-f", tmp.name,
                   "-t", str(CFG["threads"]), "-nt", "-np"]
            if prompt:
                cmd += ["--prompt", prompt]
            res = subprocess.run(cmd, capture_output=True)
        if res.returncode != 0:
            raise core.TranscriptionError(res.stderr.decode("utf-8", "replace")[-200:])
        return core.clean_whisper(" ".join(res.stdout.decode("utf-8", "replace").split()), pcm, prompt)

    # ------------------------------------------------------------ keyboard

    def _caps_lock_on(self) -> bool:
        for dev in list(self.keyboards.values()):
            try:
                if ecodes.LED_CAPSL in dev.leds():
                    return True
            except OSError:
                continue
        return False

    @staticmethod
    def _open_keyboards(known: dict) -> dict:
        """Open every key-capable input device not yet watched (skips our ydotool device)."""
        paths = {d.path for d in known.values()}
        for path in evdev.list_devices():
            if path in paths:
                continue
            try:
                dev = evdev.InputDevice(path)
                if ecodes.EV_KEY in dev.capabilities() and "ydotool" not in dev.name.lower():
                    known[dev.fd] = dev
                else:
                    dev.close()
            except OSError:
                pass  # vanished or unreadable; try again on the next rescan
        return known

    def _make_hotkey(self):
        needs = core.HOTKEYS.get(CFG.get("hotkey"), core.HOTKEYS["ctrl+shift"])
        self.hotkey = core.HoldHotkey(CFG["hotkey_hold_ms"], self.on_start, self.on_stop, needs,
                                      self.on_arm, self.on_disarm, core.tidy_key(CFG))
        return self.hotkey

    def watch_keys(self):
        name, hotkey = CFG.get("hotkey"), self._make_hotkey()
        fd_map = self.keyboards = self._open_keyboards({})
        if not fd_map:
            core.log("No readable input devices. Add your user to the 'input' group.")
        last_scan = time.monotonic()

        while True:
            # Devices come and go (Bluetooth headsets, USB keyboards, docks), and settings change:
            # look every 2 s and drop any device that disappears.
            if time.monotonic() - last_scan > 2:
                self._open_keyboards(fd_map)
                self._reload()
                if CFG.get("hotkey") != name and not hotkey.down:
                    name, hotkey = CFG.get("hotkey"), self._make_hotkey()
                hotkey.set_extra(core.tidy_key(CFG))
                last_scan = time.monotonic()
            r, _, _ = select.select(list(fd_map), [], [], 2)
            for fd in r:
                dev = fd_map.get(fd)
                if dev is None:
                    continue
                try:
                    events = list(dev.read())
                except OSError:
                    core.log(f"input device removed: {dev.name}")
                    fd_map.pop(fd, None)
                    try:
                        dev.close()
                    except OSError:
                        pass
                    continue
                for event in events:
                    if event.type == ecodes.EV_KEY and event.value != 2:  # not auto-repeat
                        self._on_key(hotkey, event.code, bool(event.value))

    def _on_key(self, hotkey, code, down):
        if down and code == ecodes.KEY_ESC:
            self.on_cancel()
        if code in KINDS:  # typing waits until all of these are released
            (self.mods_down.add if down else self.mods_down.discard)(code)
        kind = KINDS.get(code, "other")
        if code == ecodes.KEY_RIGHTCTRL and "rctrl" in hotkey.needs:
            kind = "rctrl"
        (hotkey.press if down else hotkey.release)(kind)

    def watch_keys_forever(self):
        """If the listener ever crashes, exit so systemd restarts the whole app."""
        try:
            self.watch_keys()
        except Exception as e:  # noqa: BLE001
            core.log(f"hotkey listener crashed: {e!r}; exiting so systemd restarts it")
            os._exit(1)


    # ------------------------------------------------------------ the window

    def open_window(self, token=""):
        """GTK thread. Opens here rather than in a new process, so it appears right away."""
        if self.window is None:
            import yap_window

            self.window = yap_window.YapWindow(self._window_display(), self._reload)
            self.window.connect("destroy", lambda _w: setattr(self, "window", None))
        self.window.open(token)
        return False

    def prepare_window(self):
        """A little after login, while nothing is going on."""
        if self.busy:
            return True  # try again later
        if self.window is None:
            import yap_window

            yap_window.prepare(self._window_display())
        return False

    @staticmethod
    def _window_display():
        """A Wayland connection next to the pill's X11 one: a sharp window, and GNOME gives it the focus."""
        displays = Gdk.DisplayManager.get().list_displays()
        name = os.environ.get("WAYLAND_DISPLAY")
        wayland = next((d for d in displays if d.get_name() == name), None)
        return wayland or (Gdk.Display.open(name) if name else None) or Gdk.Display.get_default()

    def serve_window(self, bus):
        """Answer `yap --setup` and the app menu."""
        iface = Gio.DBusNodeInfo.new_for_xml(
            '<node><interface name="org.freedesktop.Application"><method name="Activate">'
            '<arg type="a{sv}" direction="in"/></method></interface></node>').interfaces[0]

        def called(_bus, _sender, _path, _iface, _method, args, invocation):
            invocation.return_value(None)
            self.open_window(args.unpack()[0].get("desktop-startup-id", ""))

        bus.register_object(OBJECT, iface, called, None, None)


def main():
    if "--version" in sys.argv:
        print(f"yap {core.__version__}")
        return
    if not core.single_instance():
        os.execv(sys.executable, [sys.executable, os.path.realpath(__file__), "--setup"])  # already running
    if CFG.get("return_to_field"):
        yap_shell.copy_files()  # after an update
    app = App()
    app.serve_window(app.shell.bus)
    threading.Thread(target=app.watch_keys_forever, daemon=True).start()
    import updater

    if core.needs_setup(CFG):
        GLib.idle_add(app.open_window)
    else:
        GLib.timeout_add_seconds(15, app.prepare_window)
    updater.start(is_busy=lambda: app.busy)
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))  # a clean exit at logout and on restart
    Gtk.main()


if __name__ == "__main__":
    if "--self-test" in sys.argv:  # the updater asks a new version whether it starts here
        import updater  # noqa: F401
        import yap_voice
        import yap_window  # noqa: F401

        yap_voice.anyone(bytes(core.BYTES_PER_SEC))

        print(f"yap {core.__version__}")
    else:
        main()
