import Cairo from 'gi://cairo';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const DBUS_OBJECT_PATH = '/org/slidecommander/Laser';
const DBUS_INTERFACE_XML = `
<node>
  <interface name="org.slidecommander.Laser">
    <method name="SetEnabled">
      <arg type="b" direction="in" name="enabled"/>
      <arg type="b" direction="out" name="result"/>
    </method>
    <method name="Toggle">
      <arg type="b" direction="out" name="result"/>
    </method>
    <method name="GetEnabled">
      <arg type="b" direction="out" name="result"/>
    </method>
  </interface>
</node>
`;

const POLL_MS = 16;          // ~60 Hz while laser is ON
const TRAIL_MAX_AGE_MS = 380; // matches Windows laser.py
const HEAD_RADIUS = 7.0;
const MAX_STROKE_W = 12.0;
const MIN_STROKE_W = 1.5;

export default class SlideCommanderLaserExtension extends Extension {
    enable() {
        this._enabled = false;
        this._overlay = null;
        this._timerId = 0;
        this._stageResizeId = 0;
        this._trail = [];
        this._cursorX = 0;
        this._cursorY = 0;

        this._dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_INTERFACE_XML, this);
        this._dbus.export(Gio.DBus.session, DBUS_OBJECT_PATH);
    }

    disable() {
        this._destroyOverlay();

        if (this._dbus) {
            this._dbus.unexport();
            this._dbus = null;
        }
    }

    SetEnabled(enabled) {
        if (enabled) {
            this._createOverlay();
        } else {
            this._destroyOverlay();
        }
        return this._enabled;
    }

    Toggle() {
        return this.SetEnabled(!this._enabled);
    }

    GetEnabled() {
        return this._enabled;
    }

    _syncOverlayGeometry() {
        if (!this._overlay)
            return;
        this._overlay.set_position(0, 0);
        this._overlay.set_size(global.stage.width, global.stage.height);
    }

    _createOverlay() {
        if (this._enabled)
            return;

        const overlay = new St.DrawingArea({
            reactive: false,
            can_focus: false,
            visible: true,
        });
        overlay.connect('repaint', area => this._onRepaint(area));

        this._overlay = overlay;
        this._trail = [];
        this._enabled = true;

        const [x, y] = global.get_pointer();
        this._cursorX = x;
        this._cursorY = y;
        this._trail.push([x, y, GLib.get_monotonic_time() / 1000]);

        Main.layoutManager.addTopChrome(overlay, {
            affectsInputRegion: false,
            trackFullscreen: true,
        });
        this._syncOverlayGeometry();

        this._stageResizeId = global.stage.connect('notify::size', () => {
            this._syncOverlayGeometry();
        });

        this._timerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, POLL_MS, () => {
            if (!this._enabled || !this._overlay) {
                this._timerId = 0;
                return GLib.SOURCE_REMOVE;
            }

            const now = GLib.get_monotonic_time() / 1000;
            const [cx, cy] = global.get_pointer();
            this._cursorX = cx;
            this._cursorY = cy;

            const last = this._trail.length > 0 ? this._trail[this._trail.length - 1] : null;
            if (!last || last[0] !== cx || last[1] !== cy)
                this._trail.push([cx, cy, now]);

            const cutoff = now - TRAIL_MAX_AGE_MS;
            while (this._trail.length > 0 && this._trail[0][2] < cutoff)
                this._trail.shift();

            this._overlay.queue_repaint();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _destroyOverlay() {
        this._enabled = false;

        if (this._timerId) {
            GLib.source_remove(this._timerId);
            this._timerId = 0;
        }

        if (this._stageResizeId) {
            global.stage.disconnect(this._stageResizeId);
            this._stageResizeId = 0;
        }

        this._trail = [];

        if (this._overlay) {
            try {
                Main.layoutManager.removeChrome(this._overlay);
            } catch (_err) {
                // ignore if already detached
            }
            this._overlay.destroy();
            this._overlay = null;
        }
    }

    _onRepaint(area) {
        const cr = area.get_context();
        try {
            // Clear frame to fully transparent
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);

            if (!this._enabled)
                return;

            const now = GLib.get_monotonic_time() / 1000;
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.setLineJoin(Cairo.LineJoin.ROUND);

            // Tapering red trail matching Windows laser.py
            if (this._trail.length >= 2) {
                for (let i = 1; i < this._trail.length; i++) {
                    const [x0, y0] = this._trail[i - 1];
                    const [x1, y1, ts1] = this._trail[i];
                    const life = Math.max(0.0, Math.min(1.0, 1.0 - (now - ts1) / TRAIL_MAX_AGE_MS));
                    const width = MIN_STROKE_W + (MAX_STROKE_W - MIN_STROKE_W) * life;

                    const r = 1.0;
                    const g = (145.0 * (1.0 - life) + 12.0 * life) / 255.0;
                    const b = (155.0 * (1.0 - life) + 28.0 * life) / 255.0;

                    cr.setSourceRGBA(r, g, b, Math.max(0.18, life));
                    cr.setLineWidth(width);
                    cr.moveTo(x0, y0);
                    cr.lineTo(x1, y1);
                    cr.stroke();
                }
            }

            // Vivid red head dot at the cursor tip
            cr.arc(this._cursorX, this._cursorY, HEAD_RADIUS, 0, Math.PI * 2);
            cr.setSourceRGBA(1.0, 0.0, 0.082, 1.0); // #FF0015
            cr.fillPreserve();
            cr.setSourceRGBA(0.8, 0.0, 0.063, 1.0); // #CC0010
            cr.setLineWidth(1.0);
            cr.stroke();
        } finally {
            cr.$dispose();
        }
    }
}
