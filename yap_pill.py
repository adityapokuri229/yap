"""The pill: a waveform while you talk. Drawn by the GNOME extension, or by GTK without it."""

import ctypes
import math
import os
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import GLib, Gtk, Pango, PangoCairo  # noqa: E402

def load_font():
    """Make the bundled Geist font available to this process (before any text is laid out)."""
    try:
        fontconfig = ctypes.CDLL("libfontconfig.so.1")
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "ui", "geist.ttf")
        fontconfig.FcConfigAppFontAddFile(None, path.encode())
    except (OSError, AttributeError):
        pass  # the system font is fine too


load_font()

BARS, BAR_W, GAP, MAX_H, HEIGHT, PAD = 5, 3, 3, 16, 28, 13
MAX_WIDTH = 440
WEIGHT = (0.55, 0.85, 1, 0.8, 0.5)


def draw_wave(cr, x, h, bars, working=False):
    """The yap waveform, or three pulsing dots while it's working."""
    cr.set_line_cap(1)
    cr.set_line_width(BAR_W)
    for i in range(BARS):
        if working and i % 2:
            continue
        alpha = 0.35 + 0.65 * max(0, math.sin(time.monotonic() * 6 - i * 0.9)) if working else 0.95
        n = 0 if working else max(0.0, min(1.0, bars[i])) * (MAX_H - BAR_W)
        cr.set_source_rgba(0.957, 0.957, 0.961, alpha)
        cr.move_to(x + i * (BAR_W + GAP) + BAR_W / 2, (h - n) / 2)
        cr.line_to(x + i * (BAR_W + GAP) + BAR_W / 2, (h + n) / 2 + 0.01)
        cr.stroke()


class Pill:
    """States: rec (waveform), work (three dots), ready (click to insert), error, note."""

    def __init__(self, shell, cfg, on_click):
        self.shell, self.cfg, self.on_click = shell, cfg, on_click
        self.gtk = None
        self.token = 0  # changes with every state, so an old timer can't hide a newer pill

    def show(self, state, text="", seconds=0):
        """Any thread. With `seconds` it disappears by itself."""
        self.token += 1
        GLib.idle_add(self._show, state, text)
        if seconds:
            token = self.token
            GLib.timeout_add(int(seconds * 1000), lambda: token == self.token and self.hide() or False)

    def _show(self, state, text):
        if self.shell.ready:
            if self.gtk:
                self.gtk.set_state("", "")
            self.shell.show(state, text, self.cfg["x"], self.cfg["y"])
        else:
            self.gtk = self.gtk or GtkPill(self.cfg, self.on_click)
            self.gtk.set_state(state, text)
        return False

    def level(self, value):
        if self.shell.ready:
            self.shell.level(value)
        elif self.gtk:
            self.gtk.level = value

    def hide(self):
        self.token += 1
        if self.shell.ready:
            self.shell.hide()
        if self.gtk:
            GLib.idle_add(self.gtk.set_state, "", "")


class GtkPill(Gtk.Window):
    """Same look for desktops without the extension (runs through XWayland, so it stays on top)."""

    def __init__(self, cfg, on_click):
        super().__init__(type=Gtk.WindowType.POPUP)
        self.set_app_paintable(True)
        self.set_keep_above(True)
        self.set_accept_focus(False)
        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)
        self.set_default_size(MAX_WIDTH, HEIGHT)  # never resized (that flashes black); the rest is see-through
        self.move(cfg["x"], cfg["y"])
        self.state, self.text, self.level = "", "", 0.0
        self.bars, self.timer, self.width = [0.0] * BARS, 0, 0
        self.layout = self.create_pango_layout("")
        self.layout.set_font_description(Pango.FontDescription("Geist, Adwaita Sans, Inter, Sans Medium 9.5"))
        self.connect("draw", self._draw)
        self.add_events(1 << 8)  # button press
        self.connect("button-press-event", lambda _w, e: self.state == "ready" and on_click(e.button))

    def set_state(self, state, text):
        if state and not self.state:
            self.level, self.bars = 0.0, [0.0] * BARS
        self.state, self.text = state, text
        if not state:
            self.hide()
            return False
        self.layout.set_text(text, -1)
        lead = BARS * (BAR_W + GAP) - GAP if state in ("rec", "work") else 7
        self.width = min(MAX_WIDTH, 2 * PAD + lead + (9 + self.layout.get_pixel_size()[0] if text else 0))
        self.show_all()
        clickable = cairo.RectangleInt(0, 0, self.width if state == "ready" else 0, HEIGHT)
        self.input_shape_combine_region(cairo.Region(clickable))  # other clicks go to the window below
        self.queue_draw()
        if not self.timer:
            self.timer = GLib.timeout_add(33, self._tick)
        return False

    def _tick(self):
        if self.state not in ("rec", "work"):
            self.timer = 0
            return False
        t = time.monotonic()
        for i in range(BARS):
            wobble = 0.72 + 0.28 * math.sin(t * (9 + i * 1.7) + i * 2.1)
            self.bars[i] += (self.level * WEIGHT[i] * wobble - self.bars[i]) * 0.45
        self.queue_draw()
        return True

    def _draw(self, _w, cr):
        w, h = self.width, HEIGHT
        cr.set_operator(0)  # clear
        cr.paint()
        cr.set_operator(2)  # over
        r = h / 2
        cr.arc(w - r, r, r - 0.5, -math.pi / 2, math.pi / 2)
        cr.arc(r, r, r - 0.5, math.pi / 2, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0.059, 0.063, 0.071, 0.95)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.09)
        cr.set_line_width(1)
        cr.stroke()
        x = PAD
        if self.state in ("rec", "work"):
            draw_wave(cr, x, h, self.bars, self.state == "work")
            x += BARS * (BAR_W + GAP) - GAP
        else:
            cr.set_source_rgb(*((0.973, 0.443, 0.443) if self.state == "error" else (0.957, 0.957, 0.961)))
            cr.arc(x + 3.5, h / 2, 3.5, 0, 2 * math.pi)
            cr.fill()
            x += 7
        if self.text:
            cr.set_source_rgb(0.957, 0.957, 0.961)
            cr.move_to(x + 9, (h - self.layout.get_pixel_size()[1]) / 2)
            PangoCairo.show_layout(cr, self.layout)
