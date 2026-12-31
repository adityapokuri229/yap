"""Puts the dictated text into the field where the user started talking.

With "Return text to where you started" switched off (the default) it simply types into the focused field.
Switched on, there are three ways, best first:
  1. The field still has the cursor: hand the text to it as an input method would (GNOME extension), or type it
     with ydotool where that isn't possible.
  2. The user has moved on: fill the field in the background through the accessibility API, without
     touching what they are looking at now.
  3. The app refuses that (Chrome does): keep the text, and insert it when the user clicks the pill.
"""

import os
import re
import shutil
import subprocess
import threading
import time

import gi

import whisper_core as core

try:
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
except (ValueError, ImportError):
    Atspi = None
from gi.repository import GLib

BROWSERS = re.compile(r"firefox|chrom|brave|edge|vivaldi|opera|zen|librewolf|epiphany|browser", re.I)
SEARCH_LIMIT_S = 0.15

KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_ENTER, KEY_SPACE, KEY_U, KEY_CAPSLOCK = 29, 42, 28, 57, 22, 58  # for ydotool
MODIFIER_WAIT_S = 15
UNICODE_PAUSE_S = 0.08


def on_main(fn, *args, timeout=2.0):
    """Run fn on the GTK thread (libatspi isn't thread-safe) and return its result, or None."""
    if threading.current_thread() is threading.main_thread():
        return fn(*args)
    done, out = threading.Event(), []

    def call():
        try:
            out.append(fn(*args))
        finally:
            done.set()
        return False

    GLib.idle_add(call, priority=GLib.PRIORITY_HIGH)
    done.wait(timeout)
    return out[0] if out else None


class Origin:
    """Where the user started talking."""

    def __init__(self, window: dict, field):
        self.window = window  # from the extension: id, app, title, pid, im
        self.field = field  # the accessible object, if the app exposes one

    @property
    def app(self) -> str:
        name = self.window.get("app", "")
        words = re.split(r"[-_ ]+", name.split(".")[-1])
        return " ".join(w[:1].upper() + w[1:] for w in words if w)


class Fields:
    """Follows the focused text field through the accessibility API."""

    def __init__(self):
        self.last = None
        self.filled = None  # (field, cursor before, cursor after) of the last background fill
        self.listener = None

    def follow(self, on: bool):
        """Start or stop watching (GTK thread). While off, text goes to whatever is focused."""
        if Atspi is None or on == bool(self.listener):
            return
        if on:
            Atspi.init()
            Atspi.set_timeout(400, 1500)  # a hanging app must not hang yap
            self.listener = Atspi.EventListener.new(self._on_focus)
            self.listener.register("object:state-changed:focused")
        else:
            self.listener.deregister("object:state-changed:focused")
            self.listener = self.last = self.filled = None

    def _on_focus(self, event):
        if event.detail1 and event.source.get_process_id() != os.getpid():
            self.last = event.source
            self.catch_up(event.source)

    def catch_up(self, field):
        """Back in a field that was filled in the background: move its cursor behind the new text.
        (Browsers ignore this while the tab is hidden.)"""
        if not self.filled or field != self.filled[0]:
            return
        _, before, after = self.filled
        self.filled = None
        try:
            if Atspi.Text.get_caret_offset(field) == before:
                Atspi.Text.set_caret_offset(field, after)
        except GLib.Error:
            pass

    @staticmethod
    def has_focus(field):
        """True/False, or None if the field no longer exists."""
        try:
            states = field.get_state_set()
            if states.contains(Atspi.StateType.DEFUNCT) or field.get_process_id() <= 0:
                return None
            return states.contains(Atspi.StateType.FOCUSED)
        except GLib.Error:
            return None

    def current(self, pid=0):
        """The focused field (of the app with this pid, if known)."""
        if not self.listener or pid == os.getpid():  # yap's own window would be asking itself, and wait forever
            return None
        try:
            if self.last and self.has_focus(self.last) and pid in (0, self.last.get_process_id()):
                return self.last
            if pid:
                found = self._search(pid)
                self.last = found or self.last
                return found
            return None
        except GLib.Error:
            return None

    @staticmethod
    def _search(pid):
        """No focus event seen yet (yap just started): look for the field, but not for long."""
        end = time.monotonic() + SEARCH_LIMIT_S
        desktop = Atspi.get_desktop(0)
        apps = [a for a in (desktop.get_child_at_index(i) for i in range(desktop.get_child_count()))
                if a and a.get_process_id() == pid]
        queue = list(apps)
        while queue and time.monotonic() < end:
            node = queue.pop()  # deepest first: a browser's page comes after its many toolbars
            try:
                states = node.get_state_set()
                if states.contains(Atspi.StateType.FOCUSED) and "Text" in node.get_interfaces():
                    return node
                if node not in apps and not states.contains(Atspi.StateType.SHOWING):
                    continue
                queue += [c for c in (node.get_child_at_index(i) for i in range(min(node.get_child_count(), 60))) if c]
            except GLib.Error:
                continue
        return None

    @staticmethod
    def char_before(field) -> str:
        try:
            if field and "Text" in field.get_interfaces():
                at = Atspi.Text.get_caret_offset(field)
                return Atspi.Text.get_text(field, at - 1, at) if at > 0 else ""
        except GLib.Error:
            pass
        return ""

    def fill(self, field, text) -> bool:
        """Insert at the field's cursor without focusing it. True only if the text really arrived."""
        try:
            if field is None or "EditableText" not in field.get_interfaces():
                return False
            text = join(self.char_before(field), text)
            before = Atspi.Text.get_character_count(field)
            at = max(0, Atspi.Text.get_caret_offset(field))
            Atspi.EditableText.insert_text(field, at, text, len(text.encode()))
            for _ in range(8):
                field.clear_cache_single()
                if Atspi.Text.get_character_count(field) > before:
                    self.filled = (field, at, at + len(text))
                    return True
                time.sleep(0.02)
        except GLib.Error as e:
            core.log(f"background insert refused: {e.message}")
        return False


def join(before: str, text: str) -> str:
    """Add a space when continuing right after a word or sentence."""
    before = before[-1:]
    if (before.isalnum() or before in tuple(".,!?;:)")) and before and text[:1].isalnum():
        return " " + text
    return text


def same_title(a: str, b: str) -> bool:
    """Compare tab titles, ignoring counters and markers such as "(3) Inbox" or "● Inbox"."""
    def clean(t):
        return re.sub(r"[\d()\[\]•●*✱]+", "", t).strip().lower()

    return clean(a) == clean(b)


class Inserter:
    def __init__(self, shell, mods_down, caps_lock_on):
        self.shell, self.fields = shell, Fields()
        self.typist = Typist(mods_down, caps_lock_on)

    def origin(self) -> Origin:
        window = self.shell.focused() if self.shell.ready else {}
        return Origin(window, on_main(self.fields.current, window.get("pid", 0)))

    def _still_there(self, origin: Origin) -> bool:
        focus = on_main(self.fields.has_focus, origin.field) if origin.field else None
        if not self.shell.ready:
            return focus is not False
        now = self.shell.focused()
        if not now or now["id"] != origin.window.get("id"):
            return False
        if focus is not None:
            return focus
        # The field isn't exposed or was redrawn: go by the window, and in browsers by the tab.
        return not BROWSERS.search(now["app"]) or same_title(now["title"], origin.window["title"])

    def deliver(self, origin: Origin, text: str) -> bool:
        """False: the app refused; ask the user to click the pill."""
        text = core.ready_for_more(core.plain_punctuation(text))
        if self._still_there(origin):
            return self._at_cursor(text, origin.field)
        if on_main(self.fields.fill, origin.field, text):
            core.log(f"filled in the background ({len(text)} chars)")
            return True
        return False

    def deliver_on_click(self, origin: Origin, text: str) -> bool:
        """The user clicked the waiting pill: go back to where they started, or use the cursor if they're there."""
        text = core.ready_for_more(core.plain_punctuation(text))
        if not self.shell.ready:
            return self._at_cursor(text, None)
        target = origin.window.get("id")
        if target and self.shell.focused().get("id") != target and self.shell.activate(target):
            for _ in range(20):
                time.sleep(0.04)
                now = self.shell.focused()
                if now.get("id") == target and now.get("im"):
                    break
            time.sleep(0.05)
            if not self._still_there(origin):
                return False  # right window, other tab: they click again once they are on it
        return self._at_cursor(text, None)

    def _at_cursor(self, text: str, field) -> bool:
        on_main(self.fields.catch_up, field)
        now = self.shell.focused() if self.shell.ready else {}
        before = now.get("before") or (on_main(self.fields.char_before, field) if field else "") or ""
        text = join(before, text)
        if not now.get("im"):
            return self.typist.type(text)
        lines = text.split("\n")
        if len(lines) > 1 and not self.typist.wait_for_modifiers():
            return False
        for i, line in enumerate(lines):
            if i:
                time.sleep(0.04)  # key presses take a different route than text: keep them in order
                self.shell.line_break()
                time.sleep(0.06)
            if line and not self.shell.commit(line):
                return False
        core.log(f"inserted ({len(text)} chars)")
        return True


class Typist:
    """Types with ydotool (a virtual keyboard): the way that works in every app."""

    def __init__(self, mods_down: set, caps_lock_on):
        self.mods_down, self.caps_lock_on = mods_down, caps_lock_on

    def wait_for_modifiers(self) -> bool:
        """A Ctrl or Shift still held would turn letters into shortcuts."""
        deadline = time.monotonic() + MODIFIER_WAIT_S
        while self.mods_down and time.monotonic() < deadline:
            time.sleep(0.02)
        if self.mods_down:
            core.log("a modifier key is still held; not typing")
        return not self.mods_down

    def type(self, text: str) -> bool:
        if not shutil.which("ydotool"):
            core.log("ydotool not found; cannot type")
            return False
        if not self.wait_for_modifiers():
            return False
        caps = self.caps_lock_on()
        if caps:
            self._keys(KEY_CAPSLOCK)  # off while typing, back on afterwards
        try:
            return self._type_lines(text)
        finally:
            if caps:
                self._keys(KEY_CAPSLOCK)

    def _type_lines(self, text: str) -> bool:
        # Line breaks are typed as Shift+Enter: a plain Enter would send the message in chat apps.
        for i, line in enumerate(text.split("\n")):
            if i:
                self._keys(KEY_LEFTSHIFT, KEY_ENTER)
            # ydotool only types ASCII (US layout); other characters go through
            # GNOME/IBus Unicode input: Ctrl+Shift+U, hex, Space.
            for run in re.findall(r"[\x20-\x7e\t]+|[^\x20-\x7e\t]", line):
                if not run.isascii():
                    self._type_unicode(run)
                    continue
                r = subprocess.run(["ydotool", "type", "--key-delay", "2", "--key-hold", "1", "--", run],
                                   capture_output=True, text=True)
                if r.returncode != 0:
                    core.log(f"ydotool failed: {r.stderr.strip()}")
                    return False
        core.log(f"typed ({len(text)} chars)")
        return True

    @staticmethod
    def _keys(*codes):
        """Press the keys in order, then release them in reverse (a chord)."""
        seq = [f"{c}:1" for c in codes] + [f"{c}:0" for c in reversed(codes)]
        subprocess.run(["ydotool", "key", *seq], capture_output=True)

    def _type_unicode(self, ch: str):
        # Chrome/IBus needs a moment between steps (tested: 80 ms is reliable, 50 ms is not).
        self._keys(KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_U)
        time.sleep(UNICODE_PAUSE_S)
        subprocess.run(["ydotool", "type", "--key-delay", "2", "--key-hold", "1", f"{ord(ch):x}"], capture_output=True)
        time.sleep(UNICODE_PAUSE_S)
        self._keys(KEY_SPACE)
        time.sleep(UNICODE_PAUSE_S)
