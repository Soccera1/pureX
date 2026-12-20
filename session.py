import ctypes
import datetime
import os
from pathlib import Path
import signal
import subprocess
import sys

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("Wnck", "3.0")
from gi.repository import Gdk, GdkPixbuf, GdkX11, Gio, GLib, Gtk, Wnck
try:
    from gi.repository import GLibUnix
except ImportError:
    GLibUnix = None

from art import icon, wallpaper
from alerts import error
from finder import APPS, COMPUTER, HOME, PLACES, TRASH, Finder, confirm
from workspace import Workspace, properties, menu_at
from services import Services
from system_controls import SystemControls, lock, set_sound
import control
from places import Places, Submenu, populate
import fileops
from shares import connect_server
from catalog import APPS as CLIENTS, HANDLERS


def reserve(window, top=0, bottom=0, left=0, right=0):
    """Publish the panel's reserved area via EWMH. GDK 3 lacks a strut setter."""
    x = ctypes.CDLL("libX11.so.6")
    display = ctypes.c_void_p(hash(window.get_display().get_xdisplay()))
    x.XInternAtom.restype = ctypes.c_ulong
    prop = x.XInternAtom(display, b"_NET_WM_STRUT", 0)
    data = (ctypes.c_ulong * 4)(left, right, top, bottom)
    x.XChangeProperty(display, ctypes.c_ulong(window.get_window().get_xid()),
                      ctypes.c_ulong(prop), 6, 32, 0, data, 4)


def shell_window(name, desktop=False):
    window = Gtk.Window(title=name)
    window.set_name(name)
    window.set_type_hint(Gdk.WindowTypeHint.DESKTOP if desktop else Gdk.WindowTypeHint.DOCK)
    window.set_decorated(False)
    window.set_accept_focus(desktop)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    window.stick()
    if not desktop:
        window.set_keep_above(True)
    visual = window.get_screen().get_rgba_visual()
    if visual:
        window.set_visual(visual)
    return window


def event_time():
    return Gtk.get_current_event_time() or GdkX11.x11_get_server_time(Gdk.get_default_root_window())


def activate(window):
    timestamp = event_time()
    if window.is_minimized():
        window.unminimize(timestamp)
    window.activate(timestamp)


def zoom(window):
    if window.is_maximized():
        window.unmaximize()
    else:
        window.maximize()


class Desktop:
    def __init__(self):
        self.screen = Gdk.Screen.get_default()
        self.windows = Wnck.Screen.get_default()
        self.windows.force_update()
        self.finders = {}
        self.hidden = set()
        self.settings = control.read_settings()
        self.places = Places(self)
        self.desktop = shell_window("desktop", True)
        self.background = Gtk.Image()
        overlay = Gtk.Overlay()
        overlay.add(self.background)
        self.desktop.add(overlay)
        self.workspace = Workspace(self, overlay)
        self.panel = shell_window("panel")
        panel = Gtk.Box()
        self.panel.add(panel)
        self.bar = Gtk.MenuBar()
        panel.pack_start(self.bar, False, False, 0)
        self.client_menu = Gtk.Box()
        panel.pack_start(self.client_menu, False, False, 0)
        self.trailing = Gtk.MenuBar()
        panel.pack_start(self.trailing, False, False, 0)
        self.clock = Gtk.Label(margin_end=15)
        date = Gtk.EventBox()
        date.add(self.clock)
        date.connect("button-press-event", lambda *_: control.calendar(self.services.history))
        panel.pack_end(date, False, False, 0)
        self.system = SystemControls(self, panel)
        search = Gtk.Button()
        search.set_image(Gtk.Image.new_from_pixbuf(icon("search", 18)))
        search.get_style_context().add_class("extra")
        search.set_tooltip_text("Find Applications  •  Super+Space")
        search.connect("clicked", lambda *_: control.search(self))
        panel.pack_end(search, False, False, 3)
        self.tick()
        GLib.timeout_add_seconds(1, self.tick)
        self.dock = shell_window("dockwindow")
        self.dock_hidden = False
        self.zoomed = None
        self.dock_icons = []
        GLib.timeout_add(45, self.magnify)
        self.dock_box = Gtk.Box()
        self.dock_box.set_name("dock")
        self.dock.add(self.dock_box)
        self.dock.connect("size-allocate", self.position_dock)
        self.screen.connect("size-changed", self.layout)
        self.layout()
        self.windows.connect("active-window-changed", self.update)
        self.windows.connect("window-opened", self.track)
        self.windows.connect("window-closed", self.update)
        for window in self.windows.get_windows():
            self.track(self.windows, window)
        self.update()
        self.services = Services(self)
        control.apply_input(self.settings)
        self.shortcuts()
        if self.settings.get("restore"):
            for entry in self.settings.get("folders", []):
                path = Path(entry)
                if path.is_absolute() and path.is_dir():
                    self.browse(path)
        if not self.finders and self.settings.get("finder", True):
            self.browse()

    def shortcuts(self):
        try:
            gi.require_version("Keybinder", "3.0")
            from gi.repository import Keybinder
        except (ValueError, ImportError):
            return
        Keybinder.init()
        Keybinder.bind("<Super>space", lambda *_: control.search(self))
        Keybinder.bind("<Super>f", lambda *_: control.search(self, files=True))
        Keybinder.bind("<Super>e", lambda *_: self.browse(HOME))
        Keybinder.bind("<Control><Alt>t", lambda *_: self.terminal())
        Keybinder.bind("<Super>h", lambda *_: self.group_action("hide"))
        Keybinder.bind("<Super><Alt>h", lambda *_: self.group_action("others"))
        Keybinder.bind("<Super>q", lambda *_: self.group_action("quit"))
        Keybinder.bind("<Super>l", lambda *_: self.system.execute(lock))
        Keybinder.bind("XF86AudioMute", lambda *_: self.system.execute(lambda: set_sound("toggle")))
        Keybinder.bind("<Super>d", lambda *_: self.windows.toggle_showing_desktop(
            not self.windows.get_showing_desktop()))

    def track(self, screen, window):
        window.connect("state-changed", self.update)
        window.connect("name-changed", self.update)
        self.update()

    def tick(self):
        now = datetime.datetime.now()
        pattern = "%H:%M" if self.settings.get("clock24") else "%I:%M"
        if self.settings.get("seconds"):
            pattern += ":%S"
        if not self.settings.get("clock24"):
            pattern += " %p"
        self.clock.set_text(now.strftime("%a  " + pattern))
        self.clock.set_tooltip_text(now.strftime("%A, %B %d, %Y"))
        return True

    def layout(self, *_):
        geometry = self.screen.get_root_window().get_geometry()
        self.width = geometry.width
        self.height = geometry.height
        self.edge = self.settings.get("dock_edge", "bottom")
        if self.edge not in ("left", "right", "bottom"):
            self.edge = "bottom"
        self.vertical = self.edge != "bottom"
        self.dock_box.set_orientation(Gtk.Orientation.VERTICAL if self.vertical else Gtk.Orientation.HORIZONTAL)
        style = self.dock_box.get_style_context()
        if self.vertical:
            style.add_class("vertical-dock")
        else:
            style.remove_class("vertical-dock")
        self.size = 38 if self.settings.get("small") else 56
        self.workspace.refresh()
        picture = self.settings.get("picture")
        image = None
        if picture and self.settings.get("custom_picture"):
            try:
                image = GdkPixbuf.Pixbuf.new_from_file_at_scale(picture, self.width, self.height, False)
            except GLib.Error as exc:
                error(None, exc)
        self.background.set_from_pixbuf(image or wallpaper(self.width, self.height, self.settings.get("graphite")))
        self.dock_hidden = False
        self.desktop.move(0, 0)
        self.desktop.resize(self.width, self.height)
        self.desktop.show_all()
        self.panel.move(0, 0)
        self.panel.resize(self.width, 25)
        self.panel.show_all()
        reserve(self.panel, top=25)
        self.update()

    def position_dock(self, widget, allocation):
        if not self.vertical:
            visible = 2 if self.dock_hidden else allocation.height
            widget.move((self.width - allocation.width) // 2, self.height - visible)
            return
        visible = 2 if self.dock_hidden else allocation.width
        x = visible - allocation.width if self.edge == "left" else self.width - visible
        widget.move(x, max(25, (self.height + 25 - allocation.height) // 2))

    def magnify(self):
        if not self.dock_icons or not (self.settings.get("magnify") or self.settings.get("autohide")):
            return True
        pointer = self.screen.get_display().get_default_seat().get_pointer()
        _, x, y = pointer.get_position()
        left, top = self.dock.get_position()
        dx, dy = x - left, y - top
        inside = (-2 <= dx < self.dock.get_allocated_width() + 2 and
                  -2 <= dy < self.dock.get_allocated_height() + 2)
        if self.settings.get("autohide"):
            if inside == self.dock_hidden:
                self.dock_hidden = not inside
                self.position_dock(self.dock, self.dock.get_allocation())
        if not self.settings.get("magnify"):
            return True
        current = None
        if inside:
            for index, (button, _, _, _) in enumerate(self.dock_icons):
                coords = button.translate_coordinates(self.dock, 0, 0)
                if not coords:
                    continue
                start = coords[1] if self.vertical else coords[0]
                extent = button.get_allocated_height() if self.vertical else button.get_allocated_width()
                if start <= (dy if self.vertical else dx) < start + extent:
                    current = index
                    break
        if self.zoomed != current:
            self.zoomed = current
            for index, (_, widget, image, base) in enumerate(self.dock_icons):
                distance = abs(index - current) if current is not None else 3
                size = int(base * (1.55, 1.28, 1.08, 1)[min(3, distance)])
                pixbuf = icon(image, size) if isinstance(image, str) else image.scale_simple(size, size, 2)
                widget.set_from_pixbuf(pixbuf)
            self.dock.resize(1, 1)
        return True

    def browse(self, location=COMPUTER):
        window = Finder(location, self)
        xid = window.get_window().get_xid()
        self.finders[xid] = window
        window.connect("destroy", lambda *_: self.finders.pop(xid, None))
        window.present_with_time(event_time())
        return window

    def navigate(self, location):
        finder = self.last_finder()
        if finder:
            finder.go(location)
            finder.present_with_time(event_time())
        else:
            self.browse(location)

    def last_finder(self):
        for window in reversed(self.windows.get_windows_stacked()):
            if window.get_xid() in self.finders:
                return self.finders[window.get_xid()]

    def terminal(self):
        if os.environ.get("PUREX_TERMINAL"):
            self.run(os.environ["PUREX_TERMINAL"])
        else:
            self.application("Terminal")

    def application(self, name, *arguments):
        self.run(sys.executable, "-B", Path(__file__).with_name("applications.py"), name, *arguments)
        if name in CLIENTS:
            self.places.add("app", name)

    def editor(self, *files):
        if os.environ.get("PUREX_EDITOR"):
            self.run(os.environ["PUREX_EDITOR"], *files)
        else:
            self.application("TextEdit", *files)

    def set_handler(self, kind, key):
        handlers = dict(self.settings.get("handlers", {}))
        if key == "default":
            handlers.pop(kind, None)
        else:
            handlers[kind] = key
        control.save({**self.settings, "handlers": handlers})
        self.settings["handlers"] = handlers

    def open_file(self, path, handler=None):
        try:
            kind, uncertain = Gio.content_type_guess(str(path), None)
            handler = handler or self.settings.get("handlers", {}).get(kind, "default")
            if handler in CLIENTS:
                self.application(handler, path)
            elif handler.startswith("desktop:"):
                app_id = handler.removeprefix("desktop:")
                app = next((item for item in Gio.AppInfo.get_all() if item.get_id() == app_id), None)
                if not app:
                    raise OSError("The chosen application is unavailable. Use Open With to select another.")
                app.launch([Gio.File.new_for_path(str(path))], self.screen.get_display().get_app_launch_context())
            elif path.suffix.lower() == ".applescript":
                self.application("ScriptEditor", path)
            elif path.suffix.lower() in (".sit", ".sitx"):
                self.application("Expander", path)
            elif kind in HANDLERS and kind != "text/plain":
                self.application(HANDLERS[kind], path)
            elif Gio.content_type_is_a(kind, "text/plain") and path.stat().st_size < 8_000_000:
                self.editor(path)
            else:
                Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
            self.places.add("file", path)
        except (OSError, GLib.Error) as exc:
            error(None, exc)

    properties = staticmethod(properties)

    def run(self, *command):
        try:
            process = subprocess.Popen(command, cwd=HOME, start_new_session=True)
            GLib.child_watch_add(GLib.PRIORITY_DEFAULT, process.pid,
                                 lambda pid, status: setattr(process, "returncode", os.waitstatus_to_exitcode(status)))
        except OSError as exc:
            error(None, exc)

    def about(self):
        dialog = Gtk.AboutDialog(program_name="PureX", version="0.3",
                                 logo=icon("logo", 94),
                                 comments="A UNIX desktop for X11\nInspired by Mac OS X 10.1")
        dialog.run()
        dialog.destroy()

    def preferences(self):
        control.preferences(self)

    def ready_to_exit(self):
        if fileops.pending:
            error(None, "Please wait until Finder finishes the current file operations.")
            return False
        for window in self.windows.get_windows():
            if window.get_class_group_name() == "PureXTextEdit" and window.get_name().startswith("• "):
                activate(window)
                error(None, "Save or close your edited documents before ending this session.")
                return False
        return True

    def close_clients(self, complete):
        """Send normal close requests. A client may prompt or decline to exit."""
        def remaining():
            return [window for window in self.windows.get_windows()
                    if not window.is_skip_tasklist() and window.get_pid() != os.getpid()]

        clients = remaining()
        if not clients:
            complete()
            return
        for window in clients:
            window.close(event_time())
        wait = Gtk.Dialog(title="Closing Applications")
        wait.add_button("Cancel", Gtk.ResponseType.CANCEL)
        label = Gtk.Label(margin=16)
        wait.get_content_area().add(label)
        wait.show_all()

        def check():
            windows = remaining()
            if not windows:
                wait.response(Gtk.ResponseType.OK)
            else:
                label.set_text("Waiting for " + windows[0].get_name()[:48] +
                               "\nSave your work or cancel to stay logged in.")
            return True

        timer = GLib.timeout_add(200, check)
        accepted = wait.run() == Gtk.ResponseType.OK
        GLib.source_remove(timer)
        wait.destroy()
        if accepted and self.ready_to_exit():
            complete()

    def logout(self):
        if not self.ready_to_exit():
            return
        if confirm(None, "End this PureX session?", "Log Out"):
            if self.settings.get("restore"):
                self.settings["folders"] = [str(w.location) for w in self.finders.values()
                                            if isinstance(w.location, Path)]
                try:
                    control.save(self.settings)
                except (OSError, GLib.Error) as exc:
                    return error(None, exc)
            self.close_clients(Gtk.main_quit)

    def menu(self, label, actions, application=False, trailing=False):
        item = Gtk.MenuItem()
        if label:
            item.set_label(label)
        else:
            item.add(Gtk.Image.new_from_pixbuf(icon("logo", 19)))
        if application:
            item.set_name("application")
        menu = Gtk.Menu()
        item.set_submenu(menu)
        populate(menu, actions)
        (self.trailing if trailing else self.bar).append(item)

    def client_commands(self, window):
        bus = self.services.bus
        owner = f"org.purex.Application.p{window.get_pid()}"
        model = Gio.DBusMenuModel.get(bus, owner, "/Menu")
        commands = Gio.DBusActionGroup.get(bus, owner, "/Actions")
        menu = Gtk.MenuBar.new_from_model(model)
        menu.insert_action_group("client", commands)
        self.client_menu.add(menu)
        self.client_menu.show_all()

    def group_action(self, action, active=None):
        active = active or self.windows.get_active_window()
        for window in self.windows.get_windows():
            if window.is_skip_tasklist():
                continue
            if action == "show":
                if window.get_xid() in self.hidden:
                    window.unminimize(event_time())
                continue
            if not active:
                continue
            if active.get_xid() in self.finders:
                same = window.get_xid() in self.finders
            elif active.get_pid() == os.getpid() or not active.get_class_group_name():
                same = window == active
            else:
                same = window.get_class_group() == active.get_class_group()
            if action == "quit":
                if same:
                    window.close(event_time())
            elif same != (action == "others") and not window.is_minimized():
                self.hidden.add(window.get_xid())
                window.minimize()
        if action == "show":
            self.hidden.clear()

    def menus(self, active, tasks):
        for group in (self.bar, self.client_menu, self.trailing):
            for child in group.get_children():
                child.destroy()
        self.menu(None, [("About PureX", self.about), None,
                         ("System Preferences…", self.preferences),
                         ("Applications", lambda: self.navigate(APPS)), None,
                         ("Log Out…", self.logout), None,
                         ("Lock Screen", lambda: self.system.execute(lock)),
                         ("Sleep…", lambda: self.system.request_power("Sleep", "Suspend")),
                         ("Restart…", lambda: self.system.request_power("Restart", "Reboot")),
                         ("Shut Down…", lambda: self.system.request_power("Shut Down", "PowerOff")),
                         None, ("Recent Items", Submenu(self.places.recent))])
        finder = self.finders.get(active.get_xid()) if active else None
        if finder or not active:
            name = "Finder"
        elif active.get_pid() == os.getpid():
            name = "PureX"
        else:
            name = active.get_class_group_name() or active.get_name()
        client = CLIENTS.get(name[5:]) if name.startswith("PureX") else None
        display_name = client.title if client else name
        app = [("System Preferences…", self.preferences)]
        if active:
            app.extend([("Hide " + display_name, lambda: self.group_action("hide", active)),
                        ("Hide Others", lambda: self.group_action("others", active)),
                        ("Close Window", lambda: active.close(event_time())),
                        ("Close All Finder Windows" if finder else "Quit " + display_name,
                         lambda: self.group_action("quit", active))])
        app.append(("Show All", lambda: self.group_action("show")))
        if finder:
            app.extend([None, ("Put Back", finder.put_back), ("Empty Trash…", finder.empty_trash)])
        self.menu(display_name[:24], app, True)
        files = [("New Finder Window", self.browse), ("New Terminal", self.terminal)]
        if finder:
            files.append(("Find…", lambda: control.search(self, files=True)))
            files += [None, ("New Folder…", lambda: finder.change_name(True)),
                      ("Open", finder.open), ("Rename…", finder.change_name),
                      ("Duplicate", finder.duplicate), ("Make Alias", lambda: finder.duplicate(True)),
                      ("Get Info", finder.info), ("Open With…", finder.open_with), ("Burn Disc…", finder.burn_disc),
                      ("Move to Trash…", finder.trash), None, ("Close", finder.close)]
        if client and hasattr(self, "services"):
            self.client_commands(active)
        else:
            self.menu("File", files)
        if finder:
            self.menu("Edit", [("Copy", finder.copy), ("Paste", finder.paste), ("Select All", finder.select_all)])
            self.menu("View", [("as Icons", lambda: finder.view(False)),
                               ("as List", lambda: finder.view(True)),
                               ("as Columns", lambda: finder.view("columns")),
                               ("Toggle Toolbar", lambda: finder.toolbar.set_visible(
                                   not finder.toolbar.get_visible())),
                               ("Show View Options…", finder.view_options),
                               ("Toggle Hidden Files", finder.toggle_hidden),
                               ("Refresh", finder.refresh)])
        go = [("Computer", lambda: self.navigate(COMPUTER)), ("Desktop", self.workspace.show),
              ("Find Applications…", lambda: control.search(self))]
        if finder:
            go.append(("Go to Folder…", finder.go_to_folder))
        go.append(("Connect to Server…", lambda: connect_server(self)))
        if finder:
            go.append(("Add to Favorites", finder.add_favorites))
        go.append(("Favorites", Submenu(self.places.favorites)))
        for _, label, place in PLACES:
            go.append((label, lambda target=place: self.navigate(target)))
        self.menu("Go", go, trailing=True)
        windows = []
        if active:
            windows += [("Minimize", active.minimize), ("Zoom", lambda: zoom(active)), None]
        windows += [(w.get_name()[:60], lambda win=w: activate(win)) for w in tasks]
        self.menu("Window", windows or [("New Finder Window", self.browse)], trailing=True)
        self.menu("Help", [("About PureX", self.about)], trailing=True)
        self.bar.show_all()
        self.trailing.show_all()

    def dock_drop(self, widget, context, x, y, data, info, timestamp, key):
        paths = [Gio.File.new_for_uri(uri).get_path() for uri in data.get_uris() or []]
        if not paths or not all(paths):
            return error(None, "Choose local files or folders.")
        files = [Path(path) for path in paths]
        if key == "Trash":
            if any(path == HOME or path == Path("/") or path.is_mount() or
                   path == TRASH or TRASH in path.parents for path in files):
                return error(None, "Choose ordinary files or folders outside Trash.")
            label = files[0].name if len(files) == 1 else f"{len(files)} items"
            if confirm(None, f"Move {label} to Trash?", "Move to Trash"):
                def move():
                    for path in paths:
                        Gio.File.new_for_path(path).trash(None)
                fileops.background(move, self.workspace.copied)
        elif key == "Pin":
            shortcuts = self.settings.get("shortcuts", [])
            self.save_shortcuts(list(dict.fromkeys([*shortcuts, *paths])))
        elif key == "Finder":
            for path in files:
                self.workspace.open(path)
        else:
            for path in files:
                self.application(key, path)

    def save_shortcuts(self, paths):
        try:
            control.save({**self.settings, "shortcuts": paths})
        except (GLib.Error, OSError) as exc:
            return error(None, exc)
        self.settings["shortcuts"] = paths
        GLib.idle_add(self.update)

    def update(self, *_):
        self.zoomed = None
        self.dock_icons.clear()
        tasks = [w for w in self.windows.get_windows() if not w.is_skip_tasklist()]
        active = self.windows.get_active_window()
        self.hidden.intersection_update(w.get_xid() for w in tasks if w.is_minimized())
        self.menus(active if active in tasks else None, tasks)
        for child in self.dock_box.get_children():
            child.destroy()
        groups = {"PureX" + key: [] for key in ("TextEdit", "Terminal", "Explorer", "Mail")}
        extra = []
        for key in self.settings.get("pinned", []):
            if key in CLIENTS and "PureX" + key not in groups:
                groups["PureX" + key] = []
                extra.append(key)
        others = []
        for window in tasks:
            name = window.get_class_group_name()
            if name in groups:
                groups[name].append(window)
            elif window.get_pid() == os.getpid() and window.get_xid() not in self.finders:
                continue
            elif window.get_xid() not in self.finders or window.is_minimized():
                others.append(window)
        available = self.height - 70 if self.vertical else self.width - 48
        if self.settings.get("magnify"):
            available -= self.size * 2
        shortcuts = self.settings.get("shortcuts", [])
        count = 10 + len(others) + len(extra) + len(shortcuts)
        size = min(self.size, max(16, available // count - 8))

        def toggle_pin(key):
            pins = [k for k in extra if k != key]
            if key not in extra:
                pins.append(key)
            try:
                control.save({**self.settings, "pinned": pins})
            except (GLib.Error, OSError) as exc:
                return error(None, exc)
            self.settings["pinned"] = pins
            self.update()

        def dock_menu(widget, event, key):
            if event.button != 3:
                return False
            actions = [("Open", lambda: self.application(key))]
            if key not in ("Mail", "Explorer", "Terminal", "TextEdit"):
                title = "Remove from Dock" if key in extra else "Keep in Dock"
                actions.append((title, lambda: toggle_pin(key)))
            group = [w for w in tasks if w.get_class_group_name() == "PureX" + key]
            for window in group:
                actions.append((window.get_name(), lambda w=window: activate(w)))
            if group:
                actions.append(("Hide", lambda: self.group_action("hide", group[0])))
                actions.append(("Quit", lambda: self.group_action("quit", group[0])))
            return menu_at(event, actions)

        def drop_target(widget, target):
            widget.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
            widget.drag_dest_add_uri_targets()
            widget.connect("drag-data-received", self.dock_drop, target)

        def add(image, label, action, running=False, key=None):
            button = Gtk.Button()
            button.set_tooltip_text(label)
            button.connect("clicked", lambda *_: action())
            if key in CLIENTS:
                button.connect("button-press-event", dock_menu, key)
                if CLIENTS[key].types or key == "iMovie":
                    drop_target(button, key)
            elif key in ("Trash", "Finder"):
                drop_target(button, key)
            button.set_valign(Gtk.Align.END)
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if self.vertical else Gtk.Orientation.VERTICAL)
            picture = icon(image, size) if isinstance(image, str) else image.scale_simple(size, size, 2)
            widget = Gtk.Image.new_from_pixbuf(picture)
            self.dock_icons.append((button, widget, image, size))
            box.add(widget)
            indicator = Gtk.Label()
            symbol = {"left": "▶", "right": "◀", "bottom": "▲"}[self.edge]
            indicator.set_markup('<span size="6000">' + (symbol if running else " ") + '</span>')
            box.add(indicator)
            if self.edge == "left":
                box.reorder_child(indicator, 0)
            button.add(box)
            self.dock_box.add(button)
            return button

        def finder_click():
            finder = self.last_finder()
            if finder:
                finder.present_with_time(event_time())
            else:
                self.browse()

        def browse_web():
            if os.environ.get("PUREX_BROWSER"):
                self.run(os.environ["PUREX_BROWSER"])
            else:
                self.application("Explorer")

        def pinned(key, launch):
            group = groups["PureX" + key]
            def select():
                if not group or Gtk.get_current_event_state()[1] & Gdk.ModifierType.SHIFT_MASK:
                    launch()
                elif active in group:
                    activate(group[(group.index(active) + 1) % len(group)])
                else:
                    activate(group[-1])
            add(CLIENTS[key].icon, CLIENTS[key].title, select, bool(group), key)

        add("finder", "Finder", finder_click, bool(self.finders), "Finder")
        pinned("Mail", lambda: self.application("Mail"))
        add("apps", "Applications", lambda: self.navigate(APPS))
        pinned("Explorer", browse_web)
        add("sherlock", "Find Files", lambda: control.search(self, files=True))
        pinned("TextEdit", self.editor)
        pinned("Terminal", self.terminal)
        add("prefs", "System Preferences", self.preferences)
        for key in extra:
            pinned(key, lambda name=key: self.application(name))
        separator = Gtk.EventBox()
        separator.set_tooltip_text("Drop a file or folder here to keep it in the Dock")
        separator.add(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL if self.vertical else Gtk.Orientation.VERTICAL))
        separator.set_size_request(-1 if self.vertical else 7, 7 if self.vertical else -1)
        drop_target(separator, "Pin")
        self.dock_box.add(separator)

        def shortcut_menu(widget, event, path):
            if event.button == 3:
                def remove():
                    self.save_shortcuts([item for item in shortcuts if item != str(path)])
                return menu_at(event, [("Reveal in Finder", lambda: self.browse(path.parent).reveal(path)),
                                       ("Remove from Dock", remove)])
            return False

        for saved in shortcuts:
            path = Path(saved)
            widget = add("folder" if path.is_dir() else "file", path.name,
                         lambda value=saved: self.places.open(value))
            widget.connect("button-press-event", shortcut_menu, path)
        for window in others:
            image = "finder" if window.get_xid() in self.finders else window.get_icon() or "file"
            name = window.get_class_group_name() or ""
            key = name[5:] if name.startswith("PureX") else None
            add(image, window.get_name(), lambda win=window: activate(win), True, key)
        add("home", "Home", lambda: self.navigate(HOME))
        add("trash", "Trash", lambda: self.navigate(TRASH), key="Trash")
        self.dock.show_all()
        self.dock.resize(1, 1)
        thickness = self.dock.get_preferred_width()[1] if self.vertical else self.dock.get_preferred_height()[1]
        reserve(self.dock, **{self.edge: 2 if self.settings.get("autohide") else thickness})
        self.position_dock(self.dock, self.dock.get_allocation())


def main():
    GLib.set_prgname("purex")
    GLib.set_application_name("PureX")
    screen = Gdk.Screen.get_default()
    if not screen:
        sys.exit("PureX needs an X11 display.")
    if "PUREX_RUNTIME" not in os.environ:
        sys.exit("Start a desktop session with ./purex")
    Gtk.Settings.get_default().set_property("gtk-theme-name", "Adwaita")
    css = Gtk.CssProvider()
    css.load_from_path(str(Path(__file__).with_name("style.css")))
    Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    desktop = Desktop()
    (Path(os.environ["PUREX_RUNTIME"]) / "ready").touch()

    def stop(*_):
        for window in Gtk.Window.list_toplevels():
            if isinstance(window, Gtk.Dialog):
                window.response(Gtk.ResponseType.CANCEL)
        Gtk.main_quit()
        return False

    watch = GLibUnix.signal_add if GLibUnix else GLib.unix_signal_add
    watch(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
    watch(GLib.PRIORITY_DEFAULT, signal.SIGINT, stop)
    Gtk.main()


if __name__ == "__main__":
    main()
