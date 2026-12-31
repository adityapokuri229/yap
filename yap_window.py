#!/usr/bin/env python3
"""The yap window on Linux: one simple page, with history, names, shortcut and Groq key one click away.

The running app opens it in its own process, so it appears right away. Run this file directly to get the window
without the app (`yap --setup` does that when the app isn't running).
"""

import functools
import os
import re
import sys
import threading
import time
import webbrowser

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import whisper_core as core  # noqa: E402
import yap_local  # noqa: E402
import yap_pill  # noqa: E402
from yap_settings import ABOUT, KEYS_URL, SIZE, UI, Settings  # noqa: E402

NEED_GROQ = ("tidy", "alt", "casual")  # they work with models that only Groq runs
KEY_NAMES = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "super": "Super", "rctrl": "Right Ctrl"}
PAGE_SIZE = 40  # history entries drawn at once
FIRST_ENTRIES = 8  # drawn before the page appears: laying out all of them would freeze the fade
FADE_MS = 150  # from page to page


def in_background(work, then=None):
    """Run work() without freezing the window, then then(result) in the GTK thread."""
    def run():
        result = work()
        if then:
            GLib.idle_add(lambda: then(result) and False)

    threading.Thread(target=run, daemon=True).start()


def label(text="", *classes, wrap=False, lines=0):
    w = Gtk.Label(label=text, xalign=0)
    for c in classes:
        w.get_style_context().add_class(c)
    if wrap:
        w.set_line_wrap(True)
        w.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        w.set_max_width_chars(1)  # wrap at the window's width, not at the text's own idea of it
        w.set_hexpand(True)
    if lines:
        w.set_lines(lines)
        w.set_ellipsize(Pango.EllipsizeMode.END)
    return w


def box(*children, vertical=True, spacing=0, classes=()):
    w = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)
    for c in children:
        w.add(c)
    for c in classes:
        w.get_style_context().add_class(c)
    return w


def button(text, *classes, on_click=None):
    w = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
    for c in classes:
        w.get_style_context().add_class(c)
    if on_click:
        w.connect("clicked", lambda _b: on_click())
    return w


def icon(name, size=18, *classes):
    w = Gtk.Image.new_from_icon_name(f"yap-{name}", Gtk.IconSize.MENU)
    w.set_pixel_size(size)
    for c in classes:
        w.get_style_context().add_class(c)
    return w


def icon_button(name, tooltip, *classes, size=16, on_click=None):
    w = Gtk.Button(valign=Gtk.Align.CENTER)
    w.add(icon(name, size))
    w.set_tooltip_text(tooltip)
    w.get_accessible().set_name(tooltip)
    for c in classes:
        w.get_style_context().add_class(c)
    if on_click:
        w.connect("clicked", lambda _b: on_click())
    return w


class Tip(Gtk.Overlay):
    """What a row does, in a small bubble above its title while the pointer rests on the row.

    Not a popover: that catches the pointer and flickers.
    """

    ROOM = 26  # the bubble's CSS margin, where its shadow is drawn
    PADDING = 13  # its text starts right above the title
    WAIT_MS = 450

    def __init__(self, child):
        super().__init__()
        self.waiting = 0
        self.text = label("", "tip", wrap=True)
        self.text.set_max_width_chars(38)
        self.text.set_hexpand(False)
        self.text.set_halign(Gtk.Align.START)
        self.text.set_valign(Gtk.Align.START)
        self.text.set_no_show_all(True)
        self.add(child)
        self.add_overlay(self.text)
        self.set_overlay_pass_through(self.text, True)

    def explain(self, row, title, text):
        """Show `text` when the pointer rests on `row` (an event box)."""
        def enter(_w, event):
            if event.detail != Gdk.NotifyType.INFERIOR:  # it only came back from the switch
                self.hide_now()
                self.waiting = GLib.timeout_add(self.WAIT_MS, self._show_at, title, text)

        def leave(_w, event):
            if event.detail != Gdk.NotifyType.INFERIOR:
                self.hide_now()

        row.connect("enter-notify-event", enter)
        row.connect("leave-notify-event", leave)
        row.connect("unmap", lambda _w: self.hide_now())

    def _show_at(self, title, text):
        self.waiting = 0
        self.text.set_text(text)
        self.text.set_margin_start(0)  # margins count as part of the size
        self.text.set_margin_top(0)
        self.text.show()
        width = self.text.get_preferred_width()[1]
        height = self.text.get_preferred_height_for_width(width)[1]
        x, y = title.translate_coordinates(self, 0, 0)
        top = y - height + self.ROOM - 7
        if top < 0:  # no room above
            top = y + title.get_allocated_height() - self.ROOM + 7
        self.text.set_margin_start(max(0, x - self.ROOM - self.PADDING))
        self.text.set_margin_top(max(0, top))
        self.text.get_style_context().add_class("on")
        return False

    def hide_now(self):
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0
        self.text.get_style_context().remove_class("on")


def with_hint(field, text, *classes):
    """GTK 3 hides an entry's own placeholder as soon as it has the focus; this one stays until there is text."""
    hint = label(text, "hint", *classes)
    hint.set_valign(Gtk.Align.CENTER)
    over = Gtk.Overlay(hexpand=True)
    over.add(field)
    over.add_overlay(hint)
    over.set_overlay_pass_through(hint, True)
    field.connect("changed", lambda f: hint.set_visible(not f.get_text()))
    field.get_accessible().set_name(text)
    return over


def clear(container):
    for child in container.get_children():
        child.destroy()


@functools.lru_cache(1)
def twelve_hours() -> bool:
    name = "org.gnome.desktop.interface"
    source = Gio.SettingsSchemaSource.get_default()
    return bool(source and source.lookup(name, True)) and Gio.Settings.new(name).get_string("clock-format") == "12h"


def ago(t: float) -> str:
    when, now = time.localtime(t), time.localtime()
    clock = time.strftime("%-I:%M %p" if twelve_hours() else "%H:%M", when)
    if when[:3] == now[:3]:
        return clock
    if time.localtime(time.time() - 86400)[:3] == when[:3]:
        return f"Yesterday, {clock}"
    return time.strftime("%-d %b", when) + f", {clock}"


class Wave(Gtk.DrawingArea):
    """The pill's waveform, standing still."""

    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER)
        self.set_size_request(yap_pill.BARS * (yap_pill.BAR_W + yap_pill.GAP) - yap_pill.GAP, yap_pill.MAX_H)
        self.connect("draw", lambda w, cr: yap_pill.draw_wave(cr, 0, w.get_allocated_height(),
                                                              (0.35, 0.8, 1, 0.65, 0.3)) or False)


class TryIt(Gtk.Box):
    """A field shaped like the pill: says what to press, and shows that it works."""

    def __init__(self):
        super().__init__(spacing=13)
        self.get_style_context().add_class("try")
        self.text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, hexpand=True,
                                 valign=Gtk.Align.CENTER)
        self.placeholder = label("", "try-hint")
        self.placeholder.set_valign(Gtk.Align.CENTER)
        over = Gtk.Overlay(valign=Gtk.Align.CENTER)
        over.add(self.text)
        over.add_overlay(self.placeholder)
        over.set_overlay_pass_through(self.placeholder, True)
        self.add(Wave())
        self.add(over)
        self.text.get_buffer().connect("changed", lambda b: self.placeholder.set_visible(b.get_char_count() == 0))
        # A text view has no height until it has been drawn once, which cut the placeholder in half.
        self.placeholder.connect("style-updated", self._one_line)
        self.connect("realize", self._one_line)

    def _one_line(self, *_):
        line = self.text.create_pango_layout("Ag").get_pixel_size()[1]
        self.text.set_size_request(-1, max(line, self.placeholder.get_preferred_height()[1]))


class YapWindow(Gtk.Window):
    def __init__(self, display=None, on_change=lambda: None):
        super().__init__(title="yap")
        display = display or Gdk.Display.get_default()
        self.set_screen(display.get_default_screen())
        self._style(display.get_default_screen())
        self.settings, self.on_change = Settings(), on_change
        self.state = self.settings.state()
        self.rows = {}  # name -> (switch, status label)
        self.titles = {}  # name -> title label
        self.loading = False  # switches are being set from the config, not by the user
        self.download_timer = 0

        area = (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()
        self.set_default_size(SIZE[0], min(SIZE[1] + 40, int(area.height * 0.9)) if area.height else SIZE[1] + 40)
        self.set_size_request(380, 420)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_from_file(os.path.join(UI, "icon.png"))
        self.get_style_context().add_class("yap")

        self.back = icon_button("previous", "Back", "back", size=18, on_click=lambda: self.go("home"))
        self.heading = label("yap", "wordmark")
        self.history_button = button("History", "word", on_click=lambda: self.go("history"))
        bar = Gtk.HeaderBar(show_close_button=False, custom_title=Gtk.Box(), spacing=8)
        bar.pack_start(self.back)
        bar.pack_start(self.heading)
        bar.pack_end(icon_button("close", "Close", size=15, on_click=self.close))
        bar.pack_end(self.history_button)
        self.set_titlebar(bar)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=FADE_MS)
        self.tip = Tip(self.stack)
        self.tip.show()
        self.pages = {"welcome": self._welcome(), "home": self._home(), "history": self._history(),
                      "names": self._names(), "shortcut": self._shortcut(), "groq": self._groq()}
        for name, page in self.pages.items():
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.add(page)
            self.stack.add_named(scroll, name)
        self.add(self.tip)
        if self.state["offline"]:
            yap_local.start_download()  # goes on where it stopped, if it isn't complete
        self.connect("key-press-event", self._on_key)
        self.connect("destroy", lambda _w: self.download_timer and GLib.source_remove(self.download_timer))
        bar.show_all()
        self.stack.show_all()
        self.refresh()
        self.go("welcome" if self.state["needs_setup"] else "home", animate=False)

    @staticmethod
    @functools.lru_cache  # once per screen: loading the theme is most of the work of opening the window
    def _style(screen):
        look = Gtk.Settings.get_for_screen(screen)
        look.set_property("gtk-theme-name", "Adwaita")  # a known base, whatever theme the user has
        look.set_property("gtk-application-prefer-dark-theme", True)
        Gtk.IconTheme.get_for_screen(screen).append_search_path(os.path.join(UI, "icons"))
        css = Gtk.CssProvider()
        try:
            css.load_from_path(os.path.join(UI, "window.css"))
        except GLib.Error as e:  # a rule this GTK version doesn't know: the others still apply
            core.log(f"window.css: {e.message}")
        Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

    def open(self, token=""):
        """Show it, or bring it to the front if it's already open."""
        if token:
            self.set_startup_id(token)
        self.present()

    def go(self, name, animate=True):
        if name == "history":
            self._fill_history()
        titles = {"history": "History", "names": "Names", "shortcut": "Shortcut", "groq": "Groq"}
        inside = name in titles
        self.heading.set_text(titles.get(name, "yap"))
        style = self.heading.get_style_context()
        (style.remove_class if inside else style.add_class)("wordmark")
        self.back.set_visible(inside)
        self.history_button.set_visible(name == "home")
        self.stack.set_visible_child_full(name, self.stack.get_transition_type() if animate
                                          else Gtk.StackTransitionType.NONE)
        # Somewhere harmless for text to land: a dictated space would flip a focused switch.
        {"home": self.try_it.text, "welcome": self.key_fields[0], "history": self.search,
         "names": self.word, "groq": self.key_fields[1]}.get(name, self.back).grab_focus()

    def _on_key(self, _w, event):
        if event.keyval == Gdk.KEY_Escape and self.back.get_visible():
            self.go("home")
            return True
        return False

    def change(self, name, value):
        self.settings.set(name, value)
        self.on_change()
        self.refresh()

    def refresh(self):
        """Show what's in the config."""
        s = self.state = self.settings.state()
        self.loading = True
        for name, (switch, _text) in self.rows.items():
            works = s["groq"] or name not in NEED_GROQ  # what's saved stays, for when Groq is back on
            switch.set_active(s[name] and works)
            if name in NEED_GROQ:
                switch.set_sensitive(works)
                self._say(name, "" if works else "Needs Groq")
        self.loading = False
        if "offline" in self.rows:  # without Groq it's the only one listening, so it stays on
            self.rows["offline"][0].set_sensitive(s["groq"] or not s["offline"])
        keys = core.HOTKEYS[s["hotkey"]]
        self.try_it.placeholder.set_text(f"Hold {' + '.join(KEY_NAMES[k] for k in keys)} and talk")
        self.titles["alt"].set_text(f"Tidy up with {'Shift' if 'alt' in keys else 'Alt'}")
        self.values["shortcut"].set_text(" + ".join(KEY_NAMES[k] for k in keys))
        self.values["names"].set_text("Needs Tidy up" if not (s["groq"] and (s["tidy"] or s["alt"])) else str(len(s["words"])) if s["words"] else "None yet")
        self.values["groq"].set_text("Connected" if s["groq"] else "Off" if s["has_key"] else "Not connected")
        for name, tick in self.ticks.items():
            tick.set_opacity(name == s["hotkey"])
        for link in self.key_links:
            link.set_visible(s["has_key"])
        self._show_download()
        self._show_back()

    # ------------------------------------------------------------ building blocks

    def _switch_row(self, name, title, about, page=""):
        """An icon, a title and a switch. With `page`, the rest of the row opens that page."""
        switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        switch.get_accessible().set_name(title)
        switch.get_accessible().set_description(about)
        switch.connect("notify::active",
                       lambda w, _p: self.loading or self._switched(name, w.get_active()))
        status = label("", "about", wrap=True)  # only while there is something to say
        status.set_no_show_all(True)
        self.rows[name] = (switch, status)
        name_label = self.titles[name] = label(title, "title")
        texts = box(name_label, status, spacing=1)
        texts.set_hexpand(True)
        texts.set_valign(Gtk.Align.CENTER)
        row = box(icon(name, 18, "glyph"), texts, vertical=False, spacing=14, classes=("row",))
        if page:
            self.values[page] = label("", "value")
            row.add(box(self.values[page], icon("next", 16), vertical=False, spacing=4))
        row.add(switch)
        click = Gtk.EventBox()  # the whole row works, not just the switch
        click.get_style_context().add_class("click")
        if page:
            click.get_style_context().add_class("link")
        click.add(row)
        def clicked(_w, event):
            if event.button != 1 or Gtk.get_event_widget(event) is not click:  # the switch takes its own
                return
            self.tip.hide_now()
            if page:
                self.go(page)
            elif switch.get_sensitive():
                switch.set_active(not switch.get_active())

        click.connect("button-release-event", clicked)
        self.tip.explain(click, name_label, about)
        return click, texts

    def _switched(self, name, on):
        self.tip.hide_now()
        self.change(name, on)
        if name == "groq" and on and not self.state["has_key"]:
            self.go("groq")  # it needs a key first

    def _say(self, name, text, bad=False):
        """The line under a switch's title."""
        status = self.rows[name][1]
        status.set_text(text)
        status.set_visible(bool(text))
        style = status.get_style_context()
        (style.add_class if bad else style.remove_class)("bad")

    def _link_row(self, page, title):
        value = label("", "value")
        text = label(title, "title")
        text.set_hexpand(True)
        row = Gtk.Button()
        row.add(box(icon(page, 18, "glyph"), text, box(value, icon("next", 16), vertical=False, spacing=4),
                    vertical=False, spacing=14))
        row.get_style_context().add_class("row")
        row.connect("clicked", lambda _b: self.go(page))
        return row, value

    @staticmethod
    def _card(*rows, classes=()):
        """Rows with a thin line between them that starts where the text does."""
        parts = []
        for row in rows:
            parts += [Gtk.Separator(), row] if parts else [row]
        return box(*parts, classes=("card", *classes))

    def _key_field(self, on_ok):
        """Paste a key: it's checked and saved without another click."""
        field = Gtk.Entry(visibility=False)
        status = label("", "about", wrap=True)
        checking = [""]

        def say(text, bad=False):
            status.set_text(text)
            style = status.get_style_context()
            (style.add_class if bad else style.remove_class)("bad")

        def check(now=False):
            key = field.get_text().strip()
            if key == checking[0] or not (key if now else re.fullmatch(r"gsk_\w{40,}", key)):
                return
            checking[0] = key
            say("Checking…")

            def done(problem):
                if field.get_text().strip() != key:
                    return
                checking[0] = ""
                if problem:
                    say(problem, bad=True)
                    return
                field.set_text("")
                say("")
                self.change("key", key)
                on_ok()

            in_background(lambda: self.settings.check_key(key), done)

        field.connect("changed", lambda _w: check())
        field.connect("activate", lambda _w: check(now=True))
        self.key_fields.append(field)
        return field, status

    # ------------------------------------------------------------ pages

    key_fields = property(lambda self: self.__dict__.setdefault("_key_fields", []))
    key_links = property(lambda self: self.__dict__.setdefault("_key_links", []))

    def _welcome(self):
        field, status = self._key_field(lambda: self.go("home"))
        get = button("Get a free key", "solid", on_click=lambda: webbrowser.open(KEYS_URL))
        get.set_halign(Gtk.Align.FILL)
        page = box(label("Talk instead of typing", "big"),
                   label("yap uses Groq to turn your voice into text. It's free and needs no card: sign in, create "
                         "a key, and paste it here.", "lead", wrap=True),
                   get, with_hint(field, "Paste your key"), status, spacing=12, classes=("page", "welcome"))
        if yap_local.supported():
            def offline():
                self.change("offline", True)
                self.go("home")

            skip = button("Work without internet instead (500 MB)", "quiet", on_click=offline)
            skip.set_halign(Gtk.Align.START)
            page.add(skip)
        return page

    def _home(self):
        self.try_it = TryIt()
        self.values = {}
        text = [self._switch_row("tidy", "Tidy up", ABOUT["tidy"])[0],
                self._switch_row("alt", "Tidy up with Alt", ABOUT["alt"])[0],
                self._switch_row("casual", "Casual speech", ABOUT["casual"])[0],
                self._switch_row("clipboard", "Copy to clipboard", ABOUT["clipboard"])[0]]
        import yap_shell

        if yap_shell.on_gnome():
            text.append(self._switch_row("back", "Return to where you started", ABOUT["back"])[0])
        if yap_local.supported():
            listens = [self._switch_row("groq", "Groq", ABOUT["groq"], page="groq")[0]]
            row, texts = self._switch_row("offline", "Work without internet", ABOUT["offline"])
            self.bar = Gtk.ProgressBar(no_show_all=True)
            self.delete_download = button("Delete download", "quiet", on_click=self._delete_download)
            self.delete_download.set_halign(Gtk.Align.START)
            self.delete_download.set_no_show_all(True)
            texts.add(self.bar)
            texts.add(self.delete_download)
            listens.append(row)
        else:
            row, self.values["groq"] = self._link_row("groq", "Groq")
            listens = [row]
        links = []
        for page, title in (("shortcut", "Shortcut"), ("names", "Names")):
            row, self.values[page] = self._link_row(page, title)
            links.append(row)
        return box(box(self.try_it, label("Let go, and the text appears where your cursor is.", "under"), spacing=10),
                   self._card(*text), self._card(*listens), self._card(*links),
                   label(f"yap {core.__version__}", "under"), spacing=16, classes=("page",))

    def _shortcut(self):
        self.ticks, rows = {}, []
        for name, keys in core.HOTKEYS.items():
            tick = self.ticks[name] = icon("check", 17, "glyph")
            caps = box(vertical=False, spacing=6)
            caps.set_hexpand(True)
            for k in keys:
                caps.add(label(KEY_NAMES[k], "cap"))
            row = Gtk.Button()
            row.add(box(caps, tick, vertical=False))
            row.get_style_context().add_class("row")
            row.connect("clicked", lambda _b, n=name: self.change("hotkey", n))
            rows.append(row)
        return box(label("Hold it while you talk, let go when you're done. Esc cancels.", "lead", wrap=True),
                   self._card(*rows, classes=("plain",)), spacing=16, classes=("page",))

    def _groq(self):
        field, status = self._key_field(lambda: status.set_text("Saved."))

        def remove():
            self.change("key", "")
            if self.state["needs_setup"]:
                self.go("welcome")

        get = button("Get a free key", "quiet", on_click=lambda: webbrowser.open(KEYS_URL))
        gone = button("Remove key", "quiet", on_click=remove)
        gone.set_no_show_all(True)
        self.key_links.append(gone)
        links = box(get, gone, vertical=False, spacing=20)
        return box(label("Groq turns your voice into text in its cloud, free for about 200 dictations a day.",
                         "lead", wrap=True),
                   with_hint(field, "Paste a new key"), status, links, spacing=12, classes=("page",))

    # ---- names

    def _names(self):
        self.word, self.heard = Gtk.Entry(width_chars=1), Gtk.Entry(width_chars=1)
        self.names = box()
        for field in (self.word, self.heard):
            field.connect("activate", lambda _w: self._add_name())
        add = button("Add", "solid", on_click=self._add_name)
        GLib.idle_add(lambda: self._draw_names() and False)
        return box(label("Names and words Tidy up should spell your way.", "lead", wrap=True),
                   box(with_hint(self.word, "Name or word"), with_hint(self.heard, "Often heard as"), add,
                       vertical=False, spacing=8), self.names,
                   spacing=16, classes=("page",))

    def _add_name(self):
        word = self.word.get_text().strip()
        if word:
            rest = [w for w in self.state["words"] if w["word"].lower() != word.lower()]
            self.change("words", [{"word": word, "sounds": self.heard.get_text().strip()}, *rest])
            self.word.set_text("")
            self.heard.set_text("")
            self._draw_names()
        self.word.grab_focus()

    def _draw_names(self):
        clear(self.names)
        rows = []
        for w in self.state["words"]:
            sounds = label(f"heard as {w['sounds']}" if w.get("sounds") else "", "about", lines=1)
            sounds.set_hexpand(True)
            gone = button("Remove", "quiet", on_click=lambda word=w["word"]: (
                self.change("words", [x for x in self.state["words"] if x["word"] != word]), self._draw_names()))
            rows.append(box(label(w["word"], "title"), sounds, gone, vertical=False, spacing=10, classes=("row",)))
        if rows:
            self.names.add(self._card(*rows, classes=("plain",)))
        self.names.show_all()

    # ---- history

    def _history(self):
        self.search = Gtk.SearchEntry()
        self.search_field = with_hint(self.search, "Search", "icon")
        self.search.connect("search-changed", lambda _w: self._draw_history())
        self.entries, self.shown = [], PAGE_SIZE
        self.drawn = None  # the history that is on the page
        self.list = box()
        keep, _ = self._switch_row("history", "Save history", ABOUT["history"])
        self.clear_all = button("Clear all", "quiet", on_click=self._clear_history)
        self.clear_all.set_halign(Gtk.Align.CENTER)
        return box(self.search_field, self.list, self._card(keep), self.clear_all, spacing=16, classes=("page",))

    def _fill_history(self):
        self.search.set_text("")
        self.entries = self.settings.history()
        now = (time.strftime("%x"), list(self.entries))  # with the date, because entries say "Yesterday"
        if now == self.drawn:
            return
        self.drawn = now
        self.shown = FIRST_ENTRIES
        self._draw_history()

        def rest():
            if self.shown == FIRST_ENTRIES:
                self.shown = PAGE_SIZE
                self._draw_history()
            return False

        if len(self.entries) > FIRST_ENTRIES:
            GLib.timeout_add(FADE_MS + 100, rest)

    def _draw_history(self):
        clear(self.list)
        find = self.search.get_text().strip().lower()
        found = [e for e in self.entries if find in e.get("text", "").lower()]
        if found:
            self.list.add(self._card(*(self._entry_row(e) for e in found[:self.shown]), classes=("plain",)))
        else:
            empty = label("Nothing found" if find else "Nothing here yet", "empty")
            empty.set_xalign(0.5)
            self.list.add(empty)
        if len(found) > self.shown:
            def more():
                self.shown += PAGE_SIZE
                self._draw_history()

            older = button("Show older", "quiet", on_click=more)
            older.set_halign(Gtk.Align.CENTER)
            older.set_margin_top(12)
            self.list.add(older)
        self.search_field.set_visible(bool(self.entries))
        self.clear_all.set_visible(bool(self.entries))
        self.list.show_all()

    def _entry_row(self, e):
        """Click to copy."""
        when = label(ago(e.get("t", 0)) + (f"  ·  {e['app']}" if e.get("app") else ""), "about", lines=1)
        when.set_hexpand(True)
        row = Gtk.Button()
        row.get_style_context().add_class("row")
        row.set_tooltip_text("Click to copy")
        row.add(box(label(e.get("text", ""), "said", wrap=True, lines=4), when, spacing=4))

        def copy(_b):
            Gtk.Clipboard.get_for_display(self.get_display(), Gdk.SELECTION_CLIPBOARD).set_text(e["text"], -1)
            before = when.get_text()
            if before != "Copied":
                when.set_text("Copied")
                GLib.timeout_add(1200, lambda: when.get_parent() and when.set_text(before) and False)

        def delete(_b):
            self.settings.delete_history(e.get("t"))
            self.entries.remove(e)
            self._draw_history()

        row.connect("clicked", copy)
        gone = icon_button("close", "Delete", "delete", size=14)
        gone.set_halign(Gtk.Align.END)
        gone.set_valign(Gtk.Align.END)
        gone.connect("clicked", delete)
        over = Gtk.Overlay()
        over.add(row)
        over.add_overlay(gone)
        return over

    def _clear_history(self):
        """A second click confirms: this can't be undone."""
        if self.clear_all.get_label() == "Clear all":
            self.clear_all.set_label("Click again to delete everything")
            GLib.timeout_add_seconds(4, lambda: self.clear_all.set_label("Clear all") and False)
            return
        self.settings.delete_history()
        self.clear_all.set_label("Clear all")
        self._fill_history()

    # ------------------------------------------------------------ the two extras

    def _show_download(self):
        if "offline" not in self.rows:
            return
        p, on = yap_local.progress(), self.state["offline"]
        busy, failed = p["state"] == "downloading", on and p["state"] in ("error", "none")
        self._say("offline", f"Downloading… {p['percent']}%" if busy
                  else (p.get("error") or "The download stopped. Open yap again to continue.") if failed
                  else "Stays on while Groq is off" if on and not self.state["groq"] else "", bad=failed)
        self.bar.set_visible(busy)
        self.bar.set_fraction(p["percent"] / 100)
        self.delete_download.set_visible(p["state"] == "ready" and not on)
        if busy and not self.download_timer:
            self.download_timer = GLib.timeout_add(700, self._poll_download)

    def _poll_download(self):
        self.download_timer = 0
        self._show_download()
        return False

    def _delete_download(self):
        yap_local.remove()
        self._show_download()

    def _show_back(self):
        if "back" not in self.rows:
            return
        import yap_shell

        try:
            waiting = self.state["back"] and not yap_shell.running()
        except GLib.Error:
            waiting = False
        self._say("back", "Starts working the next time you log in" if waiting else "")


def prepare(display):
    """Load everything the window needs ahead of time, so that it opens at once."""
    window = YapWindow(display)
    window.realize()  # never shown
    window.destroy()


def main():
    GLib.set_prgname("yap")  # matches yap.desktop, so GNOME shows the right icon
    window = YapWindow()
    window.connect("destroy", Gtk.main_quit)
    window.open()
    Gtk.main()


if __name__ == "__main__":
    main()
