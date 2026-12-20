"""PureX document and terminal clients. Each process exports its menu over D-Bus."""
import os
import re
from pathlib import Path
import subprocess
import sys

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango
from alerts import alert, error
from client import AppWindow, Client, database
from catalog import APPS
import importlib
import richtext


class TextEdit(Client):
    def __init__(self, filename):
        super().__init__("TextEdit", "edit")
        self.path = Path(filename) if filename else None
        self.etag = None
        gi.require_version("GtkSource", "4")
        from gi.repository import GtkSource
        view = GtkSource.View(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=15, right_margin=15,
                            top_margin=12, bottom_margin=12)
        self.buffer = view.get_buffer()
        self.view = view
        self.rich = self.path is not None and self.path.suffix.lower() == ".rtf"
        self.imported = self.rich
        for name, properties in richtext.STYLES.items():
            self.buffer.create_tag(name, **properties)
        if self.path:
            file = Gio.File.new_for_path(str(self.path))
            _, data, self.etag = file.load_contents(None)
            self.buffer.begin_not_undoable_action()
            if self.rich:
                richtext.read_rtf(self.buffer, data)
            else:
                self.buffer.set_text(data.decode("utf-8"))
            self.buffer.end_not_undoable_action()
        self.buffer.set_modified(False)
        self.buffer.connect("modified-changed", self.caption)
        self.caption()
        scroll = Gtk.ScrolledWindow()
        scroll.add(view)
        self.add(scroll)
        self.connect("delete-event", self.closing)
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self.menu("File", [
            ("New", "<Control>n", lambda: self.launch("TextEdit")),
            ("Open…", "<Control>o", self.open),
            ("Save", "<Control>s", self.save),
            ("Save As…", "<Control><Shift>s", lambda: self.save(True)),
            ("Print…", "<Control>p", lambda: richtext.print_text(view)),
            ("Close", "<Control>w", self.close),
        ])
        self.menu("Edit", [
            ("Undo", "<Control>z", lambda: self.buffer.can_undo() and self.buffer.undo()),
            ("Redo", "<Control><Shift>z", lambda: self.buffer.can_redo() and self.buffer.redo()),
            ("Cut", "<Control>x", lambda: self.buffer.cut_clipboard(clipboard, True)),
            ("Copy", "<Control>c", lambda: self.buffer.copy_clipboard(clipboard)),
            ("Paste", "<Control>v", lambda: self.buffer.paste_clipboard(clipboard, None, True)),
            ("Select All", "<Control>a", lambda: self.buffer.select_range(*self.buffer.get_bounds())),
            ("Find…", "<Control>f", lambda: richtext.find(view)),
            ("Check Spelling…", "<Control>colon", lambda: richtext.spelling(self, view)),
            ("Check Spelling as You Type", None, lambda: richtext.spelling(self, view, True)),
        ])
        self.menu("Format", [
            ("Bold", "<Control>b", lambda: self.format_text("strong")),
            ("Italic", "<Control>i", lambda: self.format_text("em")),
            ("Underline", "<Control>u", lambda: self.format_text("u")),
            ("Strikethrough", None, lambda: self.format_text("strike")),
            ("Show Fonts…", "<Control>t", lambda: richtext.chooser(self)),
            ("Text Color…", "<Control><Shift>c", lambda: richtext.chooser(self, True)),
            ("Make Plain Text", "<Control><Shift>t", self.plain),
            ("Wrap to Window", None, self.wrap),
        ])

    def plain(self):
        if self.rich and alert(self, "Remove all formatting?", "edit",
                               [("Cancel", 0), ("Remove", 1)], 0) == 1:
            self.buffer.remove_all_tags(*self.buffer.get_bounds())
            self.buffer.set_modified(True)
            self.path = None
            self.rich = False
            self.imported = False
            self.caption()

    def wrap(self):
        enabled = self.view.get_wrap_mode() != Gtk.WrapMode.NONE
        self.view.set_wrap_mode(Gtk.WrapMode.NONE if enabled else Gtk.WrapMode.WORD_CHAR)

    def format_text(self, tag):
        if self.buffer.get_has_selection():
            self.rich = True
            richtext.toggle(self.buffer, tag)

    def caption(self, *_):
        name = self.path.name if self.path else "Untitled"
        self.set_title(("• " if self.buffer.get_modified() else "") + name + " — TextEdit")

    def choose(self, save):
        label = "Save" if save else "Open"
        mode = Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN
        dialog = Gtk.FileChooserDialog(title=label, transient_for=self, action=mode)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(label, Gtk.ResponseType.OK)
        if save:
            dialog.set_do_overwrite_confirmation(True)
            name = self.path.stem if self.path else "Untitled"
            if self.imported:
                name += " copy"
            dialog.set_current_name(name + ".rtf" if self.rich else self.path.name if self.path else "Untitled.txt")
        filename = dialog.get_filename() if dialog.run() == Gtk.ResponseType.OK else None
        dialog.destroy()
        return filename

    def open(self):
        filename = self.choose(False)
        if filename:
            self.launch("TextEdit", filename)

    def save(self, choose=False):
        needs_name = self.path is None or self.imported or (self.rich and self.path.suffix.lower() != ".rtf")
        path = self.choose(True) if choose or needs_name else self.path
        if not path:
            return False
        path = Path(path)
        if self.rich and path.suffix.lower() != ".rtf":
            error(self, "Use the .rtf extension to save formatted text.")
            return False
        file = Gio.File.new_for_path(str(path))
        try:
            rich = path.suffix.lower() == ".rtf"
            data = richtext.write_rtf(self.buffer) if rich else self.buffer.get_text(*self.buffer.get_bounds(), True).encode()
            _, self.etag = file.replace_contents(data, self.etag if path == self.path else None,
                                                  False, Gio.FileCreateFlags.NONE, None)
        except (GLib.Error, ValueError, OSError, subprocess.SubprocessError) as exc:
            error(self, exc)
            return False
        self.path = path
        self.rich = rich
        self.imported = False
        self.buffer.set_modified(False)
        self.caption()
        return True

    def closing(self, *_):
        if not self.buffer.get_modified():
            return False
        result = alert(self, "Save changes before closing?", "edit", [
            ("Cancel", Gtk.ResponseType.CANCEL),
            ("Discard", Gtk.ResponseType.REJECT),
            ("Save", Gtk.ResponseType.OK),
        ], Gtk.ResponseType.CANCEL)
        if result == Gtk.ResponseType.OK:
            return not self.save()
        return result != Gtk.ResponseType.REJECT


class Preview(AppWindow):
    def __init__(self, filename):
        super().__init__("Preview")
        self.path = Path(filename)
        self.set_title(Path(filename).name + " — Preview")
        self.original = GdkPixbuf.Pixbuf.new_from_file(filename).apply_embedded_orientation()
        self.scale = min(1, 650 / self.original.get_width(), 396 / self.original.get_height())
        self.picture = Gtk.Image()
        scroll = Gtk.ScrolledWindow()
        self.history = []
        self.future = []
        self.origin = None
        self.bounds = None
        self.picture.set_halign(Gtk.Align.CENTER)
        self.picture.set_valign(Gtk.Align.CENTER)
        box = Gtk.EventBox()
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        box.add(self.picture)
        box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                       Gdk.EventMask.BUTTON1_MOTION_MASK)
        box.connect("button-press-event", self.select_area)
        box.connect("motion-notify-event", self.select_area)
        box.connect("button-release-event", self.select_area)
        self.picture.connect_after("draw", self.outline)
        scroll.add(box)
        self.scroll = scroll
        self.body.pack_start(scroll, True, True, 0)
        self.tool("Open…", self.open)
        self.tool("−", lambda: self.zoom(self.scale / 1.25))
        self.tool("+", lambda: self.zoom(self.scale * 1.25))
        self.tool("Rotate", self.rotate)
        self.tool("Flip", self.flip)
        self.tool("Crop", self.crop)
        self.tool("Export…", self.export)
        self.file_menu(("Open…", "<Control>o", self.open),
                       ("Export…", "<Control><Shift>s", self.export),
                       ("Print…", "<Control>p", self.print_image))
        self.menu("Edit", [
            ("Undo", "<Control>z", lambda: self.step(self.history, self.future)),
            ("Redo", "<Control><Shift>z", lambda: self.step(self.future, self.history)),
            ("Copy", "<Control>c", self.copy_image),
            ("Crop", "<Control>k", self.crop),
            ("Adjust Size…", None, self.resize_image),
        ])
        self.menu("View", [
            ("Fit to Window", "<Control>9", self.fit),
            ("Zoom In", "<Control>equal", lambda: self.zoom(self.scale * 1.25)),
            ("Zoom Out", "<Control>minus", lambda: self.zoom(self.scale / 1.25)),
            ("Actual Size", "<Control>0", lambda: self.zoom(1)),
            ("Rotate Right", "<Control>r", self.rotate),
        ])
        self.zoom(self.scale)

    def open(self):
        path = self.choose_file()
        if path:
            self.launch("Reader" if path.suffix.lower() == ".pdf" else "Preview", path)

    def export(self):
        path = self.choose_file("Export", self.path.stem + " copy.png")
        if path:
            kind = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".bmp": "bmp",
                    ".tiff": "tiff"}.get(path.suffix.lower())
            if not kind:
                return error(self, "Choose a PNG, JPEG, TIFF or BMP filename.")
            try:
                self.original.savev(str(path), kind, [], [])
                self.status.set_text("Saved " + path.name)
            except GLib.Error as exc:
                error(self, exc)

    def print_image(self):
        operation = Gtk.PrintOperation()
        operation.set_n_pages(1)
        def draw(job, context, index):
            scale = min(context.get_width() / self.original.get_width(),
                        context.get_height() / self.original.get_height())
            ctx = context.get_cairo_context()
            ctx.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(ctx, self.original, 0, 0)
            ctx.paint()
        operation.connect("draw-page", draw)
        operation.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)

    def fit(self):
        width = self.scroll.get_allocated_width() - 18
        height = self.scroll.get_allocated_height() - 18
        self.zoom(min(width / self.original.get_width(), height / self.original.get_height()))

    def select_area(self, widget, event):
        if event.type == Gdk.EventType.BUTTON_PRESS:
            if event.button != 1:
                return False
            self.origin = (event.x, event.y)
        if self.origin is None:
            return False
        image = self.picture.get_pixbuf()
        def limits(start, end, displayed, original):
            a, b = sorted((start, end))
            left = min(original, max(0, round(a * original / displayed)))
            right = min(original, max(0, round(b * original / displayed)))
            return left, right - left
        x, width = limits(self.origin[0], event.x, image.get_width(), self.original.get_width())
        y, height = limits(self.origin[1], event.y, image.get_height(), self.original.get_height())
        self.bounds = (x, y, width, height) if width and height else None
        if event.type == Gdk.EventType.BUTTON_RELEASE:
            self.origin = None
        if self.bounds:
            self.status.set_text(f"Selection   {width} × {height} pixels")
        self.picture.queue_draw()
        return True

    def outline(self, widget, ctx):
        if self.bounds:
            x, y, width, height = self.bounds
            image = self.picture.get_pixbuf()
            sx = image.get_width() / self.original.get_width()
            sy = image.get_height() / self.original.get_height()
            ctx.rectangle(x * sx, y * sy, width * sx, height * sy)
            ctx.set_line_width(1)
            ctx.set_source_rgb(0, 0, 0)
            ctx.stroke_preserve()
            ctx.set_dash([4, 4])
            ctx.set_source_rgb(1, 1, 1)
            ctx.stroke()

    def copy_image(self):
        picture = self.original.new_subpixbuf(*self.bounds) if self.bounds else self.original
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_image(picture)

    def crop(self):
        if not self.bounds:
            return error(self, "Drag a rectangle on the image first.")
        self.change(self.original.new_subpixbuf(*self.bounds).copy())

    def change(self, picture):
        self.history.append(self.original)
        self.future.clear()
        while len(self.history) > 1 and sum(p.get_byte_length() for p in self.history) > 128 * 1024**2:
            self.history.pop(0)
        self.original = picture
        self.bounds = None
        self.zoom(self.scale)

    def step(self, source, destination):
        if source:
            destination.append(self.original)
            self.original = source.pop()
            self.bounds = None
            self.zoom(self.scale)

    def resize_image(self):
        dialog = Gtk.Dialog(title="Adjust Size", transient_for=self)
        box = dialog.get_content_area()
        box.set_border_width(12)
        box.set_spacing(8)
        dimensions = [self.original.get_width(), self.original.get_height()]
        controls = []
        for label, size in zip(("Width", "Height"), dimensions):
            row = Gtk.Box(spacing=12)
            row.add(Gtk.Label(label=label))
            spin = Gtk.SpinButton.new_with_range(1, 32000, 1)
            spin.set_value(size)
            row.pack_end(spin, False, False, 0)
            box.add(row)
            controls.append(spin)
        linked = Gtk.CheckButton(label="Scale proportionally", active=True)
        box.add(linked)
        updating = False
        def adjust(spin, index):
            nonlocal updating
            if linked.get_active() and not updating:
                updating = True
                other = 1 - index
                controls[other].set_value(round(spin.get_value() * dimensions[other] / dimensions[index]))
                updating = False
        for i, spin in enumerate(controls):
            spin.connect("value-changed", adjust, i)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Resize", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            width, height = (spin.get_value_as_int() for spin in controls)
            if width * height > 32000000:
                error(dialog, "Choose a size under 32 megapixels.")
            else:
                self.change(self.original.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR))
        dialog.destroy()

    def flip(self):
        self.change(self.original.flip(True))

    def zoom(self, scale):
        width, height = self.original.get_width(), self.original.get_height()
        self.scale = max(1 / max(width, height), min(scale, 8, (32_000_000 / (width * height)) ** 0.5))
        scaled = self.original.scale_simple(max(1, round(width * self.scale)),
                                            max(1, round(height * self.scale)),
                                            GdkPixbuf.InterpType.BILINEAR)
        self.picture.set_from_pixbuf(scaled)
        self.status.set_text(f"{width} × {height} pixels    •    {self.scale:.0%}")

    def rotate(self):
        self.change(self.original.rotate_simple(GdkPixbuf.PixbufRotation.CLOCKWISE))


class Terminal(Client):
    def __init__(self, network=False):
        super().__init__("Network Setup" if network else "Terminal", "terminal")
        gi.require_version("Vte", "2.91")
        from gi.repository import Vte
        terminal = Vte.Terminal()
        self.terminal = terminal
        self.db = database("terminal")
        self.db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT)")
        self.options = dict(font="Monospace 11", history="8000", background="#090f1a", foreground="#f5faff")
        self.options.update(self.db.execute("SELECT key,value FROM settings"))
        self.configure_terminal()
        terminal.connect("child-exited", lambda *_: self.destroy())
        self.add(terminal)
        self.menu("Shell", [
            ("New Terminal", "<Control><Shift>n", lambda: self.launch("Terminal")),
            ("Settings…", None, self.preferences),
            ("Save Text…", "<Control><Shift>s", self.save_history),
            ("Close", "<Control><Shift>w", self.close),
        ])
        self.menu("Edit", [
            ("Copy", "<Control><Shift>c", lambda: terminal.copy_clipboard_format(Vte.Format.TEXT)),
            ("Paste", "<Control><Shift>v", terminal.paste_clipboard),
            ("Select All", None, terminal.select_all),
            ("Find…", "<Control><Shift>f", self.find_text),
            ("Clear Scrollback", None, lambda: terminal.reset(True, True)),
        ])
        self.menu("View", [
            ("Larger Text", "<Control>equal", lambda: terminal.set_font_scale(min(3, terminal.get_font_scale() * 1.1))),
            ("Smaller Text", "<Control>minus", lambda: terminal.set_font_scale(max(.5, terminal.get_font_scale() / 1.1))),
            ("Actual Size", "<Control>0", lambda: terminal.set_font_scale(1)),
        ])
        shell = os.environ.get("SHELL") or Vte.get_user_shell() or "/bin/sh"
        terminal.spawn_async(Vte.PtyFlags.DEFAULT, str(Path.home()), ["nmtui" if network else shell], None,
                             GLib.SpawnFlags.SEARCH_PATH, None, None, -1, None, self.spawned, None)

    def configure_terminal(self):
        self.terminal.set_font(Pango.FontDescription(self.options["font"]))
        self.terminal.set_scrollback_lines(int(self.options["history"]))
        for name in ("foreground", "background"):
            color = Gdk.RGBA()
            color.parse(self.options[name])
            getattr(self.terminal, "set_color_" + name)(color)

    def preferences(self):
        dialog = Gtk.Dialog(title="Terminal Settings", transient_for=self)
        grid = Gtk.Grid(row_spacing=10, column_spacing=12, border_width=14)
        dialog.get_content_area().add(grid)
        font = Gtk.FontButton(font=self.options["font"])
        lines = Gtk.SpinButton.new_with_range(0, 100000, 500)
        lines.set_value(int(self.options["history"]))
        fields = {"font": font, "history": lines}
        for name in ("background", "foreground"):
            color = Gdk.RGBA()
            color.parse(self.options[name])
            fields[name] = Gtk.ColorButton.new_with_rgba(color)
        for i, (name, control) in enumerate(fields.items()):
            grid.attach(Gtk.Label(label="Scrollback lines" if name == "history" else name.title()), 0, i, 1, 1)
            grid.attach(control, 1, i, 1, 1)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            self.options.update(font=font.get_font(), history=str(lines.get_value_as_int()))
            for name in ("background", "foreground"):
                self.options[name] = fields[name].get_rgba().to_string()
            self.db.executemany("INSERT OR REPLACE INTO settings VALUES (?,?)", self.options.items())
            self.configure_terminal()
        dialog.destroy()

    def find_text(self):
        from gi.repository import Vte
        dialog = Gtk.Dialog(title="Find", transient_for=self)
        query = Gtk.SearchEntry(margin=10, activates_default=True)
        dialog.get_content_area().add(query)
        dialog.add_button("Close", Gtk.ResponseType.CANCEL)
        dialog.add_button("Previous", Gtk.ResponseType.APPLY)
        dialog.add_button("Next", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        self.terminal.search_set_wrap_around(True)
        previous = ""
        while True:
            response = dialog.run()
            if response not in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY):
                break
            term = query.get_text()
            if not term:
                continue
            if previous != term:
                multiline = 0x00000400  # PCRE2_MULTILINE, required by VTE
                regex = Vte.Regex.new_for_search(re.escape(term), -1, Vte.REGEX_FLAGS_DEFAULT | multiline)
                self.terminal.search_set_regex(regex, 0)
                previous = term
            if response == Gtk.ResponseType.OK:
                self.terminal.search_find_next()
            else:
                self.terminal.search_find_previous()
        dialog.destroy()

    def save_history(self):
        from gi.repository import Vte
        path = AppWindow.choose_file(self, "Save", "Terminal.txt")
        if path:
            try:
                stream = Gio.File.new_for_path(str(path)).replace(None, False, Gio.FileCreateFlags.PRIVATE, None)
                try:
                    self.terminal.write_contents_sync(stream, Vte.WriteFlags.DEFAULT, None)
                finally:
                    stream.close(None)
            except GLib.Error as exc:
                error(self, exc)

    def spawned(self, terminal, pid, exc, data):
        if exc:
            error(self, exc)
            self.destroy()


def main():
    name = sys.argv[1]
    GLib.set_prgname(name)
    GLib.set_application_name(APPS[name].title if name in APPS else name)
    Gdk.set_program_class("PureXTerminal" if name == "Network" else "PureX" + name)
    Gtk.Settings.get_default().set_property("gtk-theme-name", "Adwaita")
    css = Gtk.CssProvider()
    css.load_from_path(str(Path(__file__).with_name("style.css")))
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    try:
        if name in ("Terminal", "Network"):
            window = Terminal(name == "Network")
        elif name == "Preview":
            filename = sys.argv[2] if len(sys.argv) > 2 else None
            if not filename:
                chooser = Gtk.FileChooserDialog(title="Open Image")
                chooser.add_button("Cancel", Gtk.ResponseType.CANCEL)
                chooser.add_button("Open", Gtk.ResponseType.OK)
                if chooser.run() == Gtk.ResponseType.OK:
                    filename = chooser.get_filename()
                chooser.destroy()
                if not filename:
                    return
            window = Preview(filename)
        elif name in APPS and APPS[name].module:
            module = importlib.import_module(APPS[name].module)
            args = sys.argv[2:]
            if name != "Explorer":
                args = [Gio.File.new_for_uri(arg).get_path() or arg
                        if arg.startswith("file://") else arg for arg in args]
            window = module.create(name, args)
        elif name == "TextEdit":
            if len(sys.argv) == 4 and sys.argv[2] == "--new-document":
                window = TextEdit(None)
                window.buffer.set_text(sys.argv[3])
                window.buffer.set_modified(bool(sys.argv[3]))
            else:
                window = TextEdit(sys.argv[2] if len(sys.argv) > 2 else None)
        else:
            raise ValueError("Unknown application " + name)
    except (GLib.Error, ValueError, ImportError, OSError, subprocess.SubprocessError) as exc:
        error(None, exc)
        return
    window.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
