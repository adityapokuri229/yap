"""Talks to yap's optional GNOME Shell extension (extension/), and switches it on or off."""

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


def _update_list(key, change):
    settings = Gio.Settings.new("org.gnome.shell")
    old = settings.get_strv(key)
    new = change([u for u in old if u != UUID])
    if new != old:
        settings.set_strv(key, new)


def _accessibility(on=None) -> bool:
    """Read or set GNOME's accessibility switch. Apps only expose their text fields while it is on."""
    settings = Gio.Settings.new("org.gnome.desktop.interface")
    if on is not None:
        settings.set_boolean("toolkit-accessibility", on)
    return settings.get_boolean("toolkit-accessibility")


def copy_files() -> bool:
    """Install or update the extension's files. True if something changed (GNOME reads them at the next login)."""
    names = os.listdir(SRC)
    changed = [n for n in names if not os.path.exists(os.path.join(DEST, n))
               or not filecmp.cmp(os.path.join(SRC, n), os.path.join(DEST, n), shallow=False)]
    if changed:
        os.makedirs(DEST, exist_ok=True)
        for n in changed:
            shutil.copyfile(os.path.join(SRC, n), os.path.join(DEST, n))
    return bool(changed)


def turn_on(cfg: dict):
    """The user switched on "Return text to where you started". Remembers in cfg what turn_off must undo."""
    copy_files()
    _update_list("disabled-extensions", lambda rest: rest)
    _update_list("enabled-extensions", lambda rest: [*rest, UUID])
    if not _accessibility():
        _accessibility(True)
        cfg["accessibility_by_yap"] = True
    Gio.Settings.sync()


def turn_off(cfg: dict):
    """Leave GNOME as it was before turn_on."""
    _update_list("enabled-extensions", lambda rest: rest)
    shutil.rmtree(DEST, ignore_errors=True)
    if cfg.pop("accessibility_by_yap", False):
        _accessibility(False)
    Gio.Settings.sync()


def running() -> bool:
    """GNOME has loaded the extension."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    return bus.call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "NameHasOwner",
                         GLib.Variant("(s)", (NAME,)), None, 0, 1000, None).unpack()[0]
