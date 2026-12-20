"""Reusable Aqua windows and controls for the app suite."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading

from gi.repository import Gio, GLib, Gtk, Pango

from alerts import error
from art import icon
from catalog import APPS


def data_dir():
    path = Path(GLib.get_user_data_dir()) / "purex"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def database(name):
    db = sqlite3.connect(data_dir() / (name + ".sqlite"), isolation_level=None)
    db.execute("PRAGMA busy_timeout=3000")
    return db


def button(title, action):
    widget = Gtk.Button(label=title)
    widget.connect("clicked", lambda *_: action())
    return widget


def scroll(child):
    pane = Gtk.ScrolledWindow()
    pane.add(child)
    return pane


def column(**kwargs):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, **kwargs)


def append(box, child):
    box.pack_start(child, True, True, 0)
    return child


def table(*titles):
    model = Gtk.ListStore(*([str] * len(titles)), object)
    view = Gtk.TreeView(model=model, enable_search=True, search_column=0)
    for index, title in enumerate(titles):
        field = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
        header = Gtk.TreeViewColumn(title, field, text=index)
        header.set_resizable(True)
        header.set_expand(True)
        header.set_min_width(55)
        header.set_sort_column_id(index)
        view.append_column(header)
    return view, model


def selected(view):
    model, row = view.get_selection().get_selected()
    if row:
        return model[row][model.get_n_columns() - 1]


class Client(Gtk.Window):
    def __init__(self, name, image):
        super().__init__(title=name)
        self.set_default_size(680, 420)
        self.set_icon(icon(image, 48))
        self.connect("destroy", lambda *_: Gtk.main_quit())
        self.accels = Gtk.AccelGroup()
        self.add_accel_group(self.accels)
        self.commands = Gio.SimpleActionGroup()
        self.menu_model = Gio.Menu()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.bus.export_action_group("/Actions", self.commands)
        self.bus.export_menu_model("/Menu", self.menu_model)
        Gio.bus_own_name_on_connection(self.bus, f"org.purex.Application.p{os.getpid()}",
                                       Gio.BusNameOwnerFlags.NONE)

    def menu(self, title, items):
        submenu = Gio.Menu()
        for name, shortcut, action in items:
            key = "cmd" + str(len(self.commands.list_actions()))
            command = Gio.SimpleAction.new(key, None)
            command.connect("activate", lambda *_, callback=action: callback())
            self.commands.add_action(command)
            item = Gio.MenuItem.new(name, "client." + key)
            if shortcut:
                item.set_attribute_value("accel", GLib.Variant("s", shortcut))
                symbol, modifiers = Gtk.accelerator_parse(shortcut)
                self.accels.connect(symbol, modifiers, Gtk.AccelFlags.VISIBLE,
                                    lambda *_, callback=action: self.perform(callback))
            submenu.append_item(item)
        self.menu_model.append_submenu(title, submenu)

    @staticmethod
    def perform(callback):
        callback()
        return True

    def launch(self, *args):
        subprocess.Popen([sys.executable, "-B", Path(__file__).with_name("applications.py"), *args])



class AppWindow(Client):
    def __init__(self, key):
        self.key = key
        app = APPS[key]
        super().__init__(app.title, app.icon)
        self.body = column()
        self.add(self.body)
        self.tools = Gtk.Box(spacing=5, border_width=6)
        self.tools.set_name("toolbar")
        self.body.add(self.tools)
        self.status = Gtk.Label(xalign=0.5, ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.status.set_name("status")
        self.body.pack_end(self.status, False, False, 0)

    def tool(self, label, action):
        widget = button(label, action)
        self.tools.add(widget)
        return widget

    def file_menu(self, *items):
        self.menu("File", [*items, ("Close", "<Control>w", self.close)])

    def choose_file(self, title="Open", save=None, directory=False, multiple=False):
        mode = Gtk.FileChooserAction.OPEN
        if save:
            mode = Gtk.FileChooserAction.SAVE
        elif directory:
            mode = Gtk.FileChooserAction.SELECT_FOLDER
        dialog = Gtk.FileChooserDialog(title=title, transient_for=self, action=mode)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(title, Gtk.ResponseType.OK)
        dialog.set_select_multiple(multiple)
        if save:
            dialog.set_current_name(save)
            dialog.set_do_overwrite_confirmation(True)
        paths = []
        if dialog.run() == Gtk.ResponseType.OK:
            paths = [Path(name) for name in dialog.get_filenames()]
        dialog.destroy()
        return paths if multiple else next(iter(paths), None)

    def work(self, job, done=None, description="Working…"):
        self.status.set_text(description)
        def finish(result, failure):
            if not self.get_visible():
                return
            self.status.set_text("Ready")
            if failure:
                error(self, failure)
            elif done:
                done(result)

        def worker():
            try:
                value = job()
            except Exception as exc:
                GLib.idle_add(finish, None, str(exc))
            else:
                GLib.idle_add(finish, value, None)
        threading.Thread(target=worker, daemon=True).start()
