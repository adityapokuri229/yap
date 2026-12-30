// yap's helper inside GNOME Shell. Wayland apps can't see which window is focused, return to it or draw above
// other windows, so this does it for them. It only answers the yap app (the owner of APP on the session bus).
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const APP = 'io.github.adityapokuri229.yap';
const NAME = `${APP}.Shell`;
const PATH = '/io/github/adityapokuri229/yap/Shell';
const IFACE = `<node><interface name="${NAME}">
  <method name="Version"><arg type="u" direction="out"/></method>
  <method name="Focused"><arg type="s" direction="out"/></method>
  <method name="Activate"><arg type="t" direction="in"/><arg type="b" direction="out"/></method>
  <method name="Commit"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  <method name="LineBreak"/>
  <method name="Copy"><arg type="s" direction="in"/></method>
  <method name="Show"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="Level"><arg type="d" direction="in"/></method>
  <method name="Hide"/>
  <signal name="Clicked"><arg type="u"/></signal>
</interface></node>`;

const BARS = 5, BAR_W = 3, GAP = 3, MAX_H = 16;
const WEIGHT = [0.55, 0.85, 1, 0.8, 0.5];

class Pill {
    constructor(onClick) {
        this.box = new St.BoxLayout({style_class: 'yap-pill', visible: false, opacity: 0, track_hover: true});
        this._wave = new St.DrawingArea({width: BARS * (BAR_W + GAP) - GAP, height: MAX_H,
            y_align: Clutter.ActorAlign.CENTER, y_expand: true});
        this._dot = new St.Widget({style_class: 'yap-dot', y_align: Clutter.ActorAlign.CENTER, y_expand: true});
        this._label = new St.Label({y_align: Clutter.ActorAlign.CENTER, y_expand: true});
        this.box.add_child(this._wave);
        this.box.add_child(this._dot);
        this.box.add_child(this._label);
        this._wave.connect('repaint', () => this._draw());
        this.box.connect('button-release-event', (_a, event) => {
            if (this._state === 'ready')
                onClick(event.get_button());
            return Clutter.EVENT_STOP;
        });
        this._bars = Array(BARS).fill(0);
        this._level = 0;
        Main.layoutManager.addTopChrome(this.box);
    }

    show(state, text, x, y) {
        const monitor = Main.layoutManager.primaryMonitor;
        if (monitor)
            this.box.set_position(monitor.x + x, monitor.y + y);
        this._state = state;
        this.box.style_class = `yap-pill ${state}`;
        this.box.reactive = state === 'ready'; // otherwise clicks go to the window below
        this._wave.visible = state === 'rec' || state === 'work';
        this._dot.visible = !this._wave.visible;
        this._dot.style_class = `yap-dot ${state}`;
        this._label.text = text;
        this._label.visible = text !== '';
        if (this._wave.visible)
            this._animate();
        else
            this._stop();
        if (!this.box.visible) {
            this._level = 0;
            this.box.show();
        }
        this.box.ease({opacity: 255, duration: 90, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    }

    hide() {
        this._state = '';
        this.box.reactive = false;
        this.box.ease({opacity: 0, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD, onComplete: () => {
            this.box.hide();
            this._stop();
        }});
    }

    level(value) {
        this._level = value;
    }

    _animate() {
        this._timer ??= GLib.timeout_add(GLib.PRIORITY_DEFAULT, 33, () => {
            this._t = (this._t ?? 0) + 0.033;
            for (let i = 0; i < BARS; i++) {
                const wobble = 0.72 + 0.28 * Math.sin(this._t * (9 + i * 1.7) + i * 2.1);
                const target = this._level * WEIGHT[i] * wobble;
                this._bars[i] += (target - this._bars[i]) * 0.45;
            }
            this._wave.queue_repaint();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stop() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = null;
    }

    _draw() {
        const cr = this._wave.get_context();
        const [, h] = this._wave.get_surface_size();
        const working = this._state === 'work';
        for (let i = 0; i < BARS; i++) {
            if (working && i % 2)
                continue; // three dots that pulse one after another
            const alpha = working ? 0.35 + 0.65 * Math.max(0, Math.sin(this._t * 6 - i * 0.9)) : 0.95;
            const len = working ? 0 : Math.max(0, Math.min(1, this._bars[i])) * (MAX_H - BAR_W);
            const x = i * (BAR_W + GAP) + BAR_W / 2;
            cr.setSourceRGBA(0.957, 0.957, 0.961, alpha);
            cr.setLineWidth(BAR_W);
            cr.setLineCap(1); // round
            cr.moveTo(x, (h - len) / 2);
            cr.lineTo(x, (h + len) / 2 + 0.01);
            cr.stroke();
        }
        cr.$dispose();
    }

    destroy() {
        this._stop();
        this.box.destroy();
    }
}

export default class YapExtension extends Extension {
    enable() {
        this._pill = new Pill(button => this._dbus.emit_signal('Clicked', new GLib.Variant('(u)', [button])));
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, PATH);
        this._name = Gio.DBus.session.own_name(NAME, Gio.BusNameOwnerFlags.NONE, null, null);
        this._watch = Gio.DBus.session.watch_name(APP, Gio.BusNameWatcherFlags.NONE,
            (_c, _n, owner) => (this._app = owner),
            () => {
                this._app = null;
                this._pill?.hide(); // yap quit or crashed
            });
        const backend = Clutter.get_default_backend?.() ?? global.stage.get_context().get_backend();
        this._keyboard = backend.get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        for (const [method, signature] of [['Version', '(u)'], ['Focused', '(s)'], ['Activate', '(b)'],
            ['Commit', '(b)'], ['LineBreak'], ['Copy'], ['Show'], ['Level'], ['Hide']]) {
            this[`${method}Async`] = (args, invocation) => {
                if (invocation.get_sender() !== this._app) {
                    invocation.return_dbus_error(`${NAME}.Denied`, 'Only yap may call this');
                    return;
                }
                const value = this[`_${method}`](...args);
                invocation.return_value(signature ? new GLib.Variant(signature, [value]) : null);
            };
        }
    }

    disable() {
        this._dbus.unexport();
        this._dbus = null;
        Gio.DBus.session.unown_name(this._name);
        Gio.DBus.session.unwatch_name(this._watch);
        this._pill.destroy();
        this._pill = null;
        this._keyboard = null;
        this._app = null;
    }

    _Version() {
        return 1;
    }

    /** The focused window, whether it accepts text from an input method, and the character before the cursor. */
    _Focused() {
        const w = global.display.focus_window;
        if (!w)
            return '{}';
        const im = Main.inputMethod;
        const accepts = !!im.currentFocus;
        let before = '';
        if (accepts && im._surroundingText)
            before = [...im._surroundingText].slice(0, im._surroundingTextCursor ?? 0).pop() ?? '';
        return JSON.stringify({id: w.get_id(), app: w.get_wm_class() ?? '', title: w.get_title() ?? '',
            pid: w.get_pid(), im: accepts, before});
    }

    _Activate(id) {
        const w = global.get_window_actors().map(a => a.meta_window).find(m => m.get_id() === Number(id));
        if (w)
            Main.activateWindow(w);
        return !!w;
    }

    _Commit(text) {
        if (!Main.inputMethod.currentFocus)
            return false;
        Main.inputMethod.commit(text);
        return true;
    }

    _LineBreak() { // Shift+Enter: a plain Enter would send the message in chat apps
        const press = (key, state) => this._keyboard.notify_keyval(GLib.get_monotonic_time(), key, state);
        press(Clutter.KEY_Shift_L, Clutter.KeyState.PRESSED);
        press(Clutter.KEY_Return, Clutter.KeyState.PRESSED);
        press(Clutter.KEY_Return, Clutter.KeyState.RELEASED);
        press(Clutter.KEY_Shift_L, Clutter.KeyState.RELEASED);
    }

    _Copy(text) {
        St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, text);
    }

    _Show(state, text, x, y) {
        this._pill.show(state, text, x, y);
    }

    _Level(value) {
        this._pill.level(value);
    }

    _Hide() {
        this._pill.hide();
    }
}
