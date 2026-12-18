import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const XML = '<node><interface name="local.tempolens.Activity">' +
    '<method name="GetActivity"><arg type="s" direction="out"/></method></interface></node>';
const APP = 'local.tempolens.Desktop';
const PATH = '/local/tempolens/Desktop';

export default class ActivityBridge extends Extension {
    enable() {
        this._service = Gio.DBusExportedObject.wrapJSObject(XML, this);
        this._service.export(Gio.DBus.session, '/local/tempolens/Activity');
        this._indicator = new PanelMenu.Button(0.0, 'TempoLens');
        this._indicator.add_child(new St.Icon({icon_name: 'utilities-system-monitor-symbolic', style_class: 'system-status-icon'}));
        const open = new PopupMenu.PopupMenuItem('Open Dashboard');
        open.connect('activate', () => this._action('dashboard'));
        this._indicator.menu.addMenuItem(open);
        this._pause = new PopupMenu.PopupMenuItem('Pause / Resume Tracking');
        this._pause.connect('activate', () => this._action('toggle-pause'));
        this._indicator.menu.addMenuItem(this._pause);
        const stop = new PopupMenu.PopupMenuItem('Stop Tracker');
        stop.connect('activate', () => this._action('stop'));
        this._indicator.menu.addMenuItem(stop);
        Main.panel.addToStatusArea('tempolens', this._indicator);
        this._indicator.visible = false;
        this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, APP, Gio.BusNameWatcherFlags.NONE,
            () => { if (this._indicator) this._indicator.visible = true; },
            () => { if (this._indicator) this._indicator.visible = false; });

    }
    _action(name) {
        Gio.DBus.session.call(APP, PATH, 'org.freedesktop.Application', 'ActivateAction',
            new GLib.Variant('(sava{sv})', [name, [], {}]), null,
            Gio.DBusCallFlags.NO_AUTO_START, 1000, null, null);
    }
    GetActivity() {
        const tracker = Shell.WindowTracker.get_default();
        const window = global.display.focus_window;
        const focused = (window ? tracker.get_window_app(window) : null) ?? tracker.focus_app;
        const apps = new Map();
        const add = app => {
            if (app && app.get_id()) apps.set(app.get_id(), {id: app.get_id(), name: app.get_name()});
        };
        Shell.AppSystem.get_default().get_running().forEach(add);
        for (const actor of global.get_window_actors()) {
            if (actor.meta_window) add(tracker.get_window_app(actor.meta_window));
        }
        add(focused);
        return JSON.stringify({focused: focused?.get_id() ?? '', apps: [...apps.values()]});
    }
    disable() {
        if (this._watch) Gio.bus_unwatch_name(this._watch);
        this._indicator?.destroy();
        this._indicator = null;
        this._service?.unexport();
        this._service = null;
    }
}
