"""Interactive screen, color and character tools for the X11 session."""
import os
import subprocess
import unicodedata

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from alerts import error
from client import AppWindow, append, button, scroll


def copy(text):
    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)


class KeyCaps(AppWindow):
    def __init__(self):
        super().__init__("KeyCaps")
        self.set_default_size(530, 315)
        self.text = append(self.tools, Gtk.Entry())
        self.tool("Copy", lambda: copy(self.text.get_text()))
        self.tool("Clear", lambda: self.text.set_text(""))
        self.file_menu()
        self.group = Gtk.ComboBoxText(margin=6)
        self.group.append("keyboard", "Keyboard Layout")
        self.keymap = Gdk.Keymap.get_for_display(self.get_display())
        self.keymap.connect("keys-changed", self.populate)
        self.keymap.connect("state-changed", self.populate)
        for start, title in [(32, "Latin"), (160, "Latin supplement"), (0x370, "Greek"),
                             (0x400, "Cyrillic"), (0x2190, "Arrows"), (0x2200, "Mathematics"),
                             (0x2600, "Symbols")]:
            self.group.append(str(start), title)
        options = Gtk.Box(spacing=6)
        append(options, self.group)
        self.shift = Gtk.ToggleButton(label="Shift")
        self.altgr = Gtk.ToggleButton(label="AltGr")
        for modifier in (self.shift, self.altgr):
            options.add(modifier)
            modifier.connect("toggled", self.populate)
        self.body.add(options)
        self.grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, margin=6)
        append(self.body, self.grid)
        self.group.connect("changed", self.populate)
        self.group.set_active(0)

    def populate(self, *_):
        for child in self.grid.get_children():
            self.grid.remove(child)
        layout = self.group.get_active_id() == "keyboard"
        self.shift.set_sensitive(layout)
        self.altgr.set_sensitive(layout)
        if layout:
            self.keyboard()
            return
        start = int(self.group.get_active_id())
        for n in range(96):
            char = chr(start + n)
            key = button(char, lambda c=char: self.insert(c))
            key.set_tooltip_text(unicodedata.name(char, ""))
            self.grid.attach(key, n % 12, n // 12, 1, 1)
        self.grid.show_all()

    def keyboard(self):
        mask = Gdk.ModifierType(0)
        if self.shift.get_active():
            mask |= Gdk.ModifierType.SHIFT_MASK
        if self.altgr.get_active():
            mask |= Gdk.ModifierType.MOD5_MASK
        if self.keymap.get_caps_lock_state():
            mask |= Gdk.ModifierType.LOCK_MASK
        # Standard Xorg keycodes. Resolve the printed glyphs through the active XKB layout.
        rows = [[49, *range(10, 22)], list(range(24, 36)) + [51],
                list(range(38, 49)), list(range(52, 62))]
        group = self.get_display().get_default_seat().get_keyboard()
        layouts = group.get_property("active-layout-index") if group.find_property("active-layout-index") else 0
        for row, codes in enumerate(rows):
            for index, code in enumerate(codes):
                valid, keyval, *_ = self.keymap.translate_keyboard_state(code, mask, max(0, layouts))
                number = Gdk.keyval_to_unicode(keyval) if valid else 0
                char = chr(number) if number else ""
                key = button(char or "·", lambda c=char: self.insert(c))
                key.set_sensitive(bool(char))
                key.set_tooltip_text(Gdk.keyval_name(keyval) if valid else "")
                self.grid.attach(key, 2 * index + row // 2, row, 2, 1)
        self.grid.attach(button("Space", lambda: self.insert(" ")), 5, 4, 14, 1)

    def insert(self, char):
        self.text.set_text(self.text.get_text() + char)
        self.status.set_text(f"U+{ord(char):04X}   {unicodedata.name(char, '')}")


class Grab(AppWindow):
    def __init__(self):
        super().__init__("Grab")
        self.picture = Gtk.Image()
        append(self.body, scroll(self.picture))
        self.tool("Screen", lambda: self.capture(350))
        self.tool("Selection…", self.selection)
        self.tool("Timed Screen", lambda: self.capture(5000))
        self.tool("Window", lambda: self.capture(3000, True))
        self.tool("Save As…", self.save)
        self.file_menu(("Save As…", "<Control>s", self.save))
        self.status.set_text("For a window capture, move the pointer over the window within three seconds.")

    def capture(self, delay, window=False):
        self.hide()
        GLib.timeout_add(delay, self.snapshot, window)

    def selection(self):
        self.hide()
        GLib.timeout_add(300, self.choose_region)

    def choose_region(self):
        root = Gdk.get_default_root_window()
        width, height = root.get_width(), root.get_height()
        screen = Gdk.pixbuf_get_from_window(root, 0, 0, width, height)
        if not screen:
            self.present()
            return error(self, "Could not capture the display.")
        overlay = Gtk.Window(type=Gtk.WindowType.POPUP)
        overlay.move(0, 0)
        overlay.set_default_size(width, height)
        overlay.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                           Gdk.EventMask.POINTER_MOTION_MASK)
        points = []

        def rectangle():
            (a, b), (x, y) = points
            return min(a, x), min(b, y), abs(x-a), abs(y-b)

        def draw(widget, ctx):
            Gdk.cairo_set_source_pixbuf(ctx, screen, 0, 0)
            ctx.paint()
            ctx.set_source_rgba(0, 0, .1, .33)
            ctx.paint()
            if points:
                ctx.rectangle(*rectangle())
                Gdk.cairo_set_source_pixbuf(ctx, screen, 0, 0)
                ctx.fill_preserve()
                ctx.set_source_rgb(1, 1, 1)
                ctx.set_line_width(1)
                ctx.stroke()

        def finish(*_):
            overlay.get_display().get_default_seat().ungrab()
            overlay.destroy()
            self.present()

        def pointer(widget, event):
            point = max(0, min(int(event.x), width)), max(0, min(int(event.y), height))
            if event.type == Gdk.EventType.BUTTON_PRESS:
                if event.button != 1:
                    return finish()
                points[:] = [point, point]
            if points:
                points[1] = point
                widget.queue_draw()
                if event.type == Gdk.EventType.BUTTON_RELEASE:
                    x, y, w, h = rectangle()
                    if w and h:
                        self.picture.set_from_pixbuf(screen.new_subpixbuf(x, y, w, h).copy())
                        self.status.set_text(f"{w} × {h} pixels")
                    finish()

        for signal in ("button-press-event", "button-release-event", "motion-notify-event"):
            overlay.connect(signal, pointer)
        overlay.connect("draw", draw)
        overlay.connect("key-press-event", lambda _, e: finish() if e.keyval == Gdk.KEY_Escape else False)
        overlay.show_all()
        seat = overlay.get_display().get_default_seat()
        cursor = Gdk.Cursor.new_from_name(overlay.get_display(), "crosshair")
        if seat.grab(overlay.get_window(), Gdk.SeatCapabilities.ALL, False, cursor, None, None) != Gdk.GrabStatus.SUCCESS:
            overlay.destroy()
            self.present()
            error(self, "Could not begin selecting a region.")

    def snapshot(self, window):
        root = Gdk.get_default_root_window()
        try:
            target = root
            if window:
                pointer = self.get_display().get_default_seat().get_pointer()
                target = pointer.get_window_at_position()[0] or root
                target = target.get_toplevel()
            width, height = target.get_width(), target.get_height()
            image = Gdk.pixbuf_get_from_window(target, 0, 0, width, height)
            if not image:
                raise ValueError("Could not capture this window.")
            self.picture.set_from_pixbuf(image)
            self.status.set_text(f"{width} × {height} pixels")
        except (GLib.Error, ValueError) as exc:
            self.show()
            error(self, exc)
        finally:
            self.present()

    def save(self):
        image = self.picture.get_pixbuf()
        if image:
            path = self.choose_file("Save", "Screen.png")
            if path:
                try:
                    image.savev(str(path), "png", [], [])
                    self.status.set_text(str(path))
                except GLib.Error as exc:
                    error(self, exc)


class Meter(AppWindow):
    def __init__(self):
        super().__init__("DigitalColorMeter")
        self.set_default_size(440, 230)
        self.aperture = Gtk.ComboBoxText()
        for size in (1, 3, 5, 9, 15):
            self.aperture.append(str(size), f"{size} × {size}")
        self.aperture.set_active(0)
        self.tools.add(self.aperture)
        self.value = ""
        self.hold = Gtk.ToggleButton(label="Hold")
        self.tools.add(self.hold)
        self.tool("Copy Hex", lambda: copy(self.value))
        self.file_menu(("Hold Color", "<Control>h", self.hold.clicked),
                       ("Copy Hex", "<Control>c", lambda: copy(self.value)))
        self.tool("Copy RGB", lambda: copy(", ".join(map(str, self.rgb))))
        samples = append(self.body, Gtk.Box(spacing=8, border_width=8))
        self.magnified = Gtk.DrawingArea()
        self.magnified.set_size_request(150, 150)
        self.magnified.connect("draw", self.draw_sample)
        self.region = None
        samples.add(self.magnified)
        self.swatch = append(samples, Gtk.DrawingArea())
        self.rgb = (0, 0, 0)
        self.swatch.connect("draw", self.draw_color)
        GLib.timeout_add(100, self.tick)

    def draw_sample(self, area, ctx):
        if not self.region:
            return
        image, left, top, width, height = self.region
        enlarged = image.scale_simple(150, 150, GdkPixbuf.InterpType.NEAREST)
        Gdk.cairo_set_source_pixbuf(ctx, enlarged, 0, 0)
        ctx.paint()
        ctx.rectangle(left * 10, top * 10, width * 10, height * 10)
        ctx.set_line_width(3)
        ctx.set_source_rgb(0, 0, 0)
        ctx.stroke_preserve()
        ctx.set_source_rgb(1, 1, 1)
        ctx.set_line_width(1)
        ctx.stroke()

    def draw_color(self, area, ctx):
        ctx.set_source_rgb(*(v/255 for v in self.rgb))
        ctx.paint()

    def tick(self):
        if not self.hold.get_active():
            pointer = self.get_display().get_default_seat().get_pointer()
            screen, x, y = pointer.get_position()
            root = screen.get_root_window()
            ox = max(0, min(x - 7, root.get_width() - 15))
            oy = max(0, min(y - 7, root.get_height() - 15))
            image = Gdk.pixbuf_get_from_window(root, ox, oy, 15, 15)
            if image:
                radius = int(self.aperture.get_active_id()) // 2
                left, top = max(0, x - ox - radius), max(0, y - oy - radius)
                right, bottom = min(15, x - ox + radius + 1), min(15, y - oy + radius + 1)
                self.region = (image, left, top, right - left, bottom - top)
                self.magnified.queue_draw()
                pixels = image.get_pixels()
                offsets = [j * image.get_rowstride() + i * image.get_n_channels()
                           for j in range(top, bottom) for i in range(left, right)]
                if not offsets:
                    return True
                self.rgb = tuple(round(sum(pixels[p + c] for p in offsets) / len(offsets)) for c in range(3))
                self.value = "#%02X%02X%02X" % self.rgb
                self.status.set_text(f"{self.value}    RGB {self.rgb}    ({x}, {y})")
                self.swatch.queue_draw()
        return True


class ColorSync(AppWindow):
    def __init__(self, args):
        super().__init__("ColorSync")
        self.set_default_size(430, 205)
        self.profile = args[0] if args else "*sRGB"
        self.tool("Open RGB Profile…", self.open)
        self.tool("Use sRGB", lambda: self.select("*sRGB"))
        self.file_menu(("Open RGB Profile…", "<Control>o", self.open))
        self.picker = Gtk.ColorButton()
        self.picker.connect("color-set", self.convert)
        self.body.add(Gtk.Label(label="Choose a sample to convert to CIE Lab", margin=8))
        self.body.add(self.picker)
        self.result = append(self.body, Gtk.Label(selectable=True))
        GLib.idle_add(self.convert)

    def open(self):
        path = self.choose_file()
        if path:
            self.select(str(path))

    def select(self, profile):
        self.profile = profile
        self.convert()

    def convert(self, *_):
        color = self.picker.get_rgba()
        rgb = " ".join(str(round(n * 255)) for n in (color.red, color.green, color.blue))
        profile = self.profile

        def transform():
            process = subprocess.run(["transicc", "-n", "-i" + profile, "-o*Lab"],
                                     text=True, capture_output=True, input=rgb + "\n", timeout=5)
            if process.returncode or not process.stdout.strip():
                raise ValueError(process.stderr)
            return process.stdout.strip()

        def display(lab):
            self.result.set_text(f"RGB  {rgb}     →     Lab  {lab}")
            self.status.set_text(profile)

        self.work(transform, display)


class Calibrator(AppWindow):
    def __init__(self):
        super().__init__("DisplayCalibrator")
        self.file_menu()
        self.outputs = Gtk.ComboBoxText()
        self.tools.add(self.outputs)
        self.tool("Reset", self.reset)
        self.tool("Save ICC Profile…", self.save_profile)
        self.apply_button = self.tool("Apply", self.apply)
        self.apply_button.set_sensitive(False)
        self.ramp = append(self.body, Gtk.DrawingArea())
        self.ramp.connect("draw", self.draw_ramp)
        self.sliders = []
        for title in ("Red", "Green", "Blue"):
            row = Gtk.Box(spacing=6, margin=5)
            row.add(Gtk.Label(label=title, width_chars=6))
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, .5, 2.0, .01)
            scale.set_value(1)
            scale.connect("value-changed", lambda *_: self.ramp.queue_draw())
            self.sliders.append(append(row, scale))
            self.body.add(row)
        if os.environ.get("PUREX_PREVIEW") == "1":
            self.status.set_text("Preview only")
        else:
            from tools import run
            GLib.idle_add(self.work, lambda: run("xrandr", "--query"), self.connected)

    def connected(self, report):
        for line in report.splitlines():
            if " connected " in line:
                self.outputs.append_text(line.split()[0])
        self.outputs.set_active(0)
        self.apply_button.set_sensitive(self.outputs.get_active() >= 0)

    def reset(self):
        for slider in self.sliders:
            slider.set_value(1)

    def save_profile(self):
        from profiles import display_profile
        path = self.choose_file("Save", "Display.icc")
        if path:
            values = [slider.get_value() for slider in self.sliders]
            self.work(lambda: path.write_bytes(display_profile(values)),
                      lambda _: self.status.set_text("Saved " + str(path)))

    def apply(self):
        from tools import run
        output = self.outputs.get_active_text()
        gamma = ":".join(f"{slider.get_value():.2f}" for slider in self.sliders)
        self.work(lambda: run("xrandr", "--output", output, "--gamma", gamma))

    def draw_ramp(self, area, ctx):
        width = area.get_allocated_width() / 20
        for i in range(20):
            ctx.set_source_rgb(*((i/19)**(1/slider.get_value()) for slider in self.sliders))
            ctx.rectangle(i*width, 0, width+1, area.get_allocated_height())
            ctx.fill()


def create(key, args):
    if key == "ColorSync":
        return ColorSync(args)
    return {"Grab": Grab, "KeyCaps": KeyCaps, "DigitalColorMeter": Meter,
            "DisplayCalibrator": Calibrator}[key]()
