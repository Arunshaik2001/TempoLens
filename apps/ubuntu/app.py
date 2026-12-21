#!/usr/bin/python3
import datetime as dt
import hashlib
from functools import lru_cache
import math
import cairo
import os
from grouping import aggregate_rows, mode_breakdown
import weekly
from browser_activity import project
from extension_ids import store_url
import json
from pathlib import Path
import subprocess
import sys
import threading

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from tracker import Tracker, ROOT, SYSTEM
from sync_client import load_pairing, parse_pairing, sync_once
from sync import SyncServer, local_address, tailscale_address, vpn_ipv4, private_write

HERE = Path(__file__).resolve().parent

def duration(value):
    seconds = max(0, int(value))
    minutes = seconds // 60
    return f"{minutes // 60}h {minutes % 60}m" if minutes >= 60 else f"{minutes}m" if minutes else f"{seconds}s"

def exact_time(value):
    hours, seconds = divmod(max(0, int(value)), 3600)
    minutes, seconds = divmod(seconds, 60)
    return (f"{hours}h " if hours else "") + (f"{minutes}m " if hours or minutes else "") + f"{seconds}s"


def hour_at(x, width):
    return max(0, min(23, int((x + 1.5) * 24 / (width + 3))))


def label(text, style=None, xalign=0):
    w = Gtk.Label(label=str(text), xalign=xalign)
    if style: w.add_css_class(style)
    if style == "muted" and len(str(text)) > 40:
        w.set_wrap(True)
        w.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return w

def box(vertical=True, spacing=12):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)

def button(text, action, style=None):
    b = Gtk.Button(label=text)
    b.add_css_class("glass-action")
    if style: b.add_css_class(style)
    b.connect("clicked", lambda *_: action())
    return b

def sync_button(text, action, icon=None, style=None):
    control = button(text, action, style)
    control.add_css_class("sync-action")
    control.set_halign(Gtk.Align.START)
    control.set_valign(Gtk.Align.CENTER)
    if icon:
        row = box(False, 7)
        row.append(Gtk.Image.new_from_icon_name(icon))
        row.append(label(text))
        control.set_child(row)
        control.update_property([Gtk.AccessibleProperty.LABEL], [text])
    return control

def expand(widget):
    widget.set_hexpand(True)
    return widget

def card():
    w = box(True, 12)
    w.add_css_class("card")
    return w

@lru_cache(maxsize=256)
def icon_texture(path, modified):
    # A replacement from browser or device sync invalidates this entry.
    return Gdk.Texture.new_from_filename(str(path))


MOTION_US = 220_000

def ease_motion(t):
    return 1 - (1 - max(0, min(1, t))) ** 3

def animations_enabled():
    return Gtk.Settings.get_default().get_property("gtk-enable-animations")

class AmbientCanvas(Gtk.DrawingArea):
    # Move small cached gradients behind the dashboard instead of recalculating
    # full-window gradients or refreshing the activity rows on every frame.
    lights = (
        ((.15, .04), (.57, .36), 14, (.39, .28, .80), (.73, .65, 1)),
        ((.90, .87), (.46, .65), 19, (.25, .50, .96), (.37, .61, 1)),
        ((.93, .16), (.54, -.08), 11, (.96, .39, .68), (.96, .39, .68)),
    )

    def __init__(self, window, style):
        super().__init__(can_target=False, hexpand=True, vexpand=True)
        self.window, self.style = window, style
        self.timer = 0
        self.elapsed = 0.0
        self.set_draw_func(self.draw_lights)
        window.connect("notify::is-active", self.update_motion)
        self.connect("map", self.update_motion)
        self.connect("unmap", self.update_motion)

    def update_motion(self, *_):
        moving = (self.get_mapped() and self.window.is_active() and animations_enabled()
                  and not self.style.get_high_contrast())
        if moving and not self.timer:
            self.last = GLib.get_monotonic_time()
            self.timer = GLib.timeout_add(66, self.advance)
        elif not moving and self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.queue_draw()

    def advance(self):
        now = GLib.get_monotonic_time()
        self.elapsed += min(.15, (now - self.last) / 1_000_000)
        self.last = now
        self.queue_draw()
        return True

    @staticmethod
    @lru_cache(maxsize=6)
    def glow(rgb):
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 256, 256)
        ctx = cairo.Context(surface)
        gradient = cairo.RadialGradient(128, 128, 0, 128, 128, 128)
        for stop, alpha in ((0, 1), (.5, .56), (1, 0)):
            gradient.add_color_stop_rgba(stop, *rgb, alpha)
        ctx.set_source(gradient)
        ctx.paint()
        return surface

    def draw_lights(self, _, cr, width, height):
        if self.style.get_high_contrast():
            return
        dark = self.style.get_dark()
        radius = min(800, max(width, height) * .54)
        strengths = (.27, .23, .17) if dark else (.28, .21, .16)
        for (start, end, seconds, light, night), strength in zip(self.lights, strengths):
            t = (1 - math.cos(math.pi * self.elapsed / seconds)) / 2
            x, y = (a + (b - a) * t for a, b in zip(start, end))
            cr.save()
            cr.translate(x * width - radius, y * height - radius)
            cr.scale(radius / 128, radius / 128)
            cr.set_source_surface(self.glow(night if dark else light), 0, 0)
            cr.paint_with_alpha(strength)
            cr.restore()


class SmoothSwitch(Gtk.ToggleButton):
    """Keyboard-operable switch with an interruptible, frame-clock animation."""
    def __init__(self, active=False, **kwargs):
        super().__init__(**kwargs)
        self.add_css_class("smooth-switch")
        self.position = float(active)
        self.start_position = self.position
        self.started = 0
        self.animation_id = 0
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_content_width(42)
        self.canvas.set_content_height(24)
        self.canvas.set_draw_func(self.draw_switch)
        self.set_child(self.canvas)
        self.set_active(active)
        self.connect("toggled", self.changed)

    def changed(self, *_):
        if self.animation_id:
            self.remove_tick_callback(self.animation_id)
            self.animation_id = 0
        self.start_position = self.position
        self.started = GLib.get_monotonic_time()
        if not animations_enabled() or not self.get_mapped():
            self.position = float(self.get_active())
            self.canvas.queue_draw()
            return
        self.animation_id = self.add_tick_callback(self.advance)

    def advance(self, _widget, clock):
        t = min(1, max(0, clock.get_frame_time() - self.started) / MOTION_US)
        self.position = self.start_position + (float(self.get_active()) - self.start_position) * ease_motion(t)
        self.canvas.queue_draw()
        if t >= 1:
            self.animation_id = 0
            return False
        return True

    def draw_switch(self, _area, cr, width, height):
        radius = min(12, height / 2)
        cr.new_sub_path()
        cr.arc(width - radius, radius, radius - 1, -math.pi / 2, math.pi / 2)
        cr.arc(radius, radius, radius - 1, math.pi / 2, 3 * math.pi / 2)
        cr.close_path()
        t = self.position
        dark = Adw.StyleManager.get_default().get_dark()
        if dark:
            cr.set_source_rgb(0.34 + 0.40*t, 0.39 + 0.27*t, 0.50 + 0.50*t)
        else:
            cr.set_source_rgb(0.48 + 0.12*t, 0.49 - 0.05*t, 0.58 + 0.38*t)
        cr.fill()
        cr.arc(radius + t * (width - 2*radius), radius, radius - 3, 0, 2*math.pi)
        if dark:
            cr.set_source_rgb(1 - 0.88*t, 1 - 0.92*t, 1 - 0.78*t)
        else:
            cr.set_source_rgb(1, 1, 1)
        cr.fill()

def smooth_segments(options, current, changed):
    group = box(False, 3)
    group.add_css_class("segments")
    first = None
    for value in options:
        item = Gtk.ToggleButton(label=value)
        item.add_css_class("segment")
        item.set_hexpand(True)
        if first: item.set_group(first)
        else: first = item
        item.set_active(value == current)
        def select(widget, choice=value):
            if widget.get_active(): changed(choice)
        item.connect("toggled", select)
        group.append(item)
    return group

CSS = """
window, .root { background: #f5f5fa; color: #252638; }
.welcome .card, .welcome .heading { color: #252638; }
.welcome.dark .card, .welcome.dark .heading { color: #edf0fa; }
.welcome button.setup-action { background: #6344bd; color: white; padding: 10px 16px; }
.welcome button.setup-action:hover { background: #50349f; }
.welcome.dark button.setup-action { background: #b6a5ff; color: #211741; }
.welcome.dark button.setup-action:hover { background: #c9bcff; }
.root.dark { background: #11131b; color: #edf0fa; }
.sidebar, .card, .activity-row, .segments, .hero {
    background: linear-gradient(to bottom right, alpha(white,0.92), alpha(white,0.60));
    border: 1px solid alpha(white,0.86);
    box-shadow: inset 0 1px alpha(white,0.52), 0 4px 14px alpha(#352465,0.07);
}
.dark .sidebar, .dark .card, .dark .activity-row, .dark .segments, .dark .hero {
    background: linear-gradient(to bottom right, alpha(#303247,0.86), alpha(#202231,0.72));
    border-color: alpha(white,0.12);
    box-shadow: inset 0 1px alpha(white,0.06), 0 4px 14px alpha(black,0.12);
}
.sidebar { margin: 12px 0 12px 12px; padding: 20px 7px; border-radius: 28px; }
.sidebar .eyebrow { margin-left: 5px; }
.sidebar .tracking-panel {
    border-radius: 14px; padding: 12px; margin: 6px 3px 0;
    border: 1px solid alpha(#9388bd,0.24); background: alpha(#9388bd,0.09);
}
.sidebar .tracking-state { font-size: 13px; font-weight: 600; }
.sidebar .tracking-dot { background: #188764; border-radius: 50%; min-width: 9px; min-height: 9px; }
.dark .sidebar .tracking-dot { background: #72e4c9; }
.sidebar .tracking-dot.paused { background: #bf650c; }
.dark .sidebar .tracking-dot.paused { background: #ffb45e; }
.sidebar button.tracking-action { padding: 2px 5px; min-height: 22px; font-size: 12px; font-weight: 500; }
.sidebar .brand { font-size: 16px; }
.content { padding: 26px 24px; }
.card { border-radius: 23px; padding: 18px; }
.hero { border-radius: 23px; padding: 22px;
    background: linear-gradient(to bottom right, alpha(#e4dcff,0.94), alpha(#fafbff,0.84)); }
.dark .hero { background: linear-gradient(to bottom right, alpha(#443463,0.88), alpha(#242839,0.86)); }
.activity-row, .dark .activity-row {
    border-radius: 16px; padding: 12px; box-shadow: none;
    transition: border-color 220ms ease-out, background-color 220ms ease-out;
}
.root .activity-row:hover { border-color: #a995ff; background-color: alpha(#a995ff,0.15); }
.content dropdown > button, .content button.glass-action, .content entry {
    border-radius: 18px; border: 1px solid alpha(#9284bf,0.28);
    box-shadow: inset 0 1px alpha(white,0.16);
    transition: background-color 220ms ease-out, border-color 220ms ease-out;
}
.content dropdown > button:hover, .content button.glass-action:hover { border-color: #a995ff; }
.content button.sync-action { font-size: 14px; font-weight: 600; min-height: 22px;
    min-width: 0; padding: 5px 13px; border-radius: 11px; }
.content button.sync-action.reset { background: transparent; box-shadow: none; color: #a2374b; }
.dark .content button.sync-action.reset { color: #ffadb9; }
.content button.sync-action.reset:hover { background: alpha(#ec6378,0.12); border-color: #ec6378; }
.content entry.sync-address { border-radius: 11px; font-size: 15px; }
.title { font-size: 32px; font-weight: 750; }
.brand { font-size: 19px; font-weight: 750; }
.metric { font-size: 42px; font-weight: 700; }
.heading { font-size: 17px; font-weight: 700; }
.muted { color: #666a80; font-size: 12px; }
.dark .muted { color: #a0a5bd; }
.eyebrow { color: #696580; font-size: 10px; font-weight: 700; letter-spacing: 1px; }
.dark .eyebrow { color: #aaa5c6; }
.time-tip { background: #27233e; color: #ffffff; padding: 7px 12px;
    border-radius: 10px; font-size: 12px; font-weight: 600; }
.dark .time-tip { background: #eeeaff; color: #252039; }
.nav { transition: background-color 180ms ease-out, color 180ms ease-out; }
button.smooth-switch { padding: 0; margin: 0; min-width: 42px; min-height: 24px;
    border: none; background: transparent; box-shadow: none; }
button.smooth-switch:focus-visible { outline: 2px solid #a995ff; }
.segments { border-radius: 16px; padding: 4px; }
button.segment { border: none; box-shadow: none; background: transparent; border-radius: 13px;
    padding: 7px 12px; transition: background-color 180ms ease-out, color 180ms ease-out; }
button.segment:checked { background: alpha(#a995ff, 0.28); color: #6945b7; }
.dark button.segment:checked { color: #eee8ff; }
button.nav { font-size: 14px; padding: 10px 8px; border-radius: 24px;
    border: 1px solid transparent; background: transparent; box-shadow: none;
    transition: background-color 180ms ease-out, color 180ms ease-out, border-color 180ms ease-out; }
button.nav:hover { background-color: alpha(#9776ef,0.12); }
button.nav:checked { background-color: alpha(#8861e9,0.18); border-color: alpha(#8354dc,0.18); color: #5031a7; }
.dark button.nav:checked { background-color: alpha(#b69aff,0.20); color: #e3d9ff; }
button.nav:active { background-color: alpha(#9672fa,0.31); }
.accent { background: #6646c7; color: white; font-weight: 700; }
.dark .accent { background: #b6a5ff; color: #211741; }
progressbar progress { background: linear-gradient(to right, #7454de, #aa91fc);
    border-radius: 8px; min-height: 5px; }
progressbar.sites progress { background: linear-gradient(to right, #427bd8, #7fb9ff); }
progressbar trough { background: alpha(#948bb8,0.18); border-radius: 8px; min-height: 5px; }
window.tempo-night { background: #0c101a; color: #f3f5fc; }
window.tempo-night headerbar { background: #131926; color: #edf2ff; box-shadow: inset 0 -1px #30384e; }
.root:not(.dark):not(.contrast) .peak { color: #006453; font-weight: 600; font-size: 13px; }
.root:not(.dark):not(.contrast) .axis { color: #56516f; font-size: 11px; }
.dark:not(.contrast) .peak { color: #85ece1; font-weight: 600; font-size: 13px; }
.dark:not(.contrast) .axis { color: #c4cbe2; font-size: 11px; }
.dark:not(.contrast) .rank-time.app-time, .dark:not(.contrast) image.app-time { color: #c9baff; }
.dark:not(.contrast) .rank-time.site-time, .dark:not(.contrast) image.site-time { color: #8edaff; }
.dark:not(.contrast) .rank-time { font-size: 14px; font-weight: 600; font-feature-settings: "tnum"; }
/* Dark appearance: opaque navigation, raised panels and inset controls. */
.root.dark:not(.contrast) {
    color: #f3f5fc; background-color: #0c101a;
}
.dark:not(.contrast) .sidebar {
    background: linear-gradient(to bottom, #191d30, #121725);
    border-color: #30384e; box-shadow: inset 0 1px alpha(white,0.04);
}
.dark:not(.contrast) .card, .dark:not(.contrast) .activity-row {
    background: linear-gradient(to bottom right, #1e2536, #181f2e);
    color: #f3f5fc; border-color: #333d53;
    box-shadow: inset 0 1px alpha(white,0.035), 0 3px 9px alpha(black,0.13);
}
.dark:not(.contrast) .card .card { background: #161d2b; border-color: #2e394f; }
.dark:not(.contrast) .activity-row:hover { background: #252e43; border-color: #7468ad; }
.dark:not(.contrast) .hero {
    background: linear-gradient(to bottom right, #302952, #222640 48%, #143342);
    border-color: #514b78; box-shadow: inset 0 1px alpha(white,0.075), 0 5px 14px alpha(black,0.16);
}
.dark:not(.contrast) .site-badge { background: #d1daed; border-radius: 9px; padding: 3px; }
.dark:not(.contrast) .metric { color: #faf8ff; }
.dark:not(.contrast) .muted { color: #b6c1d7; }
.dark:not(.contrast) .eyebrow { color: #c4b7ff; }
.dark:not(.contrast) button.nav, .dark:not(.contrast) button.segment { color: #bbc5dc; }
.dark:not(.contrast) button.nav:hover, .dark:not(.contrast) button.segment:hover {
    color: #f7f8ff; background: #282f47;
}
.dark:not(.contrast) .segments { background: #111725; border-color: #303950; box-shadow: none; }
.dark:not(.contrast) button.nav:checked, .dark:not(.contrast) button.segment:checked {
    color: #f6f3ff; background: linear-gradient(to right, #44386c, #312c53);
    border-color: #60548e; box-shadow: inset 0 1px alpha(white,0.05);
}
.dark:not(.contrast) button.nav:checked image { color: #d1bdff; }
.dark:not(.contrast) .content entry, .dark:not(.contrast) .content searchentry {
    background: #101623; color: #eef2ff; border-color: #404b64; box-shadow: none;
}
.dark:not(.contrast) .content entry:focus-within, .dark:not(.contrast) .content searchentry:focus-within {
    border-color: #b59cff; box-shadow: 0 0 0 2px alpha(#a68aff,0.18);
}
.dark:not(.contrast) .content dropdown > button,
.dark:not(.contrast) .content button.glass-action:not(.accent):not(.reset):not(.suggested-action) {
    background: #293349; color: #edf2ff; border-color: #424e68; box-shadow: inset 0 1px alpha(white,0.045);
}
.dark:not(.contrast) .content dropdown > button:hover,
.dark:not(.contrast) .content button.glass-action:not(.accent):not(.reset):not(.suggested-action):hover {
    background: #35405b; border-color: #8376bc;
}
.dark:not(.contrast) .content button.accent, .dark:not(.contrast) .content button.suggested-action {
    background: #bba7ff; color: #1e1538; border-color: #cbbaff;
}
.dark:not(.contrast) .content button.accent:hover, .dark:not(.contrast) .content button.suggested-action:hover {
    background: #d1c2ff;
}
.dark:not(.contrast) progressbar trough { background: #343e55; }
.dark:not(.contrast) progressbar progress { background: linear-gradient(to right, #9474ff, #c9afff); }
.dark:not(.contrast) progressbar.sites progress { background: linear-gradient(to right, #519cfa, #7ed9ff); }
.dark:not(.contrast) separator { background: #37425a; }
.root.contrast, .root.contrast .sidebar, .root.contrast .card, .root.contrast .hero,
.root.contrast .segments, .root.contrast .activity-row {
    background: @window_bg_color; color: @window_fg_color; border-color: currentColor; box-shadow: none;
}
.root.contrast .nav:checked, .root.contrast .segment:checked {
    background: @accent_bg_color; color: @accent_fg_color;
}
.root.contrast .muted, .root.contrast .eyebrow { color: @window_fg_color; }
.root.no-motion * { transition: none; }
"""

class TempoApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="local.tempolens.Desktop", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.tracker = None
        self.server = None
        self.window = None
        self.page = "Today"
        self.scope = "all"
        self.expanded_devices = {"local"}
        self.expanded_reports = {"local"}
        self.compact_lists = False
        self.tip_owner = None
        self.last_view = None
        self.pending_view = 0
        self.render_devices = None
        self.bar_targets = []
        self.kind = "app"
        self.search = ""
        self.theme = "System"
        self.settings = {}
        self.last_draw = 0
        self.peer_signature = ""
        self.retry_running = False
        self.check_source = 0
        self.refresh_source = 0
        self.check_interval = 0
        self.background_start = "--background" in sys.argv

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()
        for name, callback in (("dashboard", lambda: self.activate()),
                               ("toggle-pause", self.toggle_pause), ("stop", self.stop)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _parameter, fn=callback: fn())
            self.add_action(action)
        action = Gio.SimpleAction.new("weekly-report", GLib.VariantType.new("s"))
        action.connect("activate", self.open_weekly)
        self.add_action(action)
        self.tracker = Tracker()
        self.server = SyncServer(ROOT, lambda: self.tracker.snapshot(include_icons=True))
        self.server.on_sync = lambda: GLib.idle_add(self.host_did_sync)
        self.host_server = self.server
        self.server.device_id = self.tracker.id
        self.history_file = ROOT / "handoff.json"
        if self.history_file.exists():
            self.server.handoff = json.loads(self.history_file.read_text())
        config = ROOT / "ui.json"
        if config.exists(): self.settings = json.loads(config.read_text())
        self.theme = self.settings.get("theme", "System")
        self.style = Adw.StyleManager.get_default()
        self.apply_theme()
        self.style.connect("notify::dark", self.theme_changed)
        self.style.connect("notify::high-contrast", self.theme_changed)
        Gtk.Settings.get_default().connect("notify::gtk-enable-animations", self.theme_changed)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.tracker.install_watchers()
        self.tracker.tick()
        self.schedule_checks()
        self.check_weekly()
        self.client_busy = False
        self.client_message = ""
        self.client_file = ROOT / "client-pairing.json"
        self.client_pair = None
        if self.client_file.exists():
            try:
                self.client_pair = load_pairing(self.client_file, self.settings.get("syncTransport", "local"))
            except (ValueError, OSError):
                self.client_message = "Couldn’t restore the saved connection. Please pair again."
        self.enter_code = bool(self.client_pair or self.client_message)
        GLib.timeout_add_seconds(60, self.retry_sync)
        if self.client_pair:
            self.settings["syncEnabled"] = False
            self.server = self.client_store(self.client_pair)
            self.sync_client()

        if self.settings.get("syncEnabled"):
            if self.settings.get("syncTransport") == "tailscale":
                self.retry_sync()
            else:
                try: self.start_sync_server()
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
                    self.settings["syncError"] = str(e)

    def schedule_checks(self):
        if self.tracker.locked or not self.tracker.bridge:
            interval = 15
        elif not self.tracker.events:
            interval = 2
        else:
            interval = 15 if self.tracker.on_battery() else 5
        if self.check_source and interval == self.check_interval: return
        if self.check_source: GLib.source_remove(self.check_source)
        self.check_interval = interval
        self.check_source = GLib.timeout_add_seconds(interval, self.periodic_check)

    def periodic_check(self):
        self.check_source = 0
        self.tracker.tick()
        self.check_weekly()
        self.schedule_checks()
        return GLib.SOURCE_REMOVE

    def autostart_file(self):
        config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        return config / "autostart/tempolens.desktop"

    def set_autostart(self, enabled):
        path = self.autostart_file()
        if not enabled:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        value = str(HERE / "app.py")
        for char in (chr(92), chr(34), chr(96), chr(36)):
            value = value.replace(char, chr(92) + char)
        path.write_text('[Desktop Entry]\nType=Application\nName=TempoLens\n'
                        'Comment=Start activity tracking after login\n'
                        'Exec=/usr/bin/python3 "' + value + '" --background\n'
                        'Terminal=false\nX-GNOME-Autostart-enabled=true\n')

    def start_sync_server(self, transport=None, tail_ip=None):
        self.server.start(transport or self.settings.get("syncTransport", "local"), tail_ip=tail_ip,
                          vpn_host=self.settings.get("vpnHost"), vpn_peer=self.settings.get("vpnPeer"))

    def client_store(self, pair):
        # The server republishes its peers. Never mix downloaded client data into that store.
        fingerprint = pair["fingerprint"]
        store = SyncServer(ROOT / "clients" / fingerprint, self.host_server.snapshot)
        store.icon_dir = ROOT / "Icons"
        return store

    def sync_client(self, candidate=None):
        pair = candidate or self.client_pair
        if not pair or self.client_busy:
            return
        store = self.client_store(pair) if candidate else self.server
        history = self.visible_peers() if candidate else None
        self.client_busy = True
        self.client_message = "Syncing…"
        if hasattr(self, "scroll") and self.page == "Device sync":
            self.render()
        def finish(error):
            self.client_busy = False
            self.client_message = error
            if not error and candidate:
                self.server = store
                self.client_pair = pair
                self.scope = "all"
                self.settings.pop("syncError", None)
                self.save_ui()
            if hasattr(self, "scroll") and self.page == "Device sync":
                self.render()
            return False
        def send():
            try:
                sync_once(store, pair, history)
                if candidate:
                    private_write(self.client_file, pair)
            except ValueError as error:
                message = str(error)
            except Exception:
                message = "Sync failed. Check that the server is running and reachable."
            else:
                message = ""
            GLib.idle_add(finish, message)
        threading.Thread(target=send, daemon=True).start()

    def disconnect_client(self):
        if self.client_busy: return
        self.host_server.handoff.update(self.server.peers)
        private_write(self.history_file, self.host_server.handoff)
        self.client_file.unlink(missing_ok=True)
        self.server = self.host_server
        self.scope = "all"
        self.client_pair = None
        self.client_message = ""
        self.render()

    def retry_sync(self):
        if self.client_pair:
            self.sync_client()
            return True
        if self.retry_running or self.server.server or not self.settings.get("syncEnabled"):
            return True
        if self.settings.get("syncTransport") != "tailscale":
            try: self.start_sync_server()
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
                self.settings["syncError"] = str(e)
            else:
                self.settings.pop("syncError", None)
                self.save_ui()
            return True
        self.retry_running = True
        def discover():
            address = tailscale_address()
            GLib.idle_add(self.finish_sync_retry, address)
        threading.Thread(target=discover, daemon=True).start()
        return True

    def finish_sync_retry(self, address):
        self.retry_running = False
        if (not address or self.server.server or not self.settings.get("syncEnabled")
                or self.settings.get("syncTransport") != "tailscale"):
            return False
        try:
            self.start_sync_server("tailscale", tail_ip=address)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
            self.settings["syncError"] = str(e)
        else:
            self.settings.pop("syncError", None)
        self.save_ui()
        if self.page == "Device sync" and self.window and self.window.get_visible():
            self.render()
        return False

    def do_activate(self):
        if self.background_start:
            self.background_start = False
            return
        if not self.settings.get("notificationOnboardingComplete"):
            self.show_permission_setup()
            return
        if not self.window:
            self.window = Adw.ApplicationWindow(application=self, title="TempoLens")
            self.window.set_default_size(1060, 740)
            self.window.connect("close-request", self.hide_window)
            outer = box(True, 0)
            header = Adw.HeaderBar()
            header.set_title_widget(Adw.WindowTitle.new("TempoLens", "Activity monitor"))
            outer.append(header)
            self.root = Gtk.Overlay(hexpand=True, vexpand=True)
            self.ambience = AmbientCanvas(self.window, self.style)
            self.root.set_child(self.ambience)
            dashboard = box(False, 0)
            self.root.add_overlay(dashboard)
            self.root.set_measure_overlay(dashboard, True)
            self.root.add_css_class("root")
            outer.append(expand(self.root))
            self.window.set_content(outer)
            self.theme_changed()
            self.sidebar = box(True, 6)
            self.sidebar.add_css_class("sidebar")
            self.sidebar.set_hexpand(False)
            self.sidebar.set_size_request(200, -1)
            dashboard.append(self.sidebar)
            brand = box(True, 3)
            brand.set_margin_bottom(24)
            identity = box(False, 6)
            mark = Gtk.Image.new_from_file(str(HERE / "browser-extension/icon.png"))
            mark.set_pixel_size(28)
            identity.append(mark)
            identity.append(label("TempoLens", "brand"))
            brand.append(identity)
            brand.append(label("Activity monitor", "muted"))
            self.sidebar.append(brand)
            self.sidebar.append(label("WORKSPACE", "eyebrow"))
            first = None
            sections = (
                ("Today", "view-grid-symbolic"),
                ("Weekly insights", "x-office-calendar-symbolic"),
                ("History", "document-open-recent-symbolic"),
                ("Applications", "view-app-grid-symbolic"),
                ("Browsers", "web-browser-symbolic"),
                ("Device sync", "emblem-synchronizing-symbolic"),
                ("Settings", "emblem-system-symbolic"),
            )
            for name, icon in sections:
                b = Gtk.ToggleButton()
                row = box(False, 7)
                image = Gtk.Image.new_from_icon_name(icon)
                image.set_pixel_size(16)
                row.append(image)
                row.append(expand(label(name)))
                b.set_child(row)
                b.add_css_class("nav")
                b.set_halign(Gtk.Align.FILL)
                if first: b.set_group(first)
                else: first = b
                b.connect("toggled", self.navigate, name)
                self.sidebar.append(b)
                if name == self.page: b.set_active(True)
            self.sidebar.append(self.tracking_panel())
            self.scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
            self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.setup_overlay()
            dashboard.append(self.overlay)
            self.scroll.get_hadjustment().connect("notify::page-size", self.resize_lists)
            self.render()
        self.window.present()
        if not self.refresh_source:
            self.refresh_source = GLib.timeout_add_seconds(15, self.refresh)

    def setup_overlay(self):
        self.overlay = Gtk.Overlay(hexpand=True, vexpand=True)
        self.overlay.set_child(self.scroll)
        self.pages = Gtk.Stack(hhomogeneous=False, vhomogeneous=False)
        self.pages.connect("notify::transition-running", self.release_previous)
        self.scroll.set_child(self.pages)
        self.tip_layer = Gtk.Fixed(can_target=False, can_focus=False)
        self.overlay.add_overlay(self.tip_layer)
        self.overlay.set_clip_overlay(self.tip_layer, True)
        self.tip = label("", "time-tip", 0.5)
        self.tip.set_can_target(False)
        self.tip.set_ellipsize(3)
        self.tip.set_max_width_chars(50)
        self.tip.set_justify(Gtk.Justification.CENTER)
        self.tip_layer.put(self.tip, 0, 0)
        self.tip.set_visible(False)
        for adj in (self.scroll.get_vadjustment(), self.scroll.get_hadjustment()):
            adj.connect("value-changed", lambda *_: self.hide_tip())

    def hide_tip(self, owner=None):
        if owner is not None and owner is not self.tip_owner: return
        if self.tip_owner is not None:
            self.tip_owner.queue_draw()
            self.tip_owner = None
            self.tip.set_visible(False)

    def show_tip(self, owner, x, y, text):
        pos = owner.translate_coordinates(self.tip_layer, x, y)
        if not pos: return
        left, top = pos[-2:]
        self.tip_owner = owner
        self.tip.set_ellipsize(Pango.EllipsizeMode.NONE if "\n" in text else Pango.EllipsizeMode.END)
        if self.tip.get_text() != text or not self.tip.get_visible():
            self.tip.set_text(text)
            self.tip.set_visible(True)
            self.tip.set_size_request(-1, -1)
            self.tip_width = min(self.tip.measure(Gtk.Orientation.HORIZONTAL, -1).natural,
                                 max(1, self.overlay.get_width() - 12))
            self.tip.set_size_request(self.tip_width, -1)
        width = self.tip_width
        height = self.tip.measure(Gtk.Orientation.VERTICAL, width).natural
        left = min(max(6, left - width / 2), max(6, self.overlay.get_width() - width - 6))
        top = top - height - 8 if top >= height + 8 else top + 10
        self.tip_layer.move(self.tip, round(left), round(top))

    def bind_bar(self, widget, hover):
        motion = Gtk.EventControllerMotion.new()
        motion.connect("motion", lambda _, x, y: hover(widget, x))
        motion.connect("enter", lambda _, x, y: hover(widget, x))
        motion.connect("leave", lambda *_: self.hide_tip(widget))
        widget.connect("unmap", lambda *_: self.hide_tip(widget))
        widget.add_controller(motion)

    def release_previous(self, stack, *_):
        if stack.get_transition_running(): return
        current = stack.get_visible_child()
        for child in list(stack):
            if child != current:
                stack.remove(child)

    def queue_view(self, delay=0):
        # Let the current control finish its signal and animation before
        # replacing it. A second click supersedes the pending render.
        if self.pending_view:
            GLib.source_remove(self.pending_view)
        def apply():
            self.pending_view = 0
            self.render()
            return False
        self.pending_view = (GLib.timeout_add(delay, apply)
                             if delay and animations_enabled() else GLib.idle_add(apply))

    def animate_view(self, body):
        if not animations_enabled(): return
        targets = list(self.bar_targets)
        chart = self.hour_chart
        if not targets and chart is None: return
        for bar, _ in targets: bar.set_fraction(0)
        if chart is not None: chart.reveal = 0
        start = None
        def tick(widget, clock):
            nonlocal start
            now = clock.get_frame_time()
            if start is None: start = now
            t = min(1, (now - start) / 320_000)
            amount = ease_motion(t)
            if chart is not None:
                chart.reveal = amount
                chart.queue_draw()
            for bar, fraction in targets: bar.set_fraction(amount * fraction)
            return t < 1

        body.add_tick_callback(tick)

    def fade_content(self, widget):
        if not animations_enabled(): return
        start = GLib.get_monotonic_time()
        if getattr(widget, "fade_id", 0):
            widget.remove_tick_callback(widget.fade_id)
        widget.set_opacity(0.7)
        def tick(w, clock):
            t = min(1, max(0, clock.get_frame_time() - start) / MOTION_US)
            w.set_opacity(0.7 + 0.3 * ease_motion(t))
            if t >= 1: w.fade_id = 0
            return t < 1
        widget.fade_id = widget.add_tick_callback(tick)

    def hide_window(self, *_):
        self.tracker.save()
        self.window.hide()
        if self.refresh_source:
            GLib.source_remove(self.refresh_source)
            self.refresh_source = 0
        return True

    def theme_changed(self, *_):
        setup = getattr(self, "setup_window", None)
        if setup:
            if self.style.get_dark(): setup.add_css_class("dark")
            else: setup.remove_css_class("dark")
        if self.window and hasattr(self, "root"):
            if self.style.get_dark():
                self.window.add_css_class("tempo-night")
                self.root.add_css_class("dark")
            else:
                self.window.remove_css_class("tempo-night")
                self.root.remove_css_class("dark")

            self.ambience.update_motion()

        for surface in (setup, getattr(self, "root", None)):
            if surface is None: continue
            for name, enabled in (("contrast", self.style.get_high_contrast()),
                                  ("no-motion", not animations_enabled())):
                if enabled: surface.add_css_class(name)
                else: surface.remove_css_class(name)

    def apply_theme(self):
        schemes = {"System": Adw.ColorScheme.DEFAULT, "Light": Adw.ColorScheme.FORCE_LIGHT, "Dark": Adw.ColorScheme.FORCE_DARK}
        self.style.set_color_scheme(schemes.get(self.theme, Adw.ColorScheme.DEFAULT))

    def navigate(self, widget, name):
        if not widget.get_active() or self.page == name: return
        self.page = name
        self.search = ""
        if name == "Weekly insights": self.week_date = weekly.week_start(dt.date.today())
        if hasattr(self, "scroll"): self.render()

    def refresh(self):
        if self.tip_owner is not None or self.pending_view or self.pages.get_transition_running(): return True
        if self.window and self.window.get_visible():
            if self.page == "Settings" and hasattr(self, "permission_status_label"):
                self.permission_status_label.set_text(self.notification_status_text())
            if self.page in ("Today", "History"):
                adjustment = self.scroll.get_vadjustment()
                position = adjustment.get_value()
                self.render()
                GLib.idle_add(lambda: (adjustment.set_value(position), False)[1])
            elif self.page == "Browsers":
                self.render()
            elif self.page == "Device sync":
                signature = ",".join(sorted(self.server.peers))
                if signature != self.peer_signature:
                    self.peer_signature = signature
                    if not hasattr(self, "sync_host") or not self.sync_host.has_focus():
                        self.render()
        return True

    def resize_lists(self, adjustment, _):
        width = adjustment.get_page_size()
        if width <= 0 or (width < 760) == self.compact_lists:
            return
        GLib.idle_add(self.apply_list_width, adjustment)

    def apply_list_width(self, adjustment):
        width = adjustment.get_page_size()
        if width <= 0 or (width < 760) == self.compact_lists:
            return False
        self.compact_lists = width < 760
        if self.page in ("Today", "History", "Applications"):
            vertical = self.scroll.get_vadjustment()
            position = vertical.get_value()
            self.render()
            GLib.idle_add(lambda: (vertical.set_value(position), False)[1])

    def render(self):
        if not hasattr(self, "scroll"): return
        if self.pending_view:
            GLib.source_remove(self.pending_view)
            self.pending_view = 0
        self.hide_tip()
        self.bar_targets = []
        self.hour_chart = None
        self.pause_switch = None
        body = box(True, 20)
        body.add_css_class("content")
        # Share one snapshot across controls, current and prior week, and rows.
        self.render_devices = None
        try:
            if self.page in ("Today", "Weekly insights", "History", "Applications"):
                self.render_devices = self.devices()
            self.build_view(body)
        finally:
            self.render_devices = None
        view = (self.page, self.scope, self.kind, self.settings.get("mergeDevices", True),
                self.settings.get("mergeBrowsers", True), getattr(self, "report_date", None),
                getattr(self, "week_date", None), self.settings.get("reportTimes", {}).get(self.page),
                self.settings.get("syncTransport"), self.settings.get("syncEnabled"), getattr(self, "enter_code", False))
        different_page = self.last_view is None or self.page != self.last_view[0]
        transition = self.last_view is not None and view != self.last_view and animations_enabled()
        self.pages.set_transition_duration(205 if different_page else 165)
        self.pages.set_transition_type(Gtk.StackTransitionType.CROSSFADE if transition
                                       else Gtk.StackTransitionType.NONE)
        if different_page:
            self.scroll.get_vadjustment().set_value(0)
        # Cancel an interrupted transition before adding another page.
        if self.pages.get_transition_running():
            current = self.pages.get_visible_child()
            for child in list(self.pages):
                if child != current:
                    self.pages.remove(child)
        self.pages.add_child(body)
        self.pages.set_visible_child(body)
        self.release_previous(self.pages)
        if self.last_view is None:
            self.animate_view(body)
        self.last_view = view

    def build_view(self, body):
        if self.page == "Device sync":
            heading = box(False)
            heading.append(expand(label(self.page, "title")))
            self.sync_status = label("", "muted")
            heading.append(self.sync_status)
            body.append(heading)
            self.update_sync_status()
        else:
            body.append(label(self.page, "title"))
        if self.page == "Weekly insights": self.weekly_report(body)
        elif self.page in ("Today", "History"): self.report(body)
        elif self.page == "Applications": self.applications(body)
        elif self.page == "Browsers": self.browsers(body)
        elif self.page == "Device sync": self.sync_page(body)
        else: self.settings_page(body)

    def visible_peers(self):
        return {**self.server.peers, **getattr(self.server, "handoff", {})}

    def devices(self):
        if self.render_devices is not None:
            return self.render_devices
        return {"local": self.tracker.snapshot(), **self.visible_peers()}

    def buckets(self, include_installed=False):
        devices = self.devices()
        result = []
        for key, device in devices.items():
            if self.scope not in ("all", key): continue
            label_name = device["platform"] if len(devices) > 1 and self.scope == "all" else ""
            result.extend(dict(b, _device=key, _label=label_name)
                          for raw in device["buckets"].values()
                          for b in project(raw, self.settings.get("mergeBrowsers", True)))
            if include_installed:
                for app in device.get("inventory", []):
                    result.append(dict(app, day="", hour=0, kind="app", foreground=0, background=0,
                                       _device=key, _label=label_name))
        return result

    def device_controls(self, body, show_merge=True):
        devices = self.devices()
        if self.scope not in devices and self.scope != "all": self.scope = "all"
        options = box(False)
        options.append(label("Merge websites across browsers"))
        merge = SmoothSwitch(active=self.settings.get("mergeBrowsers", True), valign=Gtk.Align.CENTER)
        def change_browser_merge(widget, _):
            self.settings["mergeBrowsers"] = widget.get_active()
            self.save_ui()
            self.queue_view(180)
        merge.connect("notify::active", change_browser_merge)
        options.append(merge)
        body.append(options)
        if len(devices) < 2: return
        line = box(False)
        names = ["all"] + list(devices)
        combo = Gtk.DropDown.new_from_strings(["All devices", "This Ubuntu PC"] +
            [devices[k]["name"] + " · " + devices[k]["platform"] for k in names[2:]])
        combo.set_selected(names.index(self.scope))
        combo.connect("notify::selected", lambda w, _: self.change_scope(names[w.get_selected()]))
        line.append(combo)
        if self.scope == "all" and show_merge:
            toggle = SmoothSwitch(active=self.settings.get("mergeDevices", True), valign=Gtk.Align.CENTER)
            toggle.set_tooltip_text("Merge matching apps and websites")
            def change(w, _):
                self.settings["mergeDevices"] = w.get_active()
                self.save_ui()
                self.queue_view(180)
            toggle.connect("notify::active", change)
            line.append(label("Merge matching apps and websites"))
            line.append(toggle)
        body.append(line)

    def report_time_control(self):
        selections = self.settings.setdefault("reportTimes", {})
        mode = selections.get(self.page, "foreground")
        if mode not in weekly.TIME_MODES: mode = "foreground"
        picker = Gtk.DropDown.new_from_strings(list(weekly.TIME_LABELS))
        picker.set_selected(weekly.TIME_MODES.index(mode))
        picker.set_tooltip_text("Choose the time shown in this report")
        def change(widget, _):
            index = widget.get_selected()
            if index >= len(weekly.TIME_MODES): return
            selections[self.page] = weekly.TIME_MODES[index]
            self.save_ui()
            self.queue_view()
        picker.connect("notify::selected", change)
        controls = box(False, 6)
        controls.append(picker)
        info = Gtk.Image.new_from_icon_name("dialog-information-symbolic")
        info.set_size_request(24, 24)
        info.set_can_target(True)
        hint = {
            "foreground": "Time using the focused app, excluding idle time.",
            "background": "Time each app runs in the background, including idle time.",
            "both": "Foreground plus background time, summed across apps.",
        }[mode]
        info.update_property([Gtk.AccessibleProperty.LABEL], [hint])
        self.bind_bar(info, lambda icon, _: self.show_tip(icon, icon.get_width() / 2, 0, hint))
        controls.append(info)
        return mode, controls

    def report(self, body):
        self.device_controls(body)
        devices = self.devices()
        if not hasattr(self, "report_date"): self.report_date = dt.date.today()
        if self.page == "Today": day = dt.date.today().isoformat()
        else:
            nav = box(False)
            nav.append(button("‹", lambda: self.shift_day(-1)))
            nav.append(label(self.report_date.strftime("%A, %d %B %Y"), "heading"))
            nav.append(button("›", lambda: self.shift_day(1)))
            body.append(nav)
            day = self.report_date.isoformat()
        buckets = [b for b in self.buckets() if b["day"] == day]
        time_mode, time_picker = self.report_time_control()
        apps = [b for b in buckets if b["kind"] == "app" and
                not self.tracker.state["systemOverrides"].get(b["id"], b["system"])]
        total = sum(weekly.time_seconds(b, time_mode) for b in apps)
        hours = [sum(weekly.time_seconds(b, time_mode) for b in apps if b["hour"] == h) for h in range(24)]
        hero = box(False, 24)
        hero.add_css_class("hero")
        info = box(True, 4)
        info.append(time_picker)
        info.append(label(duration(total), "metric"))
        peak = hours.index(max(hours))
        if hours[peak]:
            summary = label(f"Peak {peak:02}:00 · {duration(hours[peak])}", "peak")
            info.append(summary)
        hero.append(info)
        chart = Gtk.DrawingArea(hexpand=True)
        chart.set_content_width(220)
        chart.set_content_height(100)
        self.hour_chart = chart
        chart.reveal = 1
        chart.hover_hour = None
        maximum = max(60, max(hours))

        def hover_hour(area, x):
            width = area.get_width()
            hour = hour_at(x, width)
            area.hover_hour = hour
            bar_width = (width + 3) / 24
            center = (hour + 0.5) * bar_width - 1.5
            height = area.get_height()
            top = height - max(3, (height - 8) * hours[hour] / maximum)
            self.show_tip(area, center, top,
                          f"{hour:02}:00–{(hour + 1) % 24:02}:00  ·  {exact_time(hours[hour])}")
            area.queue_draw()

        self.bind_bar(chart, hover_hour)
        def draw(_area, cr, width, height):
            gap = 3
            w = max(1, (width - 23 * gap) / 24)
            dark = Adw.StyleManager.get_default().get_dark()
            if dark:
                cr.set_source_rgba(0.8, 0.85, 1, 0.12)
                for n in range(4):
                    cr.rectangle(0, round(8 + n * (height - 8) / 4), width, 1)
                cr.fill()
            for i, value in enumerate(hours):
                h = max(3, (height - 8) * value / maximum * _area.reveal)
                if dark:
                    x, y = i * (w + gap), height - h
                    if self.tip_owner is _area and _area.hover_hour == i:
                        cr.set_source_rgb(0.56, 0.90, 1)
                    elif i == peak and value:
                        cr.set_source_rgb(0.48, 0.90, 0.84)
                    elif value:
                        gradient = cairo.LinearGradient(0, y, 0, height)
                        gradient.add_color_stop_rgb(0, 0.82, 0.73, 1)
                        gradient.add_color_stop_rgb(1, 0.55, 0.43, 0.96)
                        cr.set_source(gradient)
                    else:
                        cr.set_source_rgba(0.83, 0.80, 1, 0.30)
                    r = min(3, w / 2, h / 2)
                    cr.move_to(x, height)
                    cr.arc(x+r, y+r, r, math.pi, 1.5*math.pi)
                    cr.arc(x+w-r, y+r, r, 1.5*math.pi, 2*math.pi)
                    cr.line_to(x+w, height)
                    cr.fill()
                    continue
                if self.tip_owner is _area and _area.hover_hour == i:
                    cr.set_source_rgba(0.47, 0.32, 0.87, 1)
                elif i == peak and value:
                    cr.set_source_rgb(0.04, 0.52, 0.44)
                else:
                    cr.set_source_rgba(0.60, 0.49, 0.95, 0.9 if value else 0.20)
                cr.rectangle(i * (w + gap), height - h, w, h)
                cr.fill()
        chart.set_draw_func(draw)
        plot = box(True, 6)
        plot.append(chart)
        axis = box(False, 0)
        for hour in range(0, 25, 6):
            if hour:
                axis.append(expand(box(False, 0)))
            axis.append(label(f"{hour:02}:00", "axis"))
        plot.append(axis)
        hero.append(plot)
        body.append(hero)
        if self.scope == "all" and len(devices) > 1 and not self.settings.get("mergeDevices", True):
            for key, device in devices.items():
                title = "This Ubuntu PC" if key == "local" else device["name"] + " · " + device["platform"]
                section = Gtk.Expander()
                section.set_label_widget(label(title, "heading"))
                section.add_css_class("card")
                section.set_expanded(key in self.expanded_reports)

                def remember(widget, _, ident=key):
                    if widget.get_expanded():
                        self.expanded_reports.add(ident)
                    else:
                        self.expanded_reports.discard(ident)

                section.connect("notify::expanded", remember)
                items = [dict(b, _label="") for b in buckets if b["_device"] == key]
                rankings = self.report_columns(items, time_mode)
                rankings.set_margin_top(12)
                section.set_child(rankings)
                body.append(section)
        else:
            body.append(self.report_columns(buckets, time_mode))
        body.append(label("Website time is included in browser app time. Background time counts open apps while the device is awake and unlocked, including idle time.", "muted"))

    def limited_list(self, parent, items, key, make_item):
        """Keep long lists compact and reveal the remainder on demand."""
        if not hasattr(self, "expanded_lists"): self.expanded_lists = set()
        for item in items[:10]: parent.append(make_item(item))
        if len(items) <= 10: return
        extra = box(True, 8)
        reveal = Gtk.Revealer()
        reveal.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        reveal.set_transition_duration(230)
        reveal.set_child(extra)
        loaded = False
        def update(expanded):
            nonlocal loaded
            if expanded and not loaded:
                for item in items[10:]: extra.append(make_item(item))
                loaded = True
            reveal.set_reveal_child(expanded)
        toggle = Gtk.ToggleButton()
        toggle.add_css_class("segment")
        def changed(widget):
            expanded = widget.get_active()
            if expanded: self.expanded_lists.add(key)
            else: self.expanded_lists.discard(key)
            widget.set_label("Show less" if expanded else f"Show more · {len(items)}")
            update(expanded)
        toggle.set_active(key in self.expanded_lists)
        toggle.set_label("Show less" if toggle.get_active() else f"Show more · {len(items)}")
        update(toggle.get_active())
        toggle.connect("toggled", changed)
        parent.append(reveal)
        parent.append(toggle)

    def report_columns(self, buckets, time_mode):
        columns = box(self.compact_lists, 16)
        columns.set_homogeneous(not self.compact_lists)
        for kind, title in (("app", "Applications"), ("site", "Websites")):
            rows = self.aggregate(buckets, kind, visible=True, time_mode=time_mode)
            panel = card()
            panel.set_valign(Gtk.Align.START)
            header = box(False, 8)
            symbol = Gtk.Image(icon_name="view-grid-symbolic" if kind == "app" else "web-browser-symbolic")
            symbol.add_css_class(kind + "-time")
            Adw.StyleManager.get_default().bind_property("dark", symbol, "visible", GObject.BindingFlags.SYNC_CREATE)
            header.append(symbol)
            header.append(label(title, "heading"))
            panel.append(header)
            if not rows: panel.append(label("No activity yet", "muted"))
            maximum = max((r["total"] for r in rows), default=1)
            def make_rank(row, maximum=maximum, kind=kind):
                block = box(True, 6)
                block.append(self.row(row, with_mode=False, time_mode=time_mode))
                progress = Gtk.ProgressBar()
                if kind == "site": progress.add_css_class("sites")
                progress.set_size_request(-1, 12)
                fraction = min(1, row["total"] / max(1, maximum))
                progress.set_fraction(fraction)
                self.bar_targets.append((progress, fraction))
                block.append(progress)
                return block
            self.limited_list(panel, rows, self.page + ":rank:" + title, make_rank)
            columns.append(panel)
        return columns

    def change_scope(self, scope):
        if scope != self.scope:
            self.scope = scope
            self.queue_view()

    def shift_day(self, amount):
        target = self.report_date + dt.timedelta(days=amount)
        if target <= dt.date.today():
            self.report_date = target
            self.render()

    def aggregate(self, buckets, kind, visible=False, time_mode=None):
        return aggregate_rows(buckets, kind, self.tracker.state,
            self.scope == "all" and self.settings.get("mergeDevices", True), visible, time_mode)

    def row(self, row, with_mode, time_mode=None):
        line = box(False, 12)
        icon = Gtk.Image(pixel_size=32)
        ids = list(row["ids"])
        if row["kind"] == "app":
            aliases = {"com.brave.Browser":"brave_brave.desktop", "com.openai.codex":"chatgpt.desktop",
                       "com.google.Chrome":"google-chrome.desktop", "com.spotify.client":"spotify.desktop",
                       "com.microsoft.VSCode":"code.desktop", "org.mozilla.firefox":"firefox.desktop"}
            ids += [aliases[i] for i in row["ids"] if i in aliases]
        for ident in ids:
            key = ("app:" if row["kind"] == "app" else "") + ident
            path = ROOT / "Icons" / (hashlib.sha256(key.lower().encode()).hexdigest() + ".png")
            try:
                icon.set_from_paintable(icon_texture(path, path.stat().st_mtime_ns))
                if row["kind"] == "site": icon.add_css_class("site-badge")
                break
            except (OSError, GLib.Error):
                continue
        else:
            if row["kind"] == "site": icon.set_from_icon_name("web-browser-symbolic")
            else:
                for ident in ids:
                    try:
                        app = Gio.DesktopAppInfo.new(ident)
                        if app and app.get_icon():
                            icon.set_from_gicon(app.get_icon())
                            break
                    except (TypeError, GLib.Error): pass
                else:
                    icon = label(row["name"][:1].upper(), "heading")
                    icon.set_size_request(32, 32)
                    icon.set_xalign(0.5)
        icon.set_size_request(32, 32)
        icon.set_valign(Gtk.Align.CENTER)
        line.append(icon)
        info = expand(box(True, 3))
        info.set_valign(Gtk.Align.CENTER)
        title = label(row["name"])
        title.set_ellipsize(3)
        title.set_max_width_chars(32)
        info.append(title)
        timing = label(("System · " if row["system"] else "") + (
                       duration(row["total"]) + " · " + weekly.TIME_LABELS[weekly.TIME_MODES.index(time_mode)]
                       if time_mode else duration(row["foreground"]) + " foreground · " +
                       duration(row["background"]) + " background"), "muted")
        timing.set_wrap(True)
        timing.set_max_width_chars(44)
        info.append(timing)
        line.append(info)
        if with_mode:
            actions = box(False, 8)
            actions.set_valign(Gtk.Align.CENTER)
            modes = ["Foreground only", "Background only", "Both", "Excluded"]
            mode = row["mode"]
            def apply_mode(choice):
                for ident in row["ids"]:
                    self.tracker.state["modes"][row["kind"] + ":" + ident] = choice
                self.tracker.save()

            if mode == "Mixed":
                status = label("Mixed ⓘ", "muted")
                details = mode_breakdown(row, self.visible_peers())
                self.bind_bar(status, lambda badge, _: self.show_tip(badge, badge.get_width() / 2, 0, details))
                status.update_property([Gtk.AccessibleProperty.DESCRIPTION], [details])
                actions.append(status)
                picker = Gtk.MenuButton(label="Set mode")
                picker.set_tooltip_text("Apply one mode to all devices in this row.")
                popup = Gtk.Popover()
                options = box(True, 2)
                def select_mode(choice):
                    popup.popdown()
                    apply_mode(choice)
                    status.set_visible(False)
                    picker.set_label(choice)
                for choice in modes:
                    item = Gtk.Button(label=choice)
                    item.add_css_class("flat")
                    item.connect("clicked", lambda _, value=choice: select_mode(value))
                    options.append(item)
                popup.set_child(options)
                picker.set_popover(popup)
            else:
                picker = Gtk.DropDown.new_from_strings(modes)
                picker.set_selected(modes.index(mode))
                picker.connect("notify::selected", lambda w, _: apply_mode(modes[w.get_selected()]))
            picker.set_size_request(176, -1)
            picker.set_hexpand(self.compact_lists)
            actions.append(picker)
            if row["kind"] == "app":
                def classify():
                    for ident in row["ids"]: self.tracker.state["systemOverrides"][ident] = not row["system"]
                    self.tracker.save()
                    self.render()
                mark = button("Mark user" if row["system"] else "Mark system", classify)
                mark.set_size_request(156, -1)
                actions.append(mark)
            if self.compact_lists:
                stacked = box(True, 8)
                stacked.append(line)
                stacked.append(actions)
                return stacked
            line.append(actions)
        else:
            elapsed = label(duration(row["total"]), "muted")
            if time_mode:
                elapsed.add_css_class("rank-time")
                elapsed.add_css_class(row["kind"] + "-time")
                if not row["system"]:
                    Adw.StyleManager.get_default().bind_property(
                        "dark", timing, "visible",
                        GObject.BindingFlags.SYNC_CREATE | GObject.BindingFlags.INVERT_BOOLEAN)
            line.append(elapsed)
        return line

    def applications(self, body):
        body.set_spacing(14)
        body.append(label("Manage timing for applications and websites.", "muted"))
        self.device_controls(body)
        switches = box(False, 3)
        switches.add_css_class("segments")
        first = None
        for kind, title in (("app", "Applications"), ("site", "Websites")):
            item = Gtk.ToggleButton(label=title)
            item.add_css_class("segment")
            if first: item.set_group(first)
            else: first = item
            item.set_active(self.kind == kind)
            item.connect("toggled", lambda w, k=kind: self.change_kind(k) if w.get_active() and self.kind != k else None)
            switches.append(item)
        body.append(switches)
        search = Gtk.SearchEntry(placeholder_text="Search " + ("applications" if self.kind == "app" else "websites"))
        search.set_text(self.search)
        body.append(search)
        listbox = box(True, 8)

        def append_rows(parent, rows, key):
            def make_item(row):
                item = self.row(row, True)
                item.add_css_class("activity-row")
                return item
            self.limited_list(parent, rows, "applications:" + self.kind + ":" + key, make_item)

        def fill():
            child = listbox.get_first_child()
            while child:
                nxt = child.get_next_sibling()
                listbox.remove(child)
                child = nxt
            buckets = self.buckets(include_installed=self.kind == "app")
            def matching(items):
                return [r for r in self.aggregate(items, self.kind)
                        if not (r["system"] and self.tracker.state["hideSystem"])
                        and self.search.lower() in r["name"].lower()]
            if self.scope == "all" and not self.settings.get("mergeDevices", True) and len(self.devices()) > 1:
                for ident, device in self.devices().items():
                    rows = matching([dict(b, _label="") for b in buckets if b["_device"] == ident])
                    if not rows: continue
                    section = Gtk.Expander()
                    title = "This Ubuntu PC" if ident == "local" else device["name"] + " · " + device["platform"]
                    section.set_label_widget(label(title, "heading"))
                    section.set_margin_top(8)
                    section.set_margin_bottom(8)
                    if listbox.get_first_child():
                        listbox.append(Gtk.Separator())
                    section.set_expanded(bool(self.search) or ident in self.expanded_devices)
                    def expanded(w, _, key=ident):
                        if w.get_expanded(): self.expanded_devices.add(key)
                        else: self.expanded_devices.discard(key)
                    section.connect("notify::expanded", expanded)
                    content = box(True, 0)
                    content.set_margin_top(6)
                    append_rows(content, rows, ident)
                    section.set_child(content)
                    listbox.append(section)
            else:
                append_rows(listbox, matching(buckets), "all")
            if not listbox.get_first_child():
                listbox.append(label("No matching applications or websites", "muted"))
        def changed(w):
            self.search = w.get_text()
            fill()
        search.connect("search-changed", changed)
        fill()
        if self.kind == "app":
            toggle = SmoothSwitch(active=self.tracker.state["hideSystem"])
            toggle.set_tooltip_text("Hide system applications")
            def filter_system(w, _):
                self.hide_system(w.get_active(), fill)
                self.fade_content(listbox)
            toggle.connect("notify::active", filter_system)
            line = box(False)
            toggle.set_valign(Gtk.Align.CENTER)
            line.append(label("Hide system applications"))
            line.append(toggle)
            body.append(line)
        body.append(listbox)

    def hide_system(self, active, fill):
        self.tracker.state["hideSystem"] = active
        self.tracker.save()
        fill()

    def change_kind(self, kind):
        self.kind, self.search = kind, ""
        self.render()

    def browsers(self, body):
        body.append(label("Connect each browser profile to track website domains.", "muted"))
        body.append(label("Install TempoLens from the browser’s store, then check the connection in the extension popup.", "muted"))
        config = HERE / "store-extension-id.txt"
        if not config.exists():
            config = HERE.parents[1] / "shared/store-extension-id.txt"
        try:
            url = store_url(config)
        except (OSError, ValueError):
            url = None
            body.append(label("The store link is unavailable. Please update TempoLens.", "muted"))

        def connection(name):
            count = sum(source == name for source, _ in self.tracker.browser)
            if count > 1: return f"Connected · {count} profiles"
            return "Connected" if count else "Not connected"

        def launch(browser, status, target, store):
            try:
                if browser.launch_uris([target], None):
                    return
            except GLib.Error:
                pass
            status.set_text(f"Could not open {store}. Check your browser installation.")

        default = Gio.AppInfo.get_default_for_uri_scheme("https")
        default_id = default.get_id() if default else None
        for name, desktop_ids in (
            ("Brave", ("brave-browser.desktop", "brave_brave.desktop", "com.brave.Browser.desktop")),
            ("Chrome", ("google-chrome.desktop", "google-chrome-stable.desktop", "com.google.Chrome.desktop")),
            ("Firefox", ("firefox.desktop", "firefox_firefox.desktop", "org.mozilla.firefox.desktop", "firefox-esr.desktop")),
        ):
            store = "Firefox Add-ons" if name == "Firefox" else "Chrome Web Store"
            target = "https://addons.mozilla.org/firefox/addon/tempolens/" if name == "Firefox" else url
            browser = None
            for desktop_id in sorted(desktop_ids, key=lambda ident: ident != default_id):
                try:
                    browser = Gio.DesktopAppInfo.new(desktop_id)
                except (TypeError, GLib.Error):
                    continue
                if browser:
                    break
            line = card()
            line.append(label(name, "heading"))
            status = label(connection(name) if browser else "Not installed", "muted")
            line.append(status)
            if browser and target:
                store_button = button(f"Open {store}",
                    lambda app=browser, text=status, link=target, title=store:
                        launch(app, text, link, title), "suggested-action")
                store_button.set_halign(Gtk.Align.START)
                line.append(store_button)
            body.append(line)

    def save_ui(self):
        private_write(ROOT / "ui.json", self.settings)

    def host_did_sync(self):
        if self.history_file.exists():
            if self.host_server.handoff:
                private_write(self.history_file, self.host_server.handoff)
            else:
                self.history_file.unlink(missing_ok=True)
        return self.update_sync_status()

    def update_sync_status(self):
        if self.page != "Device sync" or not hasattr(self, "sync_status"):
            return False
        timestamp = self.server.last_success()
        if getattr(self.server, "handoff", None) and not self.server.server:
            text = "Disconnected · history kept"
        elif timestamp is not None:
            when = dt.datetime.fromtimestamp(timestamp)
            text = "Last synced " + when.strftime("%I:%M %p").lstrip("0")
        else:
            text = "Waiting to sync" if self.server.peers else "Not paired"
        self.sync_status.set_text(text)
        return False

    def sync_page(self, body):
        body.append(label("Generate a code on one device and enter it on the other. Use the same network mode on both.", "muted"))
        roles = ["Generate pairing code", "Enter pairing code"]
        def select_role(value):
            self.enter_code = value == roles[1]
            self.client_message = ""
            self.queue_view(120)
        tabs = smooth_segments(roles, roles[int(self.enter_code)], select_role)
        tabs.set_halign(Gtk.Align.START)
        tabs.set_sensitive(not self.client_busy)
        body.append(tabs)
        transport = self.settings.get("syncTransport", "local")
        choices = {"Local Network": "local", "Tailscale": "tailscale", "Custom VPN": "vpn"}
        networks = smooth_segments(list(choices),
            next((name for name, value in choices.items() if value == transport), "Local Network"),
            lambda choice: self.change_transport(choices[choice]))
        networks.set_sensitive(not (self.client_busy or self.client_pair))
        body.append(networks)
        if self.enter_code or self.client_pair:
            self.client_panel(body, transport)
        else:
            self.host_panel(body, transport)
        body.append(label("Devices received", "heading"))
        if not self.visible_peers(): body.append(label("No paired devices yet.", "muted"))
        for ident, peer in list(self.visible_peers().items()):
            row = box(False)
            row.append(expand(label(peer["name"] + " · " + peer["platform"])))
            if not self.client_pair and not self.client_busy:
                row.append(sync_button("Forget", lambda i=ident: self.forget_peer(i)))
            body.append(row)

    def client_panel(self, body, transport):
        panel = card()
        body.append(panel)
        if self.client_pair:
            panel.append(label("Paired with " + self.client_pair["host"], "heading"))
            panel.append(label("Disconnect to host sync on this device." if not self.enter_code else
                               "Sync runs automatically. Disconnecting keeps your history on this device.", "muted"))
            actions = box(False, 10)
            actions.set_sensitive(not self.client_busy)
            actions.append(sync_button("Sync now", self.sync_client, "view-refresh-symbolic", "accent"))
            actions.append(sync_button("Disconnect and keep history", self.disconnect_client))
            panel.append(actions)
        elif self.settings.get("syncEnabled") or self.server.server:
            panel.append(label("This device is hosting sync", "heading"))
            panel.append(label("Stop hosting to connect to another server. Your history stays here. Existing clients will pause syncing.", "muted"))
            def stop_host():
                self.server.stop()
                self.settings["syncEnabled"] = False
                self.save_ui()
                self.render()
            panel.append(sync_button("Stop hosting", stop_host))
        elif not self.client_busy:
            panel.append(label("Connect to a sync server", "heading"))
            panel.append(label("Paste a code from a device you trust. Pairing shares your activity and app icons with the server.", "muted"))
            entry = Gtk.PasswordEntry(hexpand=True, placeholder_text="Paste pairing code")
            row = box(False, 10)
            row.append(entry)
            feedback = label("", "muted")
            def submit():
                try:
                    pair = parse_pairing(entry.get_text(), transport)
                except ValueError as error:
                    feedback.set_text(str(error))
                    return
                entry.set_text("")
                self.sync_client(pair)
            entry.connect("activate", lambda *_: submit())
            row.append(sync_button("Pair device", submit, style="accent"))
            panel.append(row)
            panel.append(feedback)
        if self.client_message:
            panel.append(label(self.client_message, "muted"))

    def host_panel(self, body, transport):
        panel = card()
        panel.append(label({"tailscale": "Tailscale sync", "vpn": "Custom VPN sync"}.get(transport, "Local network sync"), "heading"))
        if transport == "tailscale":
            panel.append(label("Connect both devices to the same Tailscale network. Internet access is required on both.", "muted"))
            address = tailscale_address()
            panel.append(label("Tailscale IPv4: " + (address or "Not connected"), "muted"))
            panel.append(sync_button("Refresh status", self.render, "view-refresh-symbolic"))
            if not address:
                panel.append(label("Install Tailscale and sign in on Ubuntu, then refresh.", "muted"))
        elif transport == "vpn":
            panel.append(label("Enter the VPN IPv4 addresses. Your VPN must allow the other device to connect to Ubuntu.", "muted"))
            self.vpn_host = Gtk.Entry(text=self.settings.get("vpnHost", ""))
            self.vpn_peer = Gtk.Entry(text=self.settings.get("vpnPeer", ""))
            self.vpn_host.set_placeholder_text("Ubuntu VPN IPv4")
            self.vpn_peer.set_placeholder_text("Other device’s VPN IPv4")
            panel.append(label("Ubuntu VPN address", "muted"))
            panel.append(self.vpn_host)
            panel.append(label("Allowed VPN address for the other device", "muted"))
            panel.append(self.vpn_peer)
            self.vpn_message = label("", "muted")
            panel.append(sync_button("Save VPN addresses", self.save_vpn_addresses))
            panel.append(self.vpn_message)
        else:
            panel.append(label("Both devices must be reachable on the same local network.", "muted"))
            self.sync_host = Gtk.Entry(text=self.settings.get("host", local_address()))
            self.sync_host.set_placeholder_text("Ubuntu LAN address")
            panel.append(label("Ubuntu network address", "muted"))
            address_row = box(False, 10)
            self.sync_host.add_css_class("sync-address")
            self.sync_host.set_width_chars(22)
            address_row.append(self.sync_host)
            address_row.append(sync_button("Save address", self.save_address))
            panel.append(address_row)
        line = box(False)
        line.append(expand(label("Enable sync server")))
        toggle = SmoothSwitch(active=bool(self.settings.get("syncEnabled")))
        toggle.set_tooltip_text("Enable sync server")
        toggle.connect("notify::active", self.toggle_server)
        line.append(toggle)
        panel.append(line)
        if self.server.server:
            host = self.server.bind_host if transport in ("tailscale", "vpn") else self.settings.get("host", local_address())
            code = self.server.pairing_code(host)
            copied = label("", "muted")
            def copy():
                Gdk.Display.get_default().get_clipboard().set(code)
                copied.set_text("Copied. Keep this code private.")
            panel.append(Gtk.Separator())
            actions = box(False, 10)
            actions.append(sync_button("Copy pairing code", copy, "edit-copy-symbolic", "accent"))
            actions.append(sync_button("Reset pairing code", self.reset_pairing, "view-refresh-symbolic", "reset"))
            panel.append(actions)
            panel.append(copied)
            panel.append(label("On the other device, choose Enter pairing code and paste this code.", "muted"))
            panel.append(label("Resetting the code means you’ll need to pair all connected devices again.", "muted"))
        else:
            panel.append(label("Waiting for Tailscale to reconnect." if self.settings.get("syncEnabled") and transport == "tailscale"
                               else "Enable the server to generate a pairing code.", "muted"))
        if self.settings.get("syncError"): panel.append(label(self.settings["syncError"], "muted"))
        body.append(panel)

    def change_transport(self, transport):
        if self.client_busy or self.client_pair or transport == self.settings.get("syncTransport", "local"): return
        was_running = bool(self.server.server) or bool(self.settings.get("syncEnabled"))
        if self.server.server: self.server.stop()
        self.settings["syncTransport"] = transport
        if was_running:
            try: self.start_sync_server(transport)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
                self.settings["syncError"] = str(e)
            else: self.settings.pop("syncError", None)
        self.settings["syncEnabled"] = bool(self.server.server) or (was_running and transport == "tailscale")
        self.save_ui()
        GLib.idle_add(self.render)

    def reset_pairing(self):
        self.server.rotate_token()
        self.render()

    def forget_peer(self, ident):
        self.server.handoff.pop(ident, None)
        private_write(self.history_file, self.server.handoff)
        self.server.forget(ident)
        self.render()

    def toggle_server(self, switch, _):
        enabled = switch.get_active()
        transport = self.settings.get("syncTransport", "local")
        self.settings["syncEnabled"] = enabled
        try:
            if enabled: self.start_sync_server(transport)
            else: self.server.stop()
            self.settings.pop("syncError", None)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
            self.settings["syncError"] = str(e)
            # Keep Tailscale sync enabled so it can resume when the VPN reconnects.
            self.settings["syncEnabled"] = enabled and transport == "tailscale"
        self.save_ui()
        self.queue_view(180)

    def save_vpn_addresses(self):
        try:
            host = str(vpn_ipv4(self.vpn_host.get_text()))
            peer = str(vpn_ipv4(self.vpn_peer.get_text()))
            if host == peer: raise ValueError("The two devices need different VPN addresses.")
        except ValueError as e:
            self.vpn_message.set_text(str(e))
            return
        running = bool(self.server.server)
        if running: self.server.stop()
        self.settings["vpnHost"], self.settings["vpnPeer"] = host, peer
        if running:
            try: self.start_sync_server("vpn")
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
                self.settings["syncEnabled"] = False
                self.settings["syncError"] = str(e)
            else: self.settings.pop("syncError", None)
        self.save_ui()
        self.render()

    def save_address(self):
        value = self.sync_host.get_text().strip()
        if value and all(c.isalnum() or c in ".-" for c in value):
            self.settings["host"] = value
            self.save_ui()
            self.render()

    def open_notification_settings(self, *_):
        # Sending a notification registers the desktop application with GNOME.
        notice = Gio.Notification.new("TempoLens notifications")
        notice.set_body("Weekly insights can appear here when enabled in TempoLens Settings.")
        self.send_notification("notification-setup", notice)
        try:
            subprocess.Popen(["gnome-control-center", "notifications"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.notification_setup_error = "Open your desktop notification settings to allow TempoLens."

    def notification_permission(self):
        source = Gio.SettingsSchemaSource.get_default()
        if not source: return None
        parent = source.lookup("org.gnome.desktop.notifications", True)
        app = source.lookup("org.gnome.desktop.notifications.application", True)
        if not parent or not app or not parent.has_key("application-children") or not app.has_key("enable"):
            return None
        settings = Gio.Settings.new_full(parent, None, None)
        key = "local-tempolens-desktop"
        if key not in settings.get_strv("application-children"): return False
        child = Gio.Settings.new_full(app, None, "/org/gnome/desktop/notifications/application/" + key + "/")
        return child.get_boolean("enable")

    def notification_status_text(self):
        status = self.notification_permission()
        return "Permission granted" if status is True else (
            "Permission denied or not configured" if status is False else "Permission status unavailable")

    def show_permission_setup(self):
        if getattr(self, "setup_window", None):
            self.setup_window.present()
            return
        window = Adw.ApplicationWindow(application=self, title="Welcome to TempoLens")
        self.setup_window = window
        window.add_css_class("root")
        window.add_css_class("welcome")
        self.theme_changed()
        window.set_default_size(620, 400)
        content = box(True, 18)
        for setter in (content.set_margin_top, content.set_margin_bottom,
                       content.set_margin_start, content.set_margin_end): setter(32)
        content.append(label("Welcome to TempoLens", "title"))
        description = label("Weekly notifications are optional. You can change them later in Settings.", "muted")
        description.set_wrap(True)
        content.append(description)
        panel = card()
        panel.append(label("Weekly insight notifications", "heading"))
        detail = label("Allow notifications and sounds in your desktop settings to receive weekly summaries.", "muted")
        detail.set_wrap(True)
        panel.append(detail)
        permission_actions = box(True, 8)
        panel.append(permission_actions)
        last_status = object()
        def enable():
            self.settings["weeklyEnabled"] = True
            self.finish_permission_setup()
            self.check_weekly()
        def update_permission():
            nonlocal last_status
            status = self.notification_permission()
            if status == last_status: return True
            last_status = status
            child = permission_actions.get_first_child()
            while child:
                nxt = child.get_next_sibling()
                permission_actions.remove(child)
                child = nxt
            if status is True:
                permission_actions.append(label("Granted", "muted"))
                permission_actions.append(button("Continue", enable, "setup-action"))
            else:
                permission_actions.append(button("Open Notification Settings", self.open_notification_settings, "setup-action"))
                if status is None:
                    permission_actions.append(button("Continue with weekly insights", enable))
            return True
        update_permission()
        self.setup_permission_timer = GLib.timeout_add_seconds(2, update_permission)
        content.append(panel)
        content.append(Gtk.Box(vexpand=True))
        footer = box(False)
        footer.append(expand(box(False)))
        footer.append(button("Skip for now", self.finish_permission_setup))
        content.append(footer)
        window.set_content(content)
        def closed(*_):
            self.finish_permission_setup()
            return True
        window.connect("close-request", closed)
        window.present()

    def finish_permission_setup(self):
        if getattr(self, "setup_permission_timer", 0):
            GLib.source_remove(self.setup_permission_timer)
            self.setup_permission_timer = 0
        self.settings["notificationOnboardingComplete"] = True
        self.save_ui()
        window = self.setup_window
        self.setup_window = None
        window.destroy()
        self.do_activate()

    def weekly_data(self, start, time_mode="foreground"):
        return weekly.aggregate(self.buckets(), start, self.tracker.state["systemOverrides"], time_mode)

    def check_weekly(self):
        if not self.settings.get("weeklyEnabled", False): return
        import time
        now = time.monotonic()
        if now - getattr(self, "_weekly_check", -1000) < 60: return
        self._weekly_check = now
        today = dt.date.today()
        start = weekly.week_start(today) - dt.timedelta(days=7)
        if self.settings.get("weeklyLast") == start.isoformat(): return
        data = self.weekly_data(start)
        if not weekly.due(today, self.settings.get("weeklyLast"), True, data["has_data"]): return
        notification = Gio.Notification.new("TempoLens weekly insights")
        apps = ", ".join(x[0] + " " + duration(x[1]) for x in data["apps"][:3]) or "None"
        sites = ", ".join(x[0] + " " + duration(x[1]) for x in data["sites"][:3]) or "None"
        notification.set_body(f'{duration(data["total"])} foreground · Apps: {apps} · Sites: {sites}')
        notification.set_default_action_and_target("app.weekly-report", GLib.Variant("s", start.isoformat()))
        self.settings["weeklyLast"] = start.isoformat()
        self.save_ui()
        self.send_notification("weekly-" + start.isoformat(), notification)

    def open_weekly(self, _action, target):
        self.week_date = dt.date.fromisoformat(target.get_string())
        self.page = "Weekly insights"
        self.do_activate()
        self.render()

    def weekly_report(self, body):
        self.device_controls(body, show_merge=False)
        if not hasattr(self, "week_date"):
            self.week_date = weekly.week_start(dt.date.today())
        start = self.week_date
        time_mode, time_picker = self.report_time_control()
        current = self.weekly_data(start, time_mode)
        prior = self.weekly_data(start - dt.timedelta(days=7), time_mode)
        nav = box(False)
        def shift(days):
            self.week_date += dt.timedelta(days=days)
            self.render()
        nav.append(button("‹", lambda: shift(-7)))
        nav.append(label(f'{start:%d %b} – {start + dt.timedelta(days=6):%d %b %Y}', "heading"))
        if start < weekly.week_start(dt.date.today()): nav.append(button("›", lambda: shift(7)))
        body.append(nav)
        panel = card()
        panel.append(time_picker)
        panel.append(label(duration(current["total"]), "metric"))
        if prior["has_data"]:
            diff = current["total"] - prior["total"]
            panel.append(label("Prior week: " + duration(prior["total"]) + " · " +
                               ("+" if diff >= 0 else "−") + duration(abs(diff)), "muted"))
        body.append(panel)
        for title, key in (("Applications", "apps"), ("Websites", "sites")):
            panel = card()
            panel.append(label(title, "heading"))
            entries = list(enumerate(current[key], 1))
            maximum = max((seconds for _, seconds in current[key]), default=1)
            def make_week_rank(entry, kind=key, maximum=maximum):
                index, (name, seconds) = entry
                ident = current["app_ids"].get(name, name) if kind == "apps" else name.split(" · ")[0]
                row = dict(kind="app" if kind == "apps" else "site", ids=[ident], name=name,
                           system=False, foreground=seconds, background=0, total=seconds)
                block = box(True, 6)
                block.append(self.row(row, False, time_mode))
                bar = Gtk.ProgressBar()
                bar.set_fraction(min(1, seconds / max(1, maximum)))
                block.append(bar)
                return block
            self.limited_list(panel, entries, "weekly:" + key, make_week_rank)
            if not entries: panel.append(label("No activity recorded.", "muted"))
            body.append(panel)
        body.append(label("Website time is included in browser time. Device times are summed. Visit counts are unavailable. Offline devices may have incomplete data.", "muted"))

    def settings_page(self, body):
        panel = card()
        panel.append(label("Notifications", "heading"))
        self.permission_status_label = label(self.notification_status_text(), "muted")
        panel.append(self.permission_status_label)
        line = box(False)
        line.append(expand(label("Weekly insight notifications")))
        toggle = SmoothSwitch(active=self.settings.get("weeklyEnabled", False))
        def weekly_toggle(widget, _):
            self.settings["weeklyEnabled"] = widget.get_active()
            self.save_ui()
            if widget.get_active():
                self._weekly_check = -1000
                self.check_weekly()
        toggle.connect("notify::active", weekly_toggle)
        line.append(toggle)
        panel.append(line)
        explanation = label("Weekly summaries require notification permission and the weekly switch. Delivery resumes when TempoLens runs after a missed week.", "muted")
        explanation.set_wrap(True)
        panel.append(explanation)
        panel.append(sync_button("Open Notification Settings", self.open_notification_settings))
        body.append(panel)
        panel = card()
        panel.append(label("Appearance", "heading"))
        themes = ["System", "Light", "Dark"]
        def changed(theme):
            self.theme = theme
            self.settings["theme"] = self.theme
            self.apply_theme()
            self.save_ui()
        panel.append(smooth_segments(themes, self.theme, changed))
        line = box(False)
        line.append(expand(label("Pause tracking")))
        pause = SmoothSwitch(active=self.tracker.state["paused"])
        pause.set_tooltip_text("Pause tracking")
        self.pause_switch = pause
        pause.connect("notify::active", lambda w, _: self.set_paused(w.get_active()))
        line.append(pause)
        panel.append(line)
        idle_values = [60, 300, 600, 900]
        idle_choice = Gtk.DropDown.new_from_strings(["1 minute", "5 minutes", "10 minutes", "15 minutes"])
        idle_choice.set_halign(Gtk.Align.START)
        current = self.tracker.state["idleSeconds"]
        idle_choice.set_selected(idle_values.index(current) if current in idle_values else 1)
        def change_idle(w, _):
            self.tracker.state["idleSeconds"] = idle_values[w.get_selected()]
            self.tracker.save()
        idle_choice.connect("notify::selected", change_idle)
        panel.append(label("Mark idle after", "muted"))
        panel.append(idle_choice)
        login = box(False)
        login.append(expand(label("Start TempoLens at login")))
        login_switch = SmoothSwitch(active=self.autostart_file().exists())
        login_switch.set_tooltip_text("Start tracking after login")
        def change_login(widget, _):
            try:
                self.set_autostart(widget.get_active())
            except OSError as error:
                widget.set_active(self.autostart_file().exists())
                self.settings["loginError"] = str(error)
        login_switch.connect("notify::active", change_login)
        login.append(login_switch)
        panel.append(login)
        if self.settings.get("loginError"): panel.append(label(self.settings["loginError"], "muted"))
        panel.append(label("Tracking continues when you close the window.", "muted"))
        panel.append(label("Power efficiency", "heading"))
        panel.append(label(("On battery" if self.tracker.on_battery() else "External power")
            + " · App changes arrive through the GNOME bridge. Routine checks run every 15 seconds on battery and 5 seconds on power.",
            "muted"))
        body.append(panel)
        status = card()
        status.append(label("GNOME activity bridge", "heading"))
        status.append(label("Connected" if self.tracker.bridge else "Unavailable. Enable the TempoLens Activity Bridge GNOME extension.", "muted"))
        status.append(label("Focused app: " + self.tracker.focus, "muted"))
        status.append(label("Screen locked" if self.tracker.locked else "Idle" if self.tracker.idle else "Active", "muted"))
        status.append(sync_button("Stop TempoLens", self.stop))
        body.append(status)

    def tracking_panel(self):
        panel = box(True, 4)
        panel.set_vexpand(True)
        panel.set_valign(Gtk.Align.END)
        panel.add_css_class("tracking-panel")
        status = box(False, 8)
        self.tracking_dot = Gtk.Box(valign=Gtk.Align.CENTER)
        self.tracking_dot.add_css_class("tracking-dot")
        self.tracking_status = label("", "tracking-state")
        status.append(self.tracking_dot)
        status.append(self.tracking_status)
        panel.append(status)
        self.tracking_action = button("", self.toggle_pause, "tracking-action")
        self.tracking_action.add_css_class("flat")
        self.tracking_action.set_halign(Gtk.Align.START)
        panel.append(self.tracking_action)
        self.update_tracking_panel()
        return panel

    def update_tracking_panel(self):
        paused = self.tracker.state["paused"]
        self.tracking_status.set_text("Tracking paused" if paused else "Tracking enabled")
        self.tracking_action.set_label("Resume tracking" if paused else "Pause tracking")
        if paused:
            self.tracking_dot.add_css_class("paused")
        else:
            self.tracking_dot.remove_css_class("paused")

    def set_paused(self, paused):
        if paused == self.tracker.state["paused"]:
            return
        self.tracker.tick()
        self.tracker.state["paused"] = paused
        self.tracker.save()
        if hasattr(self, "tracking_action"):
            self.update_tracking_panel()
        if getattr(self, "pause_switch", None) is not None:
            self.pause_switch.set_active(paused)

    def toggle_pause(self):
        self.set_paused(not self.tracker.state["paused"])

    def stop(self):
        self.tracker.tick()
        self.tracker.save()
        self.server.stop()
        self.release()
        self.quit()

if __name__ == "__main__":
    app = TempoApp()
    sys.exit(app.run([arg for arg in sys.argv if arg != "--background"]))
