"""Finder's Connect to Server, using the session's GIO volume backends."""
from pathlib import Path
from urllib.parse import urlsplit

from gi.repository import Gdk, Gio, GLib, Gtk

from alerts import error
from client import append, button, column, scroll, table
import fileops


def server_uri(raw):
    raw = raw.strip()
    if raw.startswith("//"):
        raw = "smb:" + raw
    parsed = urlsplit(raw)
    if parsed.scheme not in ("smb", "afp", "dav", "davs", "sftp", "nfs", "ftp", "ftps"):
        raise ValueError("Use a share address such as smb://server/share or davs://server/folder.")
    if not parsed.hostname or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("Enter the server and path only. Supply a password in the connection prompt.")
    return raw


def connect_server(desktop):
    dialog = Gtk.Dialog(title="Connect to Server", transient_for=desktop.last_finder())
    box = dialog.get_content_area()
    box.set_border_width(15)
    box.set_spacing(8)
    box.add(Gtk.Label(label="Server Address", xalign=0))
    address = Gtk.Entry(placeholder_text="smb://server/share", width_chars=50, activates_default=True)
    box.add(address)
    schemes = set(Gio.Vfs.get_default().get_supported_uri_schemes())
    available = sorted(schemes.intersection(("smb", "afp", "dav", "davs", "sftp", "nfs", "ftp", "ftps")))
    box.add(Gtk.Label(label="Installed protocols   " + ", ".join(available), xalign=0))
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Connect", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    while dialog.run() == Gtk.ResponseType.OK:
        try:
            uri = server_uri(address.get_text())
            scheme = urlsplit(uri).scheme
            if scheme not in schemes:
                raise ValueError(f"Install the GVfs backend for {scheme} to connect to this server.")
        except ValueError as exc:
            error(dialog, exc)
            continue
        remote = Gio.File.new_for_uri(uri)
        dialog.destroy()
        operation = Gtk.MountOperation.new(desktop.last_finder())

        def mounted(file, result):
            try:
                file.mount_enclosing_volume_finish(result)
            except GLib.Error as exc:
                if not exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.ALREADY_MOUNTED):
                    if not exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.FAILED_HANDLED):
                        error(desktop.last_finder(), exc)
                    return
            open_share(desktop, file)
        remote.mount_enclosing_volume(Gio.MountMountFlags.NONE, operation, None, mounted)
        return
    dialog.destroy()


def open_share(desktop, file):
    local = file.get_path()
    if local:
        desktop.browse(Path(local))
    else:
        ShareWindow(desktop, file).show_all()


def list_files(folder):
    listing = folder.enumerate_children("standard::name,standard::display-name,standard::type,standard::size",
                                        Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None)
    try:
        rows = []
        for info in listing:
            directory = info.get_file_type() == Gio.FileType.DIRECTORY
            label = "Folder" if directory else GLib.format_size(info.get_size())
            rows.append((info.get_display_name(), label, (folder.get_child(info.get_name()), directory)))
        return sorted(rows, key=lambda row: (not row[2][1], row[0].casefold()))
    finally:
        listing.close(None)


def copy_tree(source, destination, cancel):
    flags = Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS
    if destination.equal(source) or destination.has_prefix(source):
        raise ValueError("Choose a destination outside the source folder.")
    pending = [(source, destination)]
    while pending:
        current, target = pending.pop()
        info = current.query_info("standard::type,standard::is-symlink", flags, cancel)
        if info.get_is_symlink():
            raise ValueError("Network transfers do not follow aliases.")
        if info.get_file_type() == Gio.FileType.REGULAR:
            current.copy(target, Gio.FileCopyFlags.NOFOLLOW_SYMLINKS, cancel, None)
        elif info.get_file_type() == Gio.FileType.DIRECTORY:
            target.make_directory(cancel)
            listing = current.enumerate_children("standard::name", flags, cancel)
            try:
                while child := listing.next_file(cancel):
                    name = child.get_name()
                    if name in ("", ".", "..") or "/" in name:
                        raise ValueError("The server returned an invalid file name.")
                    pending.append((current.get_child(name), target.get_child(name)))
            finally:
                listing.close(None)
        else:
            raise ValueError("Transfer regular files and folders only.")


def disconnect(parent, mount, done):
    def finished(volume, result):
        try:
            volume.unmount_with_operation_finish(result)
            done()
        except GLib.Error as exc:
            error(parent, exc)
    operation = Gtk.MountOperation.new(parent)
    mount.unmount_with_operation(Gio.MountUnmountFlags.NONE, operation, None, finished)


class ShareWindow(Gtk.Window):
    """Provide access even on systems with no GVfs FUSE mount."""
    def __init__(self, desktop, folder):
        super().__init__(title="Network")
        self.desktop = desktop
        self.set_default_size(600, 380)
        self.root = folder
        self.alive = True
        self.connect("destroy", self.closed)
        body = column()
        self.add(body)
        tools = Gtk.Box(spacing=5, border_width=6)
        tools.set_name("toolbar")
        body.add(tools)
        self.up = button("Up", lambda: self.go(self.folder.get_parent()))
        tools.add(self.up)
        tools.add(button("Refresh", lambda: self.go(self.folder)))
        tools.add(button("Download…", self.download))
        tools.add(button("Upload…", self.upload))
        tools.add(button("Upload Folder…", lambda: self.upload(True)))
        self.cancel = Gio.Cancellable()
        self.cancel_button = button("Stop", lambda: self.cancel.cancel())
        self.cancel_button.set_sensitive(False)
        tools.add(self.cancel_button)
        tools.add(button("Disconnect", self.eject))
        self.list, self.model = table("Name", "Kind or size")
        self.list.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        self.list.connect("row-activated", self.open_item)
        self.generation = 0
        append(body, scroll(self.list))
        self.status = Gtk.Label()
        self.status.set_name("status")
        body.add(self.status)
        self.connect("key-press-event", self.key)
        self.go(folder)

    def key(self, widget, event):
        if event.keyval == Gdk.KEY_w and event.state & Gdk.ModifierType.CONTROL_MASK:
            self.close()
            return True
        return False

    def closed(self, *_):
        self.alive = False
        self.cancel.cancel()

    def go(self, folder):
        if not folder:
            return
        self.generation += 1
        generation = self.generation
        self.folder = folder
        self.up.set_sensitive(not folder.equal(self.root) and folder.get_parent() is not None)
        self.set_title(folder.get_parse_name())
        self.status.set_text("Reading folder…")
        self.model.clear()
        rows = []
        def load():
            rows.extend(list_files(folder))
        def finish(message):
            if not self.alive or self.generation != generation:
                return
            for row in rows:
                self.model.append(row)
            self.status.set_text(message or f"{len(rows)} items")
        fileops.background(load, finish)

    def open_item(self, view, row, column):
        source, directory = self.model[row][-1]
        if directory:
            self.go(source)
        else:
            self.download()

    def transfer(self, sources, folder):
        if self.cancel_button.get_sensitive():
            return error(self, "A transfer is already in progress.")
        self.cancel = Gio.Cancellable()
        self.cancel_button.set_sensitive(True)
        self.status.set_text("Copying…")

        def worker():
            for source in sources:
                name = source.get_basename()
                if not name or name in (".", "..") or "/" in name:
                    raise ValueError("Choose a named file or folder.")
                copy_tree(source, folder.get_child(name), self.cancel)

        def finish(message):
            if self.alive:
                self.cancel_button.set_sensitive(False)
                self.go(self.folder)
                if message:
                    error(self, message + "\nFiles already copied have been kept.")
        fileops.background(worker, finish)

    def download(self):
        model, rows = self.list.get_selection().get_selected_rows()
        sources = [model[row][-1][0] for row in rows]
        if not sources:
            return
        dialog = Gtk.FileChooserDialog(title="Download to Folder", action=Gtk.FileChooserAction.SELECT_FOLDER,
                                       transient_for=self)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Download", Gtk.ResponseType.OK)
        if dialog.run() == Gtk.ResponseType.OK:
            self.transfer(sources, dialog.get_file())
        dialog.destroy()

    def upload(self, directories=False):
        mode = Gtk.FileChooserAction.SELECT_FOLDER if directories else Gtk.FileChooserAction.OPEN
        dialog = Gtk.FileChooserDialog(title="Upload", action=mode, transient_for=self)
        dialog.set_select_multiple(True)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Upload", Gtk.ResponseType.OK)
        if dialog.run() == Gtk.ResponseType.OK:
            self.transfer(dialog.get_files(), self.folder)
        dialog.destroy()

    def eject(self):
        try:
            disconnect(self, self.root.find_enclosing_mount(None), self.close)
        except GLib.Error as exc:
            error(self, exc)
