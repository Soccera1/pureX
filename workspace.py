"""Live desktop files, mounted volumes and Finder file actions."""
from pathlib import Path
import os
import photos
import shares
from gi.repository import Gdk, Gio, GLib, Gtk, Pango
from art import document_icon, icon
import fileops
from alerts import error
from finder import HOME, PLACES, confirm

DESKTOP = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or HOME / "Desktop")


def menu_at(event, actions):
    menu = Gtk.Menu()
    for title, action in actions:
        item = Gtk.MenuItem(label=title)
        item.connect("activate", lambda _, callback=action: callback())
        menu.append(item)
    menu.show_all()
    menu.popup_at_pointer(event)
    return True


def properties(item):
    try:
        stat = item.lstat()
        dialog = Gtk.Dialog(title="Get Info")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("OK", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        grid = Gtk.Grid(column_spacing=18, row_spacing=10, border_width=20)
        dialog.get_content_area().add(grid)
        values = [
            ("Name", item.name or "/"), ("Where", str(item.parent)),
            ("Kind", "Alias" if item.is_symlink() else "Folder" if item.is_dir() else
             Gio.content_type_get_description(Gio.content_type_guess(str(item), None)[0])),
            ("Size", GLib.format_size(stat.st_size)),
            ("Permissions", oct(stat.st_mode & 0o777)),
            ("Modified", GLib.DateTime.new_from_unix_local(int(stat.st_mtime)).format("%c")),
        ]
        if item.is_symlink():
            values.append(("Original", os.readlink(item)))
        for row, (key, value) in enumerate(values):
            grid.attach(Gtk.Label(label=key, xalign=1), 0, row, 1, 1)
            grid.attach(Gtk.Label(label=value, selectable=True, wrap=True, max_width_chars=50,
                                  xalign=0), 1, row, 1, 1)
        old = fileops.comment(item)
        comment = Gtk.Entry(text=old, activates_default=True, width_chars=32, max_length=1000)
        comment.set_sensitive(not item.is_symlink() and hasattr(os, "setxattr"))
        grid.attach(Gtk.Label(label="Comments", xalign=1), 0, len(values), 1, 1)
        grid.attach(comment, 1, len(values), 1, 1)
        dialog.show_all()
        while dialog.run() == Gtk.ResponseType.OK:
            try:
                if comment.get_text() != old:
                    fileops.write_comment(item, comment.get_text())
                break
            except OSError as exc:
                error(dialog, exc)
        dialog.destroy()
    except OSError as exc:
        error(None, exc)


class Workspace:
    def __init__(self, desktop, overlay):
        self.desktop = desktop
        self.grid = Gtk.Grid(column_spacing=5, row_spacing=4, halign=Gtk.Align.END,
                             valign=Gtk.Align.START, margin_top=38, margin_end=10)
        overlay.add_overlay(self.grid)
        self.volumes = Gio.VolumeMonitor.get()
        for event in ("mount-added", "mount-removed", "mount-changed"):
            self.volumes.connect(event, self.refresh)
        if os.environ.get("PUREX_PREVIEW") != "1":
            self.volumes.connect("mount-added", self.camera_added)
        self.directory = Gio.File.new_for_path(str(DESKTOP))
        self.monitor = None
        self.watched = None
        self.pending = 0
        self.watch()
        desktop.desktop.connect("button-press-event", self.context)
        desktop.desktop.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.accept_drop(desktop.desktop, DESKTOP)

    def camera_added(self, monitor, mount):
        path = mount.get_root().get_path()
        if not path or not mount.get_root().is_native() or not photos.options().get("folder"):
            return
        folder = photos.camera_folder(Path(path))
        if folder:
            self.desktop.application("ImageCapture", folder, "--camera-mounted")

    def watch(self):
        # On a new account the desktop directory may not exist at login.
        directory = self.directory
        while not directory.query_exists(None) and directory.get_parent():
            directory = directory.get_parent()
        if self.watched and self.watched.equal(directory):
            return
        if self.monitor:
            self.monitor.cancel()
        try:
            self.monitor = directory.monitor_directory(Gio.FileMonitorFlags.NONE, None)
            self.monitor.connect("changed", self.changed)
            self.watched = directory
        except GLib.Error:
            self.watched = None

    def changed(self, monitor, file, other, event):
        if not self.pending:
            self.pending = GLib.timeout_add(120, self.rescan)

    def rescan(self):
        self.pending = 0
        self.watch()
        self.refresh()
        return False

    def accept_drop(self, widget, destination):
        widget.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        widget.drag_dest_add_uri_targets()
        widget.connect("drag-data-received", self.drop, destination)

    def drop(self, widget, context, x, y, data, info, timestamp, destination):
        try:
            destination.mkdir(exist_ok=True)
            for uri in data.get_uris() or []:
                path = Gio.File.new_for_uri(uri).get_path()
                if path:
                    fileops.background(lambda source=Path(path): fileops.copy(source, destination),
                                       self.copied)
        except (OSError, GLib.Error) as exc:
            error(None, exc)

    def copied(self, message):
        if message:
            error(None, message)

    def open(self, path):
        if path.is_dir():
            self.desktop.browse(path)
        else:
            self.desktop.open_file(path)

    def context(self, widget, event):
        if event.button == 3:
            return menu_at(event, [("New Folder…", lambda: self.rename()),
                                   ("Open Desktop", self.show),
                                   ("System Preferences…", self.desktop.preferences)])
        return False

    def show(self):
        try:
            DESKTOP.mkdir(exist_ok=True)
            self.desktop.navigate(DESKTOP)
        except OSError as exc:
            error(None, exc)

    def rename(self, path=None):
        entry = Gtk.Entry(text=path.name if path else "Untitled Folder")
        title = "Rename" if path else "New Folder"
        if not confirm(None, title, title, entry):
            return
        name = entry.get_text()
        if not name or name in (".", "..") or "/" in name:
            return error(None, "Enter a valid name.")
        try:
            if path:
                Gio.File.new_for_path(str(path)).set_display_name(name, None)
            else:
                DESKTOP.mkdir(exist_ok=True)
                (DESKTOP / name).mkdir()
            self.refresh()
        except (GLib.Error, OSError) as exc:
            error(None, exc)

    def trash(self, path):
        if confirm(None, f"Move “{path.name}” to Trash?", "Move to Trash"):
            try:
                Gio.File.new_for_path(str(path)).trash(None)
            except GLib.Error as exc:
                error(None, exc)

    def refresh(self, *_):
        if not hasattr(self.desktop, "height"):
            return
        for child in self.grid.get_children():
            child.destroy()
        margin = 10
        if self.desktop.edge == "right" and not self.desktop.settings.get("autohide"):
            margin += self.desktop.size + 30
        self.grid.set_margin_end(margin)
        items = list(PLACES[:2])
        mounted = {}
        for mount in ([] if self.desktop.settings.get("hide_drives") else self.volumes.get_mounts()):
            path = mount.get_root().get_path()
            if path and path != "/" and not mount.is_shadowed():
                items.append(("disk", mount.get_name(), Path(path)))
                mounted[Path(path)] = mount
        try:
            files = sorted(p for p in DESKTOP.iterdir() if not p.name.startswith("."))
        except OSError:
            files = []
        for path in files:
            folder = path.is_dir()
            hide = not folder and self.desktop.settings.get("hide_extensions")
            items.append(("folder" if folder else document_icon(path), path.stem if hide else path.name, path))
        rows = max(1, (self.desktop.height - 135) // 95)
        columns = max(1, self.desktop.width // 108)
        limit = rows * columns
        if len(items) > limit:
            items = items[:limit-1] + [("folder", "More…", DESKTOP)]
        last = (len(items) - 1) // rows
        for index, (image, label, path) in enumerate(items):
            button = Gtk.Button()
            button.set_direction(Gtk.TextDirection.LTR)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            box.add(Gtk.Image.new_from_pixbuf(icon(image, 54)))
            caption = Gtk.Label(label=label, max_width_chars=13, wrap=True, lines=2,
                                wrap_mode=Pango.WrapMode.WORD_CHAR, justify=Gtk.Justification.CENTER,
                                ellipsize=Pango.EllipsizeMode.END)
            box.add(caption)
            button.add(box)
            button.set_tooltip_text(str(path))
            button.connect("clicked", lambda _, target=path: self.open(target))
            if path in files:
                button.connect("button-press-event", self.file_menu, path)
                button.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [], Gdk.DragAction.COPY)
                button.drag_source_add_uri_targets()
                button.connect("drag-data-get", self.drag, path)
            elif path in mounted:
                button.connect("button-press-event", self.volume_menu, mounted[path])
            if path.is_dir():
                self.accept_drop(button, path)
            self.grid.attach(button, last - index // rows, index % rows, 1, 1)
        self.grid.show_all()

    def drag(self, button, context, data, info, timestamp, path):
        data.set_uris([path.as_uri()])

    def volume_menu(self, button, event, mount):
        if event.button != 3:
            return False
        actions = [("Open", lambda: shares.open_share(self.desktop, mount.get_root()))]
        if mount.can_unmount() and os.environ.get("PUREX_PREVIEW") != "1":
            actions.append(("Unmount", lambda: shares.disconnect(None, mount, self.refresh)))
        return menu_at(event, actions)

    def file_menu(self, button, event, path):
        if event.button == 3:
            return menu_at(event, [("Open", lambda: self.open(path)),
                                   ("Get Info", lambda: properties(path)),
                                   ("Rename…", lambda: self.rename(path)),
                                   ("Move to Trash…", lambda: self.trash(path))])
        return False
