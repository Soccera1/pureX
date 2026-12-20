from pathlib import Path
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango
from art import document_icon, icon
from alerts import error
import fileops
import catalog
from shares import connect_server

HOME = Path.home()
TRASH = Path(GLib.get_user_data_dir()) / "Trash/files"
COMPUTER = "Computer"
APPS = "Applications"
APP_FOLDERS = ("AppleScript", "Utilities", "Other Applications")


def app_folder(key):
    if key in ("ScriptEditor", "ScriptRunner"):
        return "AppleScript"
    if key == "Terminal" or (catalog.APPS[key].module == "tools" and key != "InternetConnect"):
        return "Utilities"
    return APPS
PLACES = [
    ("disk", "PureX HD", Path("/")),
    ("home", "Home", HOME),
    ("apps", APPS, APPS),
    ("trash", "Trash", TRASH),
]


def confirm(parent, message, action, entry=None):
    dialog = Gtk.Dialog(title=message, transient_for=parent, modal=True)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button(action, Gtk.ResponseType.OK)
    box = dialog.get_content_area()
    box.set_border_width(16)
    box.set_spacing(10)
    box.add(Gtk.Label(label=message))
    if entry:
        box.add(entry)
        entry.connect("activate", lambda *_: dialog.response(Gtk.ResponseType.OK))
        dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    if entry:
        entry.grab_focus()
        entry.select_region(0, -1)
    accepted = dialog.run() == Gtk.ResponseType.OK
    if entry:
        box.remove(entry)
    dialog.destroy()
    return accepted


class Finder(Gtk.Window):
    copied_files = ()

    def __init__(self, location, desktop):
        super().__init__(title="Finder")
        self.desktop = desktop
        self.set_icon(icon("finder", 48))
        self.set_default_size(610, 355)
        self.history = []
        self.icon_size = desktop.settings.get("icon_size", 52)
        self.show_sizes = desktop.settings.get("show_sizes", False)
        self.location = None
        self.hidden = False
        self.list_mode = False
        self.monitor = None
        self.pending = 0
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(box)
        toolbar = Gtk.Box(spacing=8, border_width=5)
        toolbar.set_name("toolbar")
        self.toolbar = toolbar
        box.pack_start(toolbar, False, False, 0)

        def segment(title, labels, actions):
            group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, valign=Gtk.Align.CENTER)
            controls = Gtk.Box()
            controls.set_name("segment")
            group.add(controls)
            group.add(Gtk.Label(label=title))
            toolbar.pack_start(group, False, False, 2)
            for label, callback in zip(labels, actions):
                button = Gtk.Button(label=label)
                button.connect("clicked", lambda _, call=callback: call())
                controls.add(button)
            return controls.get_children()

        self.back_button, self.up_button = segment("Back    Up", ("◀", "▲"), (self.back, self.up))
        self.views = segment("View", ("▦", "☰", "▥"),
                             (lambda: self.view(False), lambda: self.view(True),
                              lambda: self.view("columns")))
        for button, name in zip(self.views, ("Icons", "List", "Columns")):
            button.set_tooltip_text(name)
        toolbar.add(Gtk.Separator())
        for label, image, target in [(COMPUTER, "desktop", COMPUTER), ("Home", "home", HOME),
                                     (APPS, "apps", APPS), ("Documents", "documents", None),
                                     ("Trash", "trash", TRASH)]:
            button = Gtk.Button(label=label, always_show_image=True, image_position=Gtk.PositionType.TOP)
            button.get_style_context().add_class("place")
            button.set_image(Gtk.Image.new_from_pixbuf(icon(image, 30)))
            button.connect("clicked", lambda _, place=target: self.go(place) if place else self.documents())
            toolbar.pack_start(button, False, False, 0)
        self.status = Gtk.Label()
        self.status.set_name("status")
        box.pack_start(self.status, False, False, 0)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        box.pack_start(self.scroll, True, True, 0)
        self.scroll.set_overlay_scrolling(False)
        self.model = Gtk.ListStore(GdkPixbuf.Pixbuf, str, object, str, str, str, GObject.TYPE_INT64, float)
        self.connect("key-press-event", self.key)
        self.connect("destroy", self.stop_monitor)
        self.go(location)
        self.view(desktop.settings.get("list", False))
        self.show_all()

    def documents(self):
        path = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS)
                    or HOME / "Documents")
        try:
            path.mkdir(exist_ok=True)
            self.go(path)
        except OSError as exc:
            error(self, exc)

    def go_to_folder(self):
        base = self.location if isinstance(self.location, Path) else HOME
        entry = Gtk.Entry(text=str(base), width_chars=45)
        if not confirm(self, "Go to Folder", "Go", entry):
            return
        try:
            target = (base / Path(entry.get_text()).expanduser()).resolve(strict=True)
            if target.is_dir():
                self.go(target)
            else:
                self.go(target.parent)
                self.reveal(target)
        except (OSError, RuntimeError) as exc:
            error(self, exc)

    def stop_monitor(self, *_):
        if self.monitor:
            self.monitor.cancel()
            self.monitor = None
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0

    def changed(self, *_):
        if not self.pending:
            self.pending = GLib.timeout_add(180, self.refresh)

    def view_options(self):
        dialog = Gtk.Dialog(title="View Options", transient_for=self)
        box = dialog.get_content_area()
        box.set_border_width(15)
        box.set_spacing(10)
        box.add(Gtk.Label(label="Icon size", xalign=0))
        size = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 24, 128, 4)
        size.set_size_request(290, -1)
        size.set_value(self.icon_size)
        box.add(size)
        sizes = Gtk.CheckButton(label="Show file sizes below icons", active=self.show_sizes)
        box.add(sizes)
        default = Gtk.CheckButton(label="Use these settings for new windows")
        box.add(default)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            self.icon_size = int(size.get_value())
            self.show_sizes = sizes.get_active()
            if default.get_active():
                import control
                updated = dict(self.desktop.settings, icon_size=self.icon_size, show_sizes=self.show_sizes)
                try:
                    control.save(updated)
                    self.desktop.settings = updated
                except (GLib.Error, OSError) as exc:
                    error(dialog, exc)
            self.view("columns" if self.columns else self.list_mode)
        dialog.destroy()

    def view(self, as_list):
        old = self.scroll.get_child()
        if old:
            old.destroy()
        self.columns = as_list == "columns"
        self.list_mode = bool(as_list)
        for position, button in enumerate(self.views):
            style = button.get_style_context()
            style.remove_class("chosen")
            if position == (2 if self.columns else int(self.list_mode)):
                style.add_class("chosen")
        if as_list:
            view = Gtk.TreeView(model=self.model)
            column = Gtk.TreeViewColumn("Name")
            image = Gtk.CellRendererPixbuf()
            column.pack_start(image, False)
            column.add_attribute(image, "pixbuf", 0)
            text = Gtk.CellRendererText()
            column.pack_start(text, True)
            column.add_attribute(text, "text", 1)
            column.set_expand(True)
            view.append_column(column)
            kind = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END, max_width_chars=18)
            view.append_column(Gtk.TreeViewColumn("Kind", kind, text=3))
            if not self.columns:
                view.append_column(Gtk.TreeViewColumn("Date Modified", Gtk.CellRendererText(), text=4))
                view.append_column(Gtk.TreeViewColumn("Size", Gtk.CellRendererText(xalign=1), text=5))
                for heading, key in zip(view.get_columns(), (1, 3, 7, 6)):
                    heading.set_sort_column_id(key)
                    heading.set_resizable(True)
            view.connect("row-activated", lambda _, path, col: self.open(path))
        else:
            view = Gtk.IconView(model=self.model, pixbuf_column=0, text_column=1,
                                item_width=max(78, self.icon_size), margin=10, row_spacing=10)
            view.connect("item-activated", lambda _, path: self.open(path))
            for cell in view.get_cells():
                if isinstance(cell, Gtk.CellRendererText):
                    cell.set_property("ellipsize", Pango.EllipsizeMode.END)
                    cell.set_fixed_size(max(94, self.icon_size), 22)
            if self.show_sizes:
                detail = Gtk.CellRendererText(xalign=.5, foreground="#34669f", scale=.85)
                view.pack_end(detail, False)
                view.add_attribute(detail, "text", 5)
        if as_list:
            view.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        else:
            view.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        self.browser = view
        view.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [], Gdk.DragAction.COPY)
        view.drag_source_add_uri_targets()
        view.connect("drag-data-get", self.drag)
        view.connect("button-press-event", self.context)
        view.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        view.drag_dest_add_uri_targets()
        view.connect("drag-data-received", self.receive_drop)
        if self.columns:
            self.column_box = Gtk.Box()
            self.scroll.add(self.column_box)
            self.parent_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            self.preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=10)
            view.set_headers_visible(False)
            view.get_column(1).set_visible(False)
            view.get_selection().connect("changed", self.preview_selection)
            view.connect("button-release-event", self.column_click)
            for pane in (self.parent_list, view, self.preview):
                scroller = Gtk.ScrolledWindow()
                scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                scroller.set_size_request(175, -1)
                scroller.add(pane)
                self.column_box.pack_start(scroller, True, True, 0)
                if pane != self.preview:
                    self.column_box.add(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
            self.column_box.show_all()
        else:
            self.scroll.add(view)
            view.show()
        self.refresh()
        view.grab_focus()

    def column_click(self, view, event):
        if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
            return False
        if event.button == 1 and view.get_path_at_pos(int(event.x), int(event.y)):
            paths = self.selected()
            if paths:
                item = self.model[paths[0]][2]
                if isinstance(item, str) or (isinstance(item, Path) and (item.is_dir() or item == TRASH)):
                    self.go(item)
        return False

    def preview_selection(self, selection):
        for child in self.preview.get_children():
            child.destroy()
        model, selected = selection.get_selected_rows()
        if len(selected) > 1:
            self.preview.add(Gtk.Label(label=f"{len(selected)} items"))
            self.preview.show_all()
        elif selected:
            picture, name, item, kind = model[selected[0]][:4]
            if isinstance(item, Path):
                image = "folder" if item.is_dir() else document_icon(item)
                picture = icon(image, 72)
                try:
                    if item.is_file():
                        kind = GLib.format_size(item.stat().st_size)
                        if image == "picture":
                            picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(item), 150, 150, True)
                            picture = picture.apply_embedded_orientation()
                        elif image == "file" and item.suffix.casefold() in (".txt", ".md", ".log"):
                            with item.open("rb") as source:
                                kind += "\n\n" + source.read(200).decode("utf-8", "replace").strip()
                except (GLib.Error, OSError):
                    pass
            self.preview.add(Gtk.Image.new_from_pixbuf(picture))
            self.preview.add(Gtk.Label(label=name, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=18))
            self.preview.add(Gtk.Label(label=kind, wrap=True, max_width_chars=18,
                                       wrap_mode=Pango.WrapMode.WORD_CHAR))
            self.preview.show_all()

    def update_path(self):
        for child in self.parent_list.get_children():
            child.destroy()
        places = [(COMPUTER, COMPUTER)]
        if isinstance(self.location, Path) and self.location != TRASH:
            if self.location.is_relative_to(HOME):
                if self.location != HOME:
                    places.append(("Home", HOME))
                places.extend((p.name, p) for p in reversed(self.location.parents)
                              if p != HOME and p.is_relative_to(HOME))
            else:
                places.extend((p.name or "PureX HD", p) for p in reversed(self.location.parents))
        if self.location in APP_FOLDERS:
            places.append((APPS, APPS))
        if self.location != COMPUTER:
            places.append((self.get_title(), self.location))
        for name, path in places:
            button = Gtk.Button(relief=Gtk.ReliefStyle.NONE)
            button.set_name("ancestor")
            button.add(Gtk.Label(label=name, xalign=0, max_width_chars=17,
                                 ellipsize=Pango.EllipsizeMode.MIDDLE))
            if path == self.location:
                button.get_style_context().add_class("chosen")
            button.connect("clicked", lambda _, target=path: self.go(target))
            self.parent_list.add(button)
        self.parent_list.show_all()

    def go(self, destination, remember=True):
        if destination == self.location:
            return
        if remember and self.location is not None:
            self.history.append(self.location)
        self.stop_monitor()
        self.location = destination
        self.back_button.set_sensitive(bool(self.history))
        self.up_button.set_sensitive(destination != COMPUTER)
        if isinstance(destination, Path):
            try:
                if destination != TRASH:
                    self.desktop.places.add("folder", destination)
                directory = Gio.File.new_for_path(str(destination))
                self.monitor = directory.monitor_directory(Gio.FileMonitorFlags.NONE, None)
                self.monitor.connect("changed", self.changed)
            except GLib.Error:
                pass
        self.set_title({Path("/"): "PureX HD", TRASH: "Trash"}.get(destination,
                       destination.name if isinstance(destination, Path) else destination))
        if hasattr(self, "browser"):
            self.refresh()
            self.scroll.get_vadjustment().set_value(0)

    def entries(self):
        if self.location == COMPUTER:
            for image, label, place in PLACES:
                yield image, label, place, "Location"
        elif self.location == "Other Applications":
            for app in sorted(Gio.AppInfo.get_all(), key=lambda a: a.get_name().casefold()):
                if app.should_show() and not (app.get_id() or "").startswith("purex-"):
                    yield app.get_icon() or "apps", app.get_display_name(), app, "Application"
        elif self.location == APPS or self.location in APP_FOLDERS:
            from control import search
            clients = [(app.icon, app.title, lambda key=key: self.desktop.application(key))
                       for key, app in catalog.APPS.items() if app_folder(key) == self.location]
            if self.location == APPS:
                for folder in APP_FOLDERS:
                    yield "folder", folder, folder, "Folder"
                clients.extend([
                    ("sherlock", "Sherlock", lambda: search(self.desktop, files=True)),
                    ("prefs", "System Preferences", self.desktop.preferences),
                ])
            for image, title, action in sorted(clients, key=lambda row: row[1].casefold()):
                yield image, title, action, "Application"
        else:
            if self.location == TRASH and not TRASH.exists():
                return
            for path in sorted(self.location.iterdir(), key=lambda p: p.name.casefold()):
                if self.hidden or not path.name.startswith("."):
                    folder = path.is_dir()
                    name = GLib.filename_display_name(path.name)
                    if not folder and self.desktop.settings.get("hide_extensions"):
                        name = Path(name).stem
                    kind = "Alias" if path.is_symlink() else "Folder" if folder else "Document"
                    image = "folder" if folder else document_icon(path)
                    if kind == "Document" and self.list_mode:
                        mime = Gio.content_type_guess(str(path), None)[0]
                        kind = Gio.content_type_get_description(mime)
                    yield image, name, path, kind

    def refresh(self):
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = 0
        if self.columns:
            self.update_path()
        self.model.clear()
        size = 22 if self.list_mode else self.icon_size
        try:
            for image, name, target, kind in self.entries():
                if isinstance(image, str):
                    picture = icon(image, size)
                else:
                    info = Gtk.IconTheme.get_default().lookup_by_gicon(image, size, Gtk.IconLookupFlags.FORCE_SIZE)
                    try:
                        picture = info.load_icon() if info else icon("apps", size)
                    except GLib.Error:
                        picture = icon("apps", size)
                modified, length, count, timestamp = "", "", -1, 0.0
                if (self.list_mode or self.show_sizes) and not self.columns and isinstance(target, Path):
                    try:
                        stat = target.lstat()
                        timestamp = stat.st_mtime
                        modified = GLib.DateTime.new_from_unix_local(int(timestamp)).format("%x %H:%M")
                        if kind != "Folder":
                            count = stat.st_size
                            length = GLib.format_size(count)
                    except OSError:
                        pass
                self.model.append((picture, name, target, kind, modified, length, count, timestamp))
            count = len(self.model)
            label = f"{count} item" + ("" if count == 1 else "s")
            if isinstance(self.location, Path) and self.location != TRASH:
                if self.location.is_relative_to(HOME):
                    display = Path("Home") / self.location.relative_to(HOME)
                else:
                    display = self.location
                label += f"   •   {display}"
            self.status.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            self.status.set_text(label)
        except OSError as exc:
            self.status.set_text(str(exc))
        return False

    def back(self):
        if self.history:
            self.go(self.history.pop(), False)

    def up(self):
        place = self.location
        if place in APP_FOLDERS:
            self.go(APPS)
            return
        self.go(place.parent if isinstance(place, Path) and place not in (Path("/"), TRASH) else COMPUTER)

    def selected(self):
        if self.list_mode:
            return self.browser.get_selection().get_selected_rows()[1]
        return self.browser.get_selected_items()

    def row_at(self, x, y):
        hit = self.browser.get_path_at_pos(int(x), int(y))
        return hit[0] if self.list_mode and hit else hit

    def receive_drop(self, widget, context, x, y, data, info, timestamp):
        destination = self.location
        if self.list_mode:
            x, y = widget.convert_widget_to_bin_window_coords(x, y)
        row = self.row_at(x, y)
        if row is not None:
            target = self.model[row][2]
            if isinstance(target, Path) and target.is_dir():
                destination = target
        if not isinstance(destination, Path) or destination == TRASH:
            return error(self, "Choose a writable destination folder.")
        self.desktop.workspace.drop(widget, context, x, y, data, info, timestamp, destination)

    def context(self, widget, event):
        if event.button != 3:
            return False
        from workspace import menu_at
        row = self.row_at(event.x, event.y)
        if row is None:
            if self.location == TRASH:
                return menu_at(event, [("Empty Trash…", self.empty_trash)])
            if isinstance(self.location, Path):
                return menu_at(event, [("New Folder…", lambda: self.change_name(True)),
                                       ("Paste", self.paste)])
            return False
        item = self.model[row][2]
        if row not in self.selected():
            self.reveal(item)
        actions = [("Open", self.open)]
        if isinstance(item, Path):
            if isinstance(self.location, Path) and item.is_file():
                actions.append(("Open With…", self.open_with))
            actions.append(("Get Info", lambda: self.desktop.properties(item)))
            if self.location == TRASH:
                actions.append(("Put Back", self.put_back))
            elif isinstance(self.location, Path):
                actions.extend([("Copy", self.copy), ("Rename…", self.change_name),
                                ("Duplicate", self.duplicate), ("Make Alias", lambda: self.duplicate(True)),
                                ("Move to Trash…", self.trash)])
        return menu_at(event, actions)

    def drag(self, widget, context, data, info, timestamp):
        files = [self.model[path][2] for path in self.selected()]
        data.set_uris([file.as_uri() for file in files if isinstance(file, Path)])

    def reveal(self, item):
        for row in self.model:
            if row[2] == item:
                if self.list_mode:
                    self.browser.set_cursor(row.path)
                else:
                    self.browser.unselect_all()
                    self.browser.select_path(row.path)
                    self.browser.scroll_to_path(row.path, True, 0.5, 0.5)
                return

    def add_favorites(self):
        paths = [self.model[row][2] for row in self.selected()] or [self.location]
        for path in paths:
            if isinstance(path, Path) and path != TRASH and self.location != TRASH:
                self.desktop.places.add("favorite", path)
        self.status.set_text("Open Go → Favorites to see saved items.")

    def select_all(self):
        target = self.browser.get_selection() if self.list_mode else self.browser
        target.select_all()

    def info(self):
        paths = self.selected()
        item = self.model[paths[0]][2] if paths else self.location
        if isinstance(item, Path):
            self.desktop.properties(item)

    def open(self, path=None):
        if path is None:
            paths = self.selected()
            if not paths:
                return
            if len(paths) > 1 and isinstance(self.location, Path):
                for item in [self.model[row][2] for row in paths]:
                    if item.is_dir():
                        self.desktop.browse(item)
                    else:
                        self.desktop.open_file(item)
                return
            path = paths[0]
        item = self.model[path][2]
        try:
            if callable(item):
                item()
            elif isinstance(item, Gio.AppInfo):
                item.launch([], Gdk.Display.get_default().get_app_launch_context())
            elif isinstance(item, Path) and not item.is_dir() and item != TRASH:
                self.desktop.open_file(item.resolve(strict=True) if item.is_symlink() else item)
            else:
                self.go(item)
        except (GLib.Error, OSError, RuntimeError) as exc:
            error(self, exc)

    def open_with(self):
        paths = self.selected()
        if len(paths) != 1 or not isinstance(self.location, Path):
            return error(self, "Select one document first.")
        target = self.model[paths[0]][2]
        if not target.is_file():
            return error(self, "Select a regular file.")
        kind, _ = Gio.content_type_guess(str(target), None)
        dialog = Gtk.Dialog(title="Open With", transient_for=self)
        box = dialog.get_content_area()
        box.set_border_width(15)
        box.set_spacing(8)
        box.add(Gtk.Label(label=target.name, max_width_chars=45, ellipsize=Pango.EllipsizeMode.MIDDLE))
        choices = Gtk.ComboBoxText()
        choices.append("default", "PureX Default")
        for key, app in sorted(catalog.APPS.items(), key=lambda row: row[1].title):
            if app.types or key == "iMovie":
                choices.append(key, app.title)
        choices.append("other", "Other Application…")
        current = self.desktop.settings.get("handlers", {}).get(kind, "default")
        choices.set_active_id(current if current in catalog.APPS else "default")
        box.add(choices)
        remember = Gtk.CheckButton(label="Always use for " + Gio.content_type_get_description(kind))
        box.add(remember)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Open", Gtk.ResponseType.OK)
        dialog.show_all()
        response = dialog.run()
        key = choices.get_active_id()
        persist = remember.get_active()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return
        if key == "other":
            file = Gio.File.new_for_path(str(target))
            chooser = Gtk.AppChooserDialog.new(self, Gtk.DialogFlags.MODAL, file)
            try:
                if chooser.run() == Gtk.ResponseType.OK:
                    app = chooser.get_app_info()
                    app.launch([file], self.get_display().get_app_launch_context())
                    if persist and app.get_id():
                        self.desktop.set_handler(kind, "desktop:" + app.get_id())
            except (GLib.Error, OSError) as exc:
                error(self, exc)
            finally:
                chooser.destroy()
        else:
            try:
                if persist:
                    self.desktop.set_handler(kind, key)
                self.desktop.open_file(target, key)
            except (GLib.Error, OSError) as exc:
                error(self, exc)

    def burn_disc(self):
        from optical import prepare
        items = [self.model[row][2] for row in self.selected()]
        prepare(self, [p for p in items if isinstance(p, Path)])

    def duplicate(self, alias=False):
        if not isinstance(self.location, Path) or self.location == TRASH:
            return
        files = [self.model[row][2] for row in self.selected()]
        if files:
            fileops.background(lambda: [fileops.duplicate(path, alias) for path in files], self.finished)

    def change_name(self, create=False):
        if not isinstance(self.location, Path) or self.location == TRASH:
            return
        paths = self.selected()
        if not create and not paths:
            return
        if not create and len(paths) != 1:
            return error(self, "Select one item to rename.")
        source = None if create else self.model[paths[0]][2]
        entry = Gtk.Entry(text="Untitled Folder" if create else source.name)
        action = "New Folder" if create else "Rename"
        if not confirm(self, action, action, entry):
            return
        name = entry.get_text()
        if not name or "/" in name or name in (".", ".."):
            return error(self, "Enter a valid file name.")
        try:
            if create:
                (self.location / name).mkdir()
            else:
                Gio.File.new_for_path(str(source)).set_display_name(name, None)
            self.refresh()
        except (GLib.Error, OSError) as exc:
            error(self, exc)

    def trash(self):
        paths = self.selected()
        if paths and isinstance(self.location, Path) and self.location != TRASH:
            items = [self.model[path][2] for path in paths]
            label = f"“{items[0].name}”" if len(items) == 1 else f"{len(items)} items"
            if confirm(self, f"Move {label} to Trash?", "Move to Trash"):
                def move():
                    for item in items:
                        Gio.File.new_for_path(str(item)).trash(None)
                fileops.background(move, self.finished)

    def toggle_hidden(self):
        self.hidden = not self.hidden
        self.refresh()

    def copy(self):
        paths = self.selected()
        if not paths:
            return
        item = self.model[paths[0]][2]
        if not isinstance(item, Path) or not isinstance(self.location, Path):
            return error(self, "Select a file or folder to copy.")
        Finder.copied_files = tuple(self.model[row][2] for row in paths)

    def paste(self):
        sources = Finder.copied_files
        if not sources:
            return error(self, "Copy a file in Finder first.")
        if not isinstance(self.location, Path) or self.location == TRASH:
            return error(self, "Open a destination folder first.")
        destination = self.location
        label = sources[0].name if len(sources) == 1 else f"{len(sources)} items"
        self.status.set_text(f"Copying {label}…")
        def copy_all():
            for source in sources:
                fileops.copy(source, destination)
        fileops.background(copy_all, self.finished)

    def finished(self, message):
        if self.get_visible():
            self.refresh()
        if message:
            error(self if self.get_visible() else None, message)

    def put_back(self):
        if self.location != TRASH or not self.selected():
            return error(self, "Select an item in Trash first.")
        items = [self.model[row][2] for row in self.selected()]
        def restore_all():
            for item in items:
                fileops.restore(item)
        fileops.background(restore_all, self.finished)

    def empty_trash(self):
        try:
            items = list(TRASH.iterdir()) if TRASH.exists() else []
        except OSError as exc:
            return error(self, exc)
        if not items:
            return error(self, "Trash is empty.")
        if confirm(self, f"Permanently delete {len(items)} items from Trash?", "Empty Trash"):
            fileops.background(lambda: fileops.empty(items), self.finished)

    def key(self, widget, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            actions = {Gdk.KEY_l: self.go_to_folder,
                       Gdk.KEY_j: self.view_options, Gdk.KEY_t: self.add_favorites,
                       Gdk.KEY_a: self.select_all, Gdk.KEY_i: self.info, Gdk.KEY_o: self.open,
                       Gdk.KEY_k: lambda: connect_server(self.desktop),
                       Gdk.KEY_1: lambda: self.view(False), Gdk.KEY_2: lambda: self.view(True),
                       Gdk.KEY_3: lambda: self.view("columns"), Gdk.KEY_c: self.copy, Gdk.KEY_v: self.paste,
                       Gdk.KEY_h: self.toggle_hidden, Gdk.KEY_w: self.close,
                       Gdk.KEY_d: self.duplicate, Gdk.KEY_m: lambda: self.duplicate(True),
                       Gdk.KEY_n: lambda: self.change_name(True)}
        else:
            actions = {Gdk.KEY_F5: self.refresh, Gdk.KEY_F2: self.change_name,
                       Gdk.KEY_BackSpace: self.back, Gdk.KEY_Delete: self.trash}
        if event.keyval in actions:
            actions[event.keyval]()
            return True
        return False
