#!/usr/bin/env python3
"""yap for Linux: hold Ctrl+Shift, talk, let go; the text lands where you started talking.

    yap            run in the background (normally started by systemd)
    yap --setup    open the window: history, dictionary, settings

The parts: yap_audio (microphone), whisper_core (Groq, clean-up, config), yap_local (on-device model),
yap_insert (putting text into the right field), yap_shell + extension/ (GNOME), yap_pill (the pill).
"""

import os
import sys

if "--setup" in sys.argv[1:]:
    # Fast path for the app menu: become the window before loading GTK, evdev or numpy.
    _settings = os.path.join(os.path.dirname(os.path.realpath(__file__)), "yap_settings.py")
    os.execv(sys.executable, [sys.executable, _settings, "--native"])

import select
import shutil
import signal
import subprocess
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import whisper_core as core  # noqa: E402

import evdev  # noqa: E402
from evdev import ecodes  # noqa: E402
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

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
        self.live = None
        self.recording = True
        self.waiting = not mic.frames  # no sound from the mic yet
        self.cancelled = False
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
        self.shell = yap_shell.Shell(self.pill_clicked)
        self.pill = Pill(self.shell, CFG, self.pill_clicked)
        self.inserter = yap_insert.Inserter(self.shell, self.mods_down, self._caps_lock_on)
        self._check_mic()
        self.apply_settings()

    def apply_settings(self):
        """Follow the optional extras (GTK thread)."""
        self.inserter.fields.follow(bool(CFG.get("return_to_field")))
        if not CFG.get("local_voice"):
            threading.Thread(target=yap_local.ENGINE.stop, daemon=True).start()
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
        if not CFG.get("force_local"):
            core.warm_connections(CFG)
        if CFG.get("local_voice") and yap_local.installed():
            yap_local.ENGINE.warm()
            d.live = yap_local.Live(core.dictionary_words(CFG),
                                    lambda text: d is self.current and d.recording and self.pill.words(text))
        if not d.mic.frames:  # Bluetooth headsets need a second: say so, or the first words are lost
            GLib.timeout_add(400, lambda: d is self.current and d.recording and not d.mic.frames
                             and self.pill.show("work", "Starting microphone…") or False)
        d.mic.attach(lambda frame, level: self._on_frame(d, frame, level))
        d.origin = self.inserter.origin()

    def _on_frame(self, d, frame, level):
        if d.waiting:
            d.waiting = False
            if d is self.current and d.recording:
                self.pill.show("rec")
        if d.live:
            d.live.feed(frame, level)
        if d is self.current and d.recording and len(d.mic.levels) % 2:
            quietest = min(d.mic.levels[-2:])  # a one-frame click never shows as a spike
            self.pill.level(min(1.0, quietest / 1500))

    def on_stop(self):
        d = self.current
        if d and d.recording:
            d.recording = False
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
                if d.live:
                    d.live.cancel()
                d.mic.close()
                core.log("cancelled")
                return
            t0 = time.monotonic()
            pcm = d.mic.finish()
            text = core.transcribe(pcm, CFG, self._whisper_cpp if self._has_whisper_cpp() else None,
                                   d.live.finish if d.live else None)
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
            self._show_if_newest(d, "error", self._short_error(e), 4)
        except Exception as e:  # noqa: BLE001 (never leave the pill hanging)
            core.log(f"failed: {e!r}")
            self._show_if_newest(d, "error", "Something went wrong", 3)
        finally:
            d.previous = None
            d.finished.set()
            self._check_mic()

    def _show_if_newest(self, d, state, text, seconds):
        if d is self.current:
            self.pill.show(state, text, seconds) if text else self.pill.hide()

    @staticmethod
    def _short_error(e) -> str:
        s = str(e)
        if isinstance(e, core.NoSoundError):
            return "Your microphone is silent or muted"
        if isinstance(e, core.OfflineError):
            return "You're offline"
        if "HTTP 401" in s:
            return "Groq didn't accept your key"
        if "HTTP 429" in s:
            return "Groq's free limit reached, wait a minute"
        return s if len(s) < 60 else "Couldn't transcribe that"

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
    def _whisper_cpp(wav: bytes) -> str:
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            tmp.write(wav)
            tmp.flush()
            cmd = ["whisper-cli", "-m", os.path.expanduser(CFG["model_path"]), "-f", tmp.name,
                   "-t", str(CFG["threads"]), "-nt", "-np"]
            if core.full_prompt(CFG):
                cmd += ["--prompt", core.full_prompt(CFG)]
            res = subprocess.run(cmd, capture_output=True)
        if res.returncode != 0:
            raise core.TranscriptionError(res.stderr.decode("utf-8", "replace")[-200:])
        return " ".join(res.stdout.decode("utf-8", "replace").split())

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
        return core.HoldHotkey(CFG["hotkey_hold_ms"], self.on_start, self.on_stop, needs,
                               self.on_arm, self.on_disarm)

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


def open_window(wait=True):
    script = os.path.join(os.path.dirname(os.path.realpath(__file__)), "yap_settings.py")
    try:
        (subprocess.run if wait else subprocess.Popen)([sys.executable, script, "--native"])
    except OSError as e:
        core.log(f"yap window failed: {e}")


def main():
    if "--version" in sys.argv:
        print(f"yap {core.__version__}")
        return
    if not core.single_instance():
        open_window()  # yap already runs: launching it again shows the window
        return
    if CFG.get("return_to_field"):
        yap_shell.copy_files()  # after an update
    app = App()
    threading.Thread(target=app.watch_keys_forever, daemon=True).start()
    import updater

    if core.needs_setup(CFG):
        open_window(wait=False)  # settings are picked up as soon as they are saved
    updater.start(CFG, is_busy=lambda: app.busy)
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))  # a clean exit at logout and on restart
    Gtk.main()


if __name__ == "__main__":
    main()
