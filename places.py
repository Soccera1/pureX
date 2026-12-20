"""Persistent Finder favorites and recently used items."""
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import sqlite3

from gi.repository import Gtk

from alerts import error
from catalog import APPS
from client import database


@dataclass
class Submenu:
    build: Callable


class Places:
    def __init__(self, desktop):
        self.desktop = desktop
        self.db = database("finder")
        self.db.execute("CREATE TABLE IF NOT EXISTS items(kind TEXT, value TEXT, UNIQUE(kind,value))")

    def add(self, kind, value):
        try:
            self.db.execute("INSERT OR REPLACE INTO items VALUES (?,?)", (kind, str(value)))
            if kind != "favorite":
                self.db.execute("DELETE FROM items WHERE kind=? AND rowid NOT IN "
                                "(SELECT rowid FROM items WHERE kind=? ORDER BY rowid DESC LIMIT 10)",
                                (kind, kind))
        except sqlite3.Error as exc:
            if kind == "favorite":
                error(None, exc)

    def clear(self):
        self.db.execute("DELETE FROM items WHERE kind!='favorite'")

    def items(self, kind):
        return [value for value, in self.db.execute(
            "SELECT value FROM items WHERE kind=? ORDER BY rowid DESC", (kind,))]

    def remove(self, value):
        self.db.execute("DELETE FROM items WHERE kind='favorite' AND value=?", (value,))

    def open(self, value):
        path = Path(value)
        if path.is_dir():
            self.desktop.navigate(path)
        elif path.is_file():
            self.desktop.open_file(path)
        else:
            error(None, "This item is no longer available.\n" + value)

    def recent(self):
        actions = []
        for kind in ("app", "file", "folder"):
            entries = []
            for value in self.items(kind):
                if kind == "app" and value in APPS:
                    entries.append((APPS[value].title, lambda key=value: self.desktop.application(key)))
                elif kind != "app":
                    entries.append((Path(value).name or "/", lambda path=value: self.open(path)))
            if entries:
                actions.extend(entries)
                actions.append(None)
        actions.append(("Clear Menu", self.clear))
        return actions

    def favorites(self):
        entries = self.items("favorite")
        actions = [(Path(value).name or "/", lambda path=value: self.open(path)) for value in entries]
        if entries:
            def removals():
                return [(value, lambda path=value: self.remove(path)) for value in entries]
            actions.extend([None, ("Remove Favorite", Submenu(removals))])
        return actions


def populate(menu, actions):
    for child in menu.get_children():
        child.destroy()
    for action in actions:
        if action is None:
            menu.append(Gtk.SeparatorMenuItem())
            continue
        text, callback = action
        child = Gtk.MenuItem(label=text)
        if isinstance(callback, Submenu):
            submenu = Gtk.Menu()
            submenu.connect("show", lambda target, build=callback.build: populate(target, build()))
            child.set_submenu(submenu)
        else:
            child.connect("activate", lambda _, call=callback: call())
        menu.append(child)
    if not actions:
        menu.append(Gtk.MenuItem(label="No items", sensitive=False))
    for child in menu.get_children():
        child.show_all()
