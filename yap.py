#!/usr/bin/env python3
"""yap — hold Ctrl+Shift, talk, release: your words are typed wherever you are."""

import os
import sys

if __name__ == "__main__" and "--setup" in sys.argv[1:]:
    # Fast path for the settings window: skip Tk, audio and keyboard libraries.
    import yap_settings

    code = 0 if yap_settings.run_settings(test="--test" in sys.argv) else 1
    for t in yap_settings.threading.enumerate():  # let a last change be saved, but never hang: a web view thread may
        if t is not yap_settings.threading.current_thread() and not t.daemon:  # wait forever for the closed page
            t.join(1)
    sys.stdout.flush()
    os._exit(code)

import re
import subprocess
import threading
import time
import tkinter as tk
import traceback
from tkinter import font as tkfont

import numpy as np  # noqa: F401 (whisper_core needs it: fail here, not in the middle of a dictation)
import sounddevice as sd
from pynput import keyboard

import whisper_core as core

CFG = core.load_config()
BAR_COUNT = CFG["bar_count"]


class WaveformPill:
    """Small always-on-top pill: a dot and a live waveform, or a short message when something went wrong.

    All methods must be called on the Tk main thread.
    """

    BG, INK = "#0f1012", "#f2f2f7"
    # On a Mac, opening a window makes yap the active app, and the text would go to yap instead of the user's field.
    # So there the pill stays open and is only made visible.
    MAC = sys.platform == "darwin"

    def __init__(self, root: tk.Tk):
        self.root = root
        self.scale = root.winfo_fpixels("1i") / 96 if sys.platform == "win32" else 1.0  # 150% display: 1.5
        self.w, self.h = round(CFG["width"] * self.scale), round(CFG["height"] * self.scale)
        self.font = tkfont.Font(family="Segoe UI" if sys.platform == "win32" else "Helvetica Neue", size=-round(12 * self.scale))
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=self.BG)
        self.canvas = tk.Canvas(self.root, width=self.w, height=self.h, bg=self.BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._resize(self.w)
        self.visible, self.text, self.hide_timer = False, "", None
        self._reset_bars()
        self._round_corners()
        if self.MAC:
            self.root.attributes("-alpha", 0.0)
        else:
            self.root.withdraw()
        self._animate()

    def _resize(self, width):
        self.root.geometry(f"{width}x{self.h}+{CFG['x']}+{CFG['y']}")

    def _round_corners(self):
        """Let the system cut the corners. Where it can't (Windows 10), the pill stays square."""
        try:
            self.root.update_idletasks()
            if sys.platform == "win32":
                import ctypes

                window = ctypes.windll.user32.GetParent(self.root.winfo_id())
                corner_preference, rounded = 33, ctypes.c_int(2)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(window, corner_preference, ctypes.byref(rounded), 4)
            elif sys.platform == "darwin":
                from AppKit import NSApp, NSColor

                for window in NSApp.windows():
                    window.setOpaque_(False)
                    window.setBackgroundColor_(NSColor.clearColor())
                    window.contentView().setWantsLayer_(True)
                    window.contentView().layer().setCornerRadius_(self.h / 2)
                    window.contentView().layer().setMasksToBounds_(True)
                    window.setIgnoresMouseEvents_(True)
                    window.setCollectionBehavior_(1 | 256)  # on every desktop, also over full-screen apps
        except Exception as e:  # noqa: BLE001 (looks only)
            core.log(f"square pill: {e}")

    def _reset_bars(self):
        self.target_bars = [0.12] * BAR_COUNT
        self.display_bars = [0.12] * BAR_COUNT
        self.smooth_level = 0.12
        self.tick = 0

    def _show(self, text):
        if self.hide_timer:
            self.root.after_cancel(self.hide_timer)
            self.hide_timer = None
        self._reset_bars()
        self.text = text
        self.visible = True
        self._resize(round(24 * self.scale) + self.font.measure(text) + round(12 * self.scale) if text else self.w)
        self._draw()
        if self.MAC:
            self.root.attributes("-alpha", 1.0)
        else:
            self.root.deiconify()

    def show(self):
        self._show("")

    def message(self, text):
        """Say what went wrong for a few seconds."""
        self._show(text)
        self.hide_timer = self.root.after(3000, self.hide)

    def hide(self):
        self.visible = False
        if self.MAC:
            self.root.attributes("-alpha", 0.0)
        else:
            self.root.withdraw()

    def update_level(self, level: float):
        target = max(0.12, min(1.0, level))
        target = min(target, self.smooth_level + 0.25)
        self.smooth_level = self.smooth_level * 0.75 + target * 0.25
        self.tick += 1
        if self.tick % 3 == 0:
            mid = BAR_COUNT // 2
            for i in range(mid - 1):
                self.target_bars[i] = self.target_bars[i + 1]
            for i in range(BAR_COUNT - 1, mid, -1):
                self.target_bars[i] = self.target_bars[i - 1]
            self.target_bars[mid - 1] = self.smooth_level
            self.target_bars[mid] = self.smooth_level

    def _animate(self):
        if self.visible and not self.text:
            for i in range(BAR_COUNT):
                self.display_bars[i] += (self.target_bars[i] - self.display_bars[i]) * 0.22
            self._draw()
        self.root.after(16, self._animate)

    def _draw(self):
        c, s, mid_y = self.canvas, self.scale, self.h / 2
        c.delete("all")
        c.create_oval(9 * s, mid_y - 3.5 * s, 16 * s, mid_y + 3.5 * s, outline="",
                      fill="#ef4444" if self.text else "#f4f4f5")
        if self.text:
            c.create_text(24 * s, mid_y, text=self.text, anchor="w", fill=self.INK, font=self.font)
            return
        mid = (BAR_COUNT - 1) / 2.0
        for i, val in enumerate(self.display_bars):
            weight = 1.0 - 0.55 * (abs(i - mid) / (mid + 0.5))
            bar = max(3.0 * s, val * (self.h - 8 * s) * weight)
            x = (24 + i * 7) * s
            c.create_rectangle(x, mid_y - bar / 2, x + 2.5 * s, mid_y + bar / 2, fill=self.INK, outline="")


class Mic:
    """One recording. It opens in the background: that can take a moment and must not hold up the keyboard."""

    def __init__(self):
        self.frames, self.listener, self.stream = [], None, None
        self.error = None
        self.closed = self.cancelled = False
        self.lock = threading.Lock()
        threading.Thread(target=self._open, daemon=True).start()

    @staticmethod
    def bluetooth() -> bool:
        try:
            name = sd.query_devices(kind="input")["name"]
        except Exception:  # noqa: BLE001 (no microphone)
            return False
        return bool(re.search(r"bluetooth|hands-?free|airpods|buds|beats", name, re.IGNORECASE))

    def _open(self):
        try:
            stream = self._start_stream()
        except Exception:  # noqa: BLE001 (a headset was plugged in or out: look at the devices again)
            try:
                sd._terminate()
                sd._initialize()
                stream = self._start_stream()
            except Exception as e:  # noqa: BLE001
                core.log(f"microphone: {e}")
                self.error = core.TranscriptionError("No microphone found")
                return
        with self.lock:
            self.stream = stream
            if not self.closed:
                return
        self._stop(stream)

    def _start_stream(self):
        stream = sd.RawInputStream(samplerate=core.SAMPLE_RATE, channels=1, dtype="int16", blocksize=320,
                                   callback=self._on_audio)
        stream.start()
        return stream

    @staticmethod
    def _stop(stream):
        stream.stop()
        stream.close()

    def _on_audio(self, data, _frames, _time, _status):
        with self.lock:
            if self.closed:
                return
            self.frames.append(bytes(data))
            if self.listener:
                self.listener(self.frames[-1])

    def attach(self, listener):
        """Pass on what was heard so far, then every new bit."""
        with self.lock:
            for frame in self.frames:
                listener(frame)
            self.listener = listener

    def close(self) -> bytes:
        with self.lock:
            self.closed = True
            stream = self.stream
        if stream:
            self._stop(stream)
        return b"".join(self.frames)


def is_down(key) -> bool:
    """Is this key really held? The system doesn't report every release: not on the lock screen or in administrator windows."""
    vk = getattr(getattr(key, "value", key), "vk", key)
    if not isinstance(vk, int):
        return True
    try:
        if sys.platform == "win32":
            import ctypes

            return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
        import Quartz

        return bool(Quartz.CGEventSourceKeyState(Quartz.kCGEventSourceStateCombinedSessionState, vk))
    except Exception:  # noqa: BLE001 (then trust what was reported)
        return True


class App:
    """Hold the keys -> record -> let go -> transcribe -> type."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.pill = WaveformPill(root)
        self.typer = keyboard.Controller()
        self.typing = threading.Lock()  # one dictation is typed at a time
        self.held = set()
        self.early = self.current = None  # a Mic opened when the keys went down; the dictation being recorded
        self.unfinished = 0
        self.window = None

    @property
    def busy(self) -> bool:
        """An update must not restart yap now."""
        return bool(self.current or self.unfinished or (self.window and self.window.poll() is None))

    def begin(self):
        """Start listening as soon as there is a key, also while the first window is still open: it has a box to try yap.

        Closing that window without a key ends yap.
        """
        closed = not self.window or self.window.poll() is not None
        core.reload_config(CFG)
        if not core.needs_setup(CFG):
            ask_for_permissions()
            self.listen_when_allowed()
        elif closed:
            core.log("yap needs a Groq API key. Open yap again to finish setup.")
            self.root.destroy()
        else:
            self.root.after(300, self.begin)

    def listen_when_allowed(self):
        """macOS: the user may allow yap only now. Start then, without having to open yap again."""
        if may_type() or may_listen():
            self.start_hotkey_listener()
        else:
            self.root.after(1000, self.listen_when_allowed)

    def open_window(self):
        if not self.window or self.window.poll() is not None:
            self.window = subprocess.Popen(settings_cmd())

    def _ui(self, call, *args):
        self.root.after(0, call, *args)  # Tk is not thread-safe: hand it to the main loop

    # ---- recording

    def on_arm(self):
        """The keys are down but may still become a shortcut: open the mic now, so the first word isn't cut.

        Not with Bluetooth headsets: opening their mic changes how they sound, for every Ctrl+Shift shortcut.
        """
        if not Mic.bluetooth():
            self.early = Mic()

    def on_disarm(self):
        mic, self.early = self.early, None
        if mic:
            threading.Thread(target=mic.close, daemon=True).start()

    def on_start(self):
        core.warm_connections(CFG)
        mic, self.early = self.early or Mic(), None
        upload = core.Upload(CFG)
        self.current = (mic, upload)
        self._ui(self.pill.show)
        mic.attach(lambda frame: self._on_frame(frame, upload))

    def _on_frame(self, frame, upload):
        upload.feed(frame)
        self._ui(self.pill.update_level, min(1.0, core.rms(frame) / 1500.0))

    def on_stop(self):
        dictation, self.current = self.current, None
        if dictation:
            self.unfinished += 1
            cfg = {**CFG, "use_llm": CFG.get("use_llm") or self.hotkey.with_extra}
            threading.Thread(target=self._finish, args=(*dictation, cfg), daemon=True).start()

    def cancel(self):
        """Esc while holding the keys."""
        if self.current:
            self.current[0].cancelled = True
            self.current[1].cancel()
            self._ui(self.pill.hide)

    # ---- after letting go

    def _finish(self, mic, upload, cfg):
        try:
            if not mic.cancelled:
                self._ui(self.pill.hide)
                time.sleep(core.TAIL_S)  # keep listening briefly, so the last word isn't clipped
            pcm = mic.close()
            if mic.cancelled:
                return
            if mic.error:
                raise mic.error
            text = core.transcribe(pcm, cfg, upload=upload)
            if text:
                if CFG.get("keep_history", True):
                    core.add_history(text)
                with self.typing:
                    self.type_text(text)
        except core.TranscriptionError as e:
            core.log(str(e))
            self._ui(self.pill.message, core.short_error(e))
        except Exception:  # noqa: BLE001 (say something instead of silently doing nothing)
            traceback.print_exc()
            self._ui(self.pill.message, "Something went wrong, try again")
        finally:
            upload.cancel()
            self.unfinished -= 1

    MODIFIERS = {keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r, keyboard.Key.shift,
                 keyboard.Key.shift_l, keyboard.Key.shift_r, keyboard.Key.alt, keyboard.Key.alt_l,
                 keyboard.Key.alt_r, keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r}

    def _wait_for_modifiers_up(self, timeout=15):
        """yap types like a keyboard: a Ctrl/Shift/Alt/Cmd still held would turn letters into shortcuts.

        Caps Lock needs no handling here: pynput types Unicode characters, which Caps Lock doesn't change.
        Returns False if a modifier is still held after the timeout.
        """
        deadline = time.monotonic() + timeout
        while (stuck := any(is_down(k) for k in self.held & self.MODIFIERS)) and time.monotonic() < deadline:
            time.sleep(0.02)
        return not stuck

    def _copy(self, text: str):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()  # hand the text to the OS clipboard now

    def type_text(self, text: str):
        """Type the text as keystrokes into whatever is focused (and copy it, if that's on)."""
        text = core.plain_punctuation(text)
        if CFG.get("copy_to_clipboard"):
            self._ui(self._copy, text)
        if not may_type():  # macOS would drop every key without a word
            self._ui(self._copy, text)
            raise core.TranscriptionError("Copied. Allow yap in Accessibility to type")
        text = core.ready_for_more(text)
        if not self._wait_for_modifiers_up():
            raise core.TranscriptionError("A key is stuck: find your text in History")
        # Line breaks are typed as Shift+Enter so chat apps don't send mid-message.
        for i, line in enumerate(text.split("\n")):
            if i:
                with self.typer.pressed(keyboard.Key.shift):
                    self.typer.tap(keyboard.Key.enter)
            if line:
                self.typer.type(line)

    # ---- keyboard

    def start_hotkey_listener(self):
        ctrl_keys = {keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r}
        shift_keys = {keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r}
        alt_keys = {keyboard.Key.alt, keyboard.Key.alt_l}
        if sys.platform == "darwin":  # on Windows the right one is AltGr, which also reports Ctrl
            alt_keys.add(keyboard.Key.alt_r)
        hotkey = self.hotkey = core.HoldHotkey(CFG["hotkey_hold_ms"], self.on_start, self.on_stop,
                                               on_arm=self.on_arm, on_disarm=self.on_disarm)
        held = self.held

        def kind(key):
            if key in ctrl_keys:
                return "ctrl"
            if key in shift_keys:
                return "shift"
            return "alt" if key in alt_keys else "other"

        def name(key):
            """The key itself, not what it writes: "A" becomes "a" if Shift is let go first. None: not a real key."""
            return getattr(key, "vk", key)

        def on_press(key):
            key = name(key)
            if key is None or key in held:
                return  # typed by a program, or auto-repeat
            for lost in [k for k in held if not is_down(k)]:
                on_release(lost)
            held.add(key)
            if key == keyboard.Key.esc:
                self.cancel()
            if kind(key) != "other":
                core.reload_config(CFG)  # cheap: one stat() call
                hotkey.set_extra("alt" if CFG.get("tidy_key") else "")
            hotkey.press(kind(key))

        def on_release(key):
            key = name(key)
            if key not in held:
                return
            held.discard(key)
            hotkey.release(kind(key))

        read_layout_here()
        listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        listener.daemon = True
        listener.start()


def read_layout_here():
    """macOS closes a program that asks for the keyboard layout outside its main thread, and pynput's listener does.
    Ask here, on the main thread, and give the listener the answer."""
    if sys.platform != "darwin":
        return
    try:
        import contextlib

        from pynput.keyboard import _darwin

        with _darwin.keycode_context() as layout:
            _darwin.keycode_context = lambda: contextlib.nullcontext(layout)
    except Exception as e:  # noqa: BLE001 (another version of pynput)
        core.log(f"keyboard layout: {e}")


def may_type() -> bool:
    """macOS: is yap allowed under Accessibility? It can record without that, but not type."""
    try:
        import HIServices

        return bool(HIServices.AXIsProcessTrusted())
    except Exception:  # noqa: BLE001 (another system)
        return True


def may_listen() -> bool:
    """macOS: is yap allowed under Input Monitoring?"""
    try:
        import Quartz

        return bool(Quartz.CGPreflightListenEventAccess())
    except Exception:  # noqa: BLE001 (another system)
        return True


def ask_for_permissions():
    """macOS: opens the system's own question, if yap isn't allowed under Accessibility.

    macOS allows one exact copy of an app. After an update the switch still looks on, but no longer counts, so that
    old entry is removed first.
    """
    if sys.platform != "darwin" or may_type():
        return
    try:
        import HIServices
        from Foundation import NSBundle

        if getattr(sys, "frozen", False):
            for service in ["Accessibility"] + ([] if may_listen() else ["ListenEvent"]):
                subprocess.run(["tccutil", "reset", service, NSBundle.mainBundle().bundleIdentifier()],
                               capture_output=True, timeout=10)
        HIServices.AXIsProcessTrustedWithOptions({HIServices.kAXTrustedCheckOptionPrompt: True})
    except Exception as e:  # noqa: BLE001
        core.log(f"couldn't check permissions: {e}")


def self_test(window: bool) -> int:
    """Is everything there? The updater asks a new version this before using it. The release workflow also lets it
    show the pill and the window."""
    import updater  # noqa: F401
    import webview  # noqa: F401
    import yap_settings
    import yap_voice

    yap_settings.page_html()
    yap_voice.anyone(bytes(core.BYTES_PER_SEC))
    if window:
        root = tk.Tk()
        WaveformPill(root).message("This is a test")
        root.update()
        root.destroy()
        return subprocess.run([*settings_cmd(), "--test"], timeout=120).returncode
    return 0


def online_test() -> int:
    """Can this build reach Groq and GitHub securely? For the release workflow; uses a made-up key."""
    import updater

    groq = core.check_groq_key("gsk_test")
    print("Groq:", groq)
    updater._get(f"https://github.com/{updater.REPO}/releases/latest/download/checksums.txt")
    print("GitHub: ok")
    return 0 if groq.startswith("Key rejected") else 1


def settings_cmd():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--setup"]
    return [sys.executable, os.path.abspath(__file__), "--setup"]


def add_start_menu_shortcut():
    """Windows: put yap in the Start menu, so typing "yap" there opens it (and its settings)."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    link = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\yap.lnk")
    if os.path.exists(link):
        return
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{link}');"
          f"$s.TargetPath='{sys.executable}';$s.Description='yap dictation';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000, check=False)


if __name__ == "__main__":
    if "--version" in sys.argv:
        sys.exit(print(f"yap {core.__version__}"))
    if "--self-test" in sys.argv:
        sys.exit(online_test() if "online" in sys.argv else self_test("window" in sys.argv))
    if not core.single_instance():
        # yap is already running (e.g. opened again from the Start menu or Launchpad): show settings.
        subprocess.run(settings_cmd())
        sys.exit(0)
    threading.Thread(target=add_start_menu_shortcut, daemon=True).start()
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp on scaled displays
    root = tk.Tk()
    app = App(root)
    if sys.platform == "darwin":  # clicking the app again in the Dock/Launchpad opens settings
        root.createcommand("::tk::mac::ReopenApplication", lambda *_: app.open_window())
    if core.needs_setup(CFG):
        app.open_window()  # separate process: the web view and Tk each want the main thread
    app.begin()
    import updater

    updater.start(is_busy=lambda: app.busy)
    root.mainloop()
