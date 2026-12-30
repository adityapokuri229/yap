"""Talks to yap's GNOME Shell extension (extension/), and installs it."""

import filecmp
import json
import os
import shutil
import threading
import time

from gi.repository import Gio, GLib

import whisper_core as core

APP = "io.github.adityapokuri229.yap"
NAME = APP + ".Shell"
PATH = "/io/github/adityapokuri229/yap/Shell"
UUID = "yap@adityapokuri229.github.io"
SRC = os.path.join(os.path.dirname(os.path.realpath(__file__)), "extension")
DEST = os.path.expanduser(f"~/.local/share/gnome-shell/extensions/{UUID}")


def on_gnome() -> bool:
    return "gnome" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower()


class Shell:
    """`ready` is True while the extension is running. Methods may be called from any thread."""

    def __init__(self, on_click):
        self.ready = self.running = False
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        # The extension only answers the owner of this name.
        Gio.bus_own_name_on_connection(self.bus, APP, Gio.BusNameOwnerFlags.REPLACE, None, None)
        Gio.bus_watch_name_on_connection(self.bus, NAME, Gio.BusNameWatcherFlags.NONE,
                                         self._appeared, self._vanished)
        self.bus.signal_subscribe(NAME, NAME, "Clicked", PATH, None, Gio.DBusSignalFlags.NONE,
                                  lambda *a: on_click(a[5].unpack()[0]))

    def _appeared(self, *_):
        self.running = True
        threading.Thread(target=self._connect, daemon=True).start()

    def _connect(self):
        # It learns who we are a moment after we take our name, and GNOME is busy during login: keep trying.
        while self.running and not self.ready:
            self.ready = self._call("Version") is not None
            time.sleep(0.2)
        if self.ready:
            core.log("GNOME extension connected")

    def _vanished(self, *_):
        self.running = self.ready = False

    def _call(self, method, signature=None, *args):
        try:
            out = self.bus.call_sync(NAME, PATH, NAME, method, GLib.Variant(signature, args) if signature else None,
                                     None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None).unpack()
            return out[0] if out else True
        except GLib.Error as e:
            if self.ready:
                core.log(f"extension: {method} failed: {e.message}")
            return None

    def _send(self, method, signature=None, *args):
        self.bus.call(NAME, PATH, NAME, method, GLib.Variant(signature, args) if signature else None,
                      None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None, None)

    def focused(self) -> dict:
        return json.loads(self._call("Focused") or "{}")

    def activate(self, window_id) -> bool:
        return bool(self._call("Activate", "(t)", window_id))

    def commit(self, text) -> bool:
        return bool(self._call("Commit", "(s)", text))

    def line_break(self):
        self._call("LineBreak")

    def copy(self, text):
        self._call("Copy", "(s)", text)

    def show(self, state, text, x, y):
        self._send("Show", "(ssii)", state, text, x, y)

    def level(self, value):
        self._send("Level", "(d)", value)

    def hide(self):
        self._send("Hide")


def install() -> bool:
    """Copy the extension into place and turn it on. True if it starts with the next login."""
    if not on_gnome():
        return False
    names = os.listdir(SRC)
    changed = any(not os.path.exists(os.path.join(DEST, n))
                  or not filecmp.cmp(os.path.join(SRC, n), os.path.join(DEST, n), shallow=False) for n in names)
    if changed:
        os.makedirs(DEST, exist_ok=True)
        for n in names:
            shutil.copyfile(os.path.join(SRC, n), os.path.join(DEST, n))
        marker = os.path.join(DEST, ".enabled")
        if not os.path.exists(marker):  # only the first time: if the user turns it off later, it stays off
            settings = Gio.Settings.new("org.gnome.shell")
            on = settings.get_strv("enabled-extensions")
            if UUID not in on:
                settings.set_strv("enabled-extensions", [*on, UUID])
                Gio.Settings.sync()
            open(marker, "w").close()
        core.log("GNOME extension installed; it starts after the next login")
    return changed
