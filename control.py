"""Application search, preferences, and the clock's calendar and message history."""
import json
import fileops
import os
import threading
from art import icon
from pathlib import Path
import subprocess
from gi.repository import Gdk, Gio, GLib, Gtk
from alerts import error
from catalog import APPS

CONFIG = Path(GLib.get_user_config_dir()) / "purex/preferences.json"


def read_settings():
    try:
        data = json.loads(CONFIG.read_text())
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def save(settings):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    GLib.file_set_contents(str(CONFIG), json.dumps(settings, indent=2).encode())


def apply_input(settings):
    commands = []
    if settings.get("blank"):
        commands.append(["xset", "s", str(settings["blank"] * 60)])
    if settings.get("manage_input"):
        commands.append(["xset", "r", "rate", str(settings.get("delay", 500)), str(settings.get("rate", 30))])
        commands.append(["xset", "m", str(settings.get("acceleration", 2)), "4"])
    for command in commands:
        try:
            subprocess.run(command, check=True, timeout=2)
        except (OSError, subprocess.SubprocessError) as exc:
            error(None, exc)
            break


def login_selection(parent, selection):
    dialog = Gtk.Dialog(title="Login Items", transient_for=parent)
    dialog.set_default_size(360, 390)
    box = dialog.get_content_area()
    box.set_spacing(8)
    box.set_border_width(12)
    box.add(Gtk.Label(label="Open these applications when you log into PureX.", xalign=0))
    scroller = Gtk.ScrolledWindow()
    box.pack_start(scroller, True, True, 0)
    items = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    scroller.add(items)
    buttons = {}
    for key, app in sorted(APPS.items(), key=lambda pair: pair[1].title.casefold()):
        toggle = Gtk.CheckButton(label=app.title, active=key in selection)
        items.add(toggle)
        buttons[key] = toggle
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Done", Gtk.ResponseType.OK)
    dialog.show_all()
    if dialog.run() == Gtk.ResponseType.OK:
        selection[:] = [key for key, widget in buttons.items() if widget.get_active()]
    dialog.destroy()


def preferences(desktop):
    dialog = Gtk.Dialog(title="System Preferences")
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Apply", Gtk.ResponseType.OK)
    dialog.set_default_size(560, 360)
    dialog.set_default_response(Gtk.ResponseType.OK)
    toolbar = Gtk.Box(homogeneous=True, spacing=3, border_width=6)
    toolbar.set_name("toolbar")
    content = dialog.get_content_area()
    content.pack_start(toolbar, False, False, 0)
    stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
    content.pack_start(stack, True, True, 0)
    fields = {}

    def page(title, image):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=16)
        stack.add_named(box, title)
        button = Gtk.Button(label=title, always_show_image=True, image_position=Gtk.PositionType.TOP)
        button.set_image(Gtk.Image.new_from_pixbuf(icon(image, 40)))
        button.get_style_context().add_class("place")
        def select(*_):
            stack.set_visible_child_name(title)
            for child in toolbar.get_children():
                child.get_style_context().remove_class("current")
            button.get_style_context().add_class("current")
        button.connect("clicked", select)
        toolbar.add(button)
        return box

    def check(box, name, text, default=False):
        widget = Gtk.CheckButton(label=text)
        widget.set_active(bool(desktop.settings.get(name, default)))
        fields[name] = widget.get_active
        box.add(widget)

    def slider(box, name, text, minimum, maximum, default):
        row = Gtk.Box(spacing=12)
        row.add(Gtk.Label(label=text, xalign=0, width_chars=20))
        widget = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimum, maximum, 1)
        widget.set_value(desktop.settings.get(name, default))
        fields[name] = lambda: int(widget.get_value())
        row.pack_start(widget, True, True, 0)
        box.add(row)

    appearance = page("Appearance", "desktop")
    check(appearance, "graphite", "Graphite desktop picture")
    check(appearance, "small", "Small Dock icons")
    check(appearance, "clock24", "Use a 24-hour clock")
    check(appearance, "seconds", "Show seconds")
    check(appearance, "list", "Open Finder windows in list view")
    check(appearance, "magnify", "Magnify Dock icons on hover")
    inputs = page("Keyboard & Mouse", "keys")
    check(inputs, "manage_input", "Apply input settings to this X display")
    slider(inputs, "delay", "Repeat delay (ms)", 150, 1000, 500)
    slider(inputs, "rate", "Keys per second", 5, 60, 30)
    slider(inputs, "acceleration", "Pointer acceleration", 1, 6, 2)
    energy = page("Energy Saver", "energy")
    slider(energy, "idle_lock", "Lock after (minutes)", 0, 60, 0)
    slider(energy, "blank", "Blank after (minutes)", 0, 60, 0)
    energy.add(Gtk.Label(label="Zero disables automatic locking or leaves the display timer unchanged.\n"
                         "Locking requires i3lock or a running MATE Screensaver.\n"
                         "Sleep, restart and shutdown are in the droplet menu.",
                         xalign=0, wrap=True))
    startup = page("Login", "home")
    check(startup, "finder", "Open Finder at login", True)
    check(startup, "restore", "Reopen Finder folders from the last logout")
    check(startup, "autostart", "Start XDG login items in a full session", True)
    selected_apps = list(desktop.settings.get("login_apps", []))
    fields["login_apps"] = lambda: selected_apps
    manage = Gtk.Button(label="Choose Login Applications…")
    manage.connect("clicked", lambda *_: login_selection(dialog, selected_apps))
    startup.add(manage)
    startup.add(Gtk.Label(label="Login items in ~/.config/autostart run at the next login.\n"
                          "Nested previews skip login items.", xalign=0))
    desktop_page = page("Desktop", "desktop")
    check(desktop_page, "custom_picture", "Use a picture from a file")
    picture = Gtk.FileChooserButton(title="Choose Desktop Picture", action=Gtk.FileChooserAction.OPEN)
    if desktop.settings.get("picture"):
        picture.set_filename(desktop.settings["picture"])
    fields["picture"] = picture.get_filename
    desktop_page.add(picture)
    dock_row = Gtk.Box(spacing=10)
    dock_row.add(Gtk.Label(label="Dock position"))
    position = Gtk.ComboBoxText()
    for edge in ("bottom", "left", "right"):
        position.append(edge, edge.title())
    position.set_active_id(desktop.settings.get("dock_edge", "bottom"))
    fields["dock_edge"] = position.get_active_id
    dock_row.add(position)
    desktop_page.add(dock_row)
    check(desktop_page, "autohide", "Automatically hide and show the Dock")
    check(desktop_page, "hide_extensions", "Hide file extensions in Finder")
    check(desktop_page, "hide_drives", "Hide mounted disks on the desktop")
    dialog.show_all()
    toolbar.get_children()[0].clicked()
    if dialog.run() == Gtk.ResponseType.OK:
        settings = dict(desktop.settings)
        settings.update({name: read() for name, read in fields.items()})
        try:
            save(settings)
            desktop.settings = settings
            desktop.layout()
            for window in list(desktop.finders.values()):
                window.refresh()
            desktop.tick()
            apply_input(settings)
        except (GLib.Error, OSError) as exc:
            error(dialog, exc)
    dialog.destroy()


def calendar(history):
    dialog = Gtk.Dialog(title="Calendar & Notifications")
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    row = Gtk.Box(spacing=16, border_width=14)
    row.add(Gtk.Calendar())
    scroll = Gtk.ScrolledWindow()
    scroll.set_size_request(330, 280)
    messages = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    if not history:
        messages.add(Gtk.Label(label="No recent notifications"))
    for app, summary, body in history:
        title = Gtk.Label(xalign=0, wrap=True, max_width_chars=34)
        title.set_markup("<b>" + GLib.markup_escape_text(summary) + "</b>")
        messages.add(title)
        messages.add(Gtk.Label(label=app + "\n" + body, xalign=0, wrap=True, max_width_chars=34))
        messages.add(Gtk.Separator())
    scroll.add(messages)
    row.add(scroll)
    dialog.get_content_area().add(row)
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def search(desktop, files=False):
    dialog = Gtk.Dialog(title="Find Files" if files else "Find Applications")
    dialog.set_default_size(480, 390)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Open", Gtk.ResponseType.OK)
    box = dialog.get_content_area()
    box.set_border_width(10)
    box.set_spacing(8)
    row = Gtk.Box(spacing=8)
    row.add(Gtk.Image.new_from_pixbuf(icon("sherlock", 40)))
    entry = Gtk.SearchEntry(placeholder_text="File name in Home" if files else "Search applications")
    row.pack_start(entry, True, True, 0)
    box.add(row)
    scroll = Gtk.ScrolledWindow()
    box.pack_start(scroll, True, True, 0)
    model = Gtk.ListStore(str, object)
    view = Gtk.TreeView(model=model, headers_visible=False)
    view.append_column(Gtk.TreeViewColumn("Name", Gtk.CellRendererText(), text=0))
    scroll.add(view)
    choices = [(app.get_display_name(), app) for app in ([] if files else Gio.AppInfo.get_all())
               if app.should_show() and not (app.get_id() or "").startswith("purex-")]
    choices.extend([("Finder", desktop.browse), ("System Preferences", desktop.preferences),
                    ("Terminal", desktop.terminal), ("TextEdit", desktop.editor)])
    choices.append(("Sherlock", lambda: search(desktop, files=True)))
    for key, app in APPS.items():
        if key not in ("TextEdit", "Terminal"):
            choices.append((app.title, lambda name=key: desktop.application(name)))
    choices.sort(key=lambda item: item[0].casefold())

    stop = threading.Event()
    status = Gtk.Label(xalign=0)
    if files:
        options = Gtk.Box(spacing=5)
        root_picker = Gtk.FileChooserButton(title="Search Folder", action=Gtk.FileChooserAction.SELECT_FOLDER)
        root_picker.set_filename(str(Path.home()))
        options.pack_start(root_picker, True, True, 0)
        mode = Gtk.ComboBoxText()
        for kind in ("Name", "Contents", "Folders", "Extension", "Comments"):
            mode.append_text(kind)
        mode.set_active(0)
        options.add(mode)
        hidden = Gtk.CheckButton(label="Include hidden")
        options.add(hidden)
        box.pack_start(options, False, False, 0)
        box.reorder_child(options, 1)
        box.add(status)
        dialog.add_button("Search Web", Gtk.ResponseType.YES)
        dialog.add_button("Reveal", Gtk.ResponseType.APPLY)

    def start_search(query, cancelled):
        if cancelled.is_set():
            return False
        base = Path(root_picker.get_filename() or Path.home())
        kind = mode.get_active_text()
        include_hidden = hidden.get_active()

        def deliver(matches):
            if cancelled.is_set():
                return
            for path in matches:
                model.append((str(path.relative_to(base)), path))
            if matches:
                view.set_cursor(0)
            status.set_text(f"{len(matches)} results" if len(matches) < 2000 else "First 2000 results")

        def matches_query(path):
            if kind == "Comments":
                return query in fileops.comment(path).casefold()
            if kind == "Extension":
                return path.suffix.casefold() == "." + query.lstrip(".")
            if kind != "Contents":
                return query in path.name.casefold()
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 8_000_000:
                    return False
                with path.open("rb") as stream:
                    content = stream.read(8_000_000)
                return b"\0" not in content and query in content.decode("utf-8", "replace").casefold()
            except OSError:
                return False

        def walk():
            matches = []
            for root, folders, names in os.walk(base):
                if cancelled.is_set():
                    return
                if not include_hidden:
                    folders[:] = [name for name in folders if not name.startswith(".")]
                    names = [name for name in names if not name.startswith(".")]
                candidates = folders if kind == "Folders" else names
                if kind in ("Name", "Comments"):
                    candidates = folders + names
                for name in candidates:
                    if cancelled.is_set():
                        return
                    path = Path(root) / name
                    if matches_query(path):
                        matches.append(path)
                        if len(matches) == 2000:
                            GLib.idle_add(deliver, matches)
                            return
            GLib.idle_add(deliver, matches)

        if not cancelled.is_set():
            threading.Thread(target=walk, daemon=True).start()
        return False

    def filter_apps(*_):
        nonlocal stop
        model.clear()
        query = entry.get_text().casefold()
        if files:
            stop.set()
            stop = threading.Event()
            entry.set_placeholder_text("Search " + mode.get_active_text().lower())
            status.set_text("Searching…" if query else "Enter a search term.")
            if query:
                GLib.timeout_add(240, start_search, query, stop)
            return
        for name, action in choices:
            if query in name.casefold():
                model.append((name, action))
        if len(model):
            view.set_cursor(0)

    def key(widget, event):
        if event.keyval == Gdk.KEY_Down:
            view.grab_focus()
            return True
        return False

    if files:
        root_picker.connect("file-set", filter_apps)
        mode.connect("changed", filter_apps)
        hidden.connect("toggled", filter_apps)
    entry.connect("stop-search", lambda *_: dialog.response(Gtk.ResponseType.CANCEL))
    entry.connect("changed", filter_apps)
    entry.connect("activate", lambda *_: dialog.response(Gtk.ResponseType.OK))
    entry.connect("key-press-event", key)
    view.connect("row-activated", lambda *_: dialog.response(Gtk.ResponseType.OK))
    filter_apps()
    dialog.show_all()
    entry.grab_focus()
    response = dialog.run()
    stop.set()
    _, selected = view.get_selection().get_selected()
    action = model[selected][1] if selected else None
    query = entry.get_text().strip()
    dialog.destroy()
    if response == Gtk.ResponseType.YES and query:
        from urllib.parse import quote_plus
        desktop.application("Explorer", "https://duckduckgo.com/?q=" + quote_plus(query))
    elif response == Gtk.ResponseType.APPLY and action:
        desktop.browse(action.parent).reveal(action)
    elif response == Gtk.ResponseType.OK and action:
        if files:
            if action.is_dir():
                desktop.browse(action)
            else:
                desktop.open_file(action)
            return
        if callable(action):
            action()
        else:
            try:
                action.launch([], Gdk.Display.get_default().get_app_launch_context())
            except GLib.Error as exc:
                error(None, exc)
