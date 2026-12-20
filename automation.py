"""A small AppleScript-style interpreter and a private Secret Service collection of entries."""
from pathlib import Path

import gi
from gi.repository import GLib, Gtk

from alerts import alert, error
from scripting import interpret
from client import AppWindow, append, scroll


class Script(AppWindow):
    def __init__(self, key, args):
        super().__init__(key)
        self.path = None
        self.tool("Open…", self.open)
        if key == "ScriptEditor":
            self.tool("Save…", self.save)
            self.tool("Compile", self.compile_script)
        self.tool("Run", self.execute)
        self.file_menu(("Open…", "<Control>o", self.open), ("Run", "<Control>r", self.execute))
        self.editor = Gtk.TextView(monospace=True, left_margin=8, top_margin=8,
                                   editable=key == "ScriptEditor")
        self.buffer = self.editor.get_buffer()
        self.buffer.set_text('set greeting to "Hello"\ndisplay dialog greeting & " from PureX!"')
        self.buffer.set_modified(False)
        split = append(self.body, Gtk.Paned(orientation=Gtk.Orientation.VERTICAL))
        split.pack1(scroll(self.editor), True, False)
        self.result = Gtk.TextView(editable=False, left_margin=8, top_margin=8)
        split.pack2(scroll(self.result), False, False)
        split.set_position(240)
        self.status.set_text("PureX scripting subset   •   Plain text")
        if args:
            self.open(Path(args[0]))
        self.connect("delete-event", lambda *_: not self.discard())

    def discard(self):
        return not self.buffer.get_modified() or alert(
            self, "Discard unsaved changes?", "warning", [("Cancel", 0), ("Discard", 1)], 0) == 1

    def open(self, path=None):
        path = path or self.choose_file()
        if path and self.discard():
            try:
                self.buffer.set_text(path.read_text())
                self.buffer.set_modified(False)
                self.path = path
                self.status.set_text(str(path))
            except (OSError, ValueError) as exc:
                error(self, exc)

    def text(self):
        return self.buffer.get_text(*self.buffer.get_bounds(), True)

    def save(self):
        path = self.choose_file("Save", self.path.name if self.path else "Untitled.applescript")
        if path:
            try:
                path.write_text(self.text())
                self.path = path
                self.status.set_text(str(path))
                self.buffer.set_modified(False)
            except OSError as exc:
                error(self, exc)

    def compile_script(self):
        try:
            actions = interpret(self.text())
        except ValueError as exc:
            self.result.get_buffer().set_text(str(exc))
            return []
        self.result.get_buffer().set_text("Compiled successfully.")
        return actions

    def execute(self):
        lines = []

        def perform(verb, value):
            if verb == "prompt":
                dialog = Gtk.Dialog(title="Script", transient_for=self)
                dialog.get_content_area().add(Gtk.Label(label=value[0], margin=10))
                entry = Gtk.Entry(text=value[1], activates_default=True, margin=10)
                dialog.get_content_area().add(entry)
                dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
                dialog.add_button("OK", Gtk.ResponseType.OK)
                dialog.set_default_response(Gtk.ResponseType.OK)
                dialog.show_all()
                response = dialog.run()
                answer = entry.get_text()
                dialog.destroy()
                if response != Gtk.ResponseType.OK:
                    return False
                return {"text returned": answer, "button returned": "OK"}
            if verb.startswith("display"):
                return alert(self, value, "edit", [("Cancel", 0), ("OK", 1)], 1) == 1
            if verb == "folder" or (verb == "activate" and value == "Finder"):
                from integration import open_folders
                folders = {"desktop": GLib.UserDirectory.DIRECTORY_DESKTOP,
                           "documents folder": GLib.UserDirectory.DIRECTORY_DOCUMENTS}
                path = GLib.get_user_special_dir(folders[value]) if value in folders else None
                open_folders([str(path or Path.home())])
            elif verb == "document":
                self.launch("TextEdit", "--new-document", value)
            elif verb == "location":
                self.launch("Explorer", value)
            elif verb == "activate":
                self.launch(value)
            elif verb == "beep":
                self.get_display().beep()
            else:
                lines.append(value)

        try:
            interpret(self.text(), perform)
        except (ValueError, OSError, GLib.Error) as exc:
            lines.append(str(exc))
        self.result.get_buffer().set_text("\n".join(lines) or "Done")


class Keychain(AppWindow):
    def __init__(self):
        super().__init__("KeychainAccess")
        gi.require_version("Secret", "1")
        from gi.repository import Secret
        self.secret = Secret
        self.schema = Secret.Schema.new("org.purex.Keychain", Secret.SchemaFlags.NONE,
                                        {"name": Secret.SchemaAttributeType.STRING})
        self.set_default_size(400, 205)
        self.tool("Save", lambda: self.perform_item("save"))
        self.tool("Load", lambda: self.perform_item("load"))
        self.tool("Remove", lambda: self.perform_item("remove"))
        self.tool("Clear", self.clear)
        self.file_menu()
        self.name = Gtk.Entry(placeholder_text="PureX item name", margin=8)
        self.value = Gtk.Entry(placeholder_text="Password", visibility=False, margin=8)
        self.body.add(self.name)
        self.body.add(self.value)
        show = Gtk.CheckButton(label="Show password", margin_start=8)
        show.connect("toggled", lambda widget: self.value.set_visibility(widget.get_active()))
        self.body.add(show)
        self.status.set_text("Uses the default Secret Service keyring")

    def clear(self):
        self.name.set_text("")
        self.value.set_text("")

    def perform_item(self, verb):
        name = self.name.get_text().strip()
        if not name:
            error(self, "Enter an item name.")
            return
        if verb != "load":
            question = "Remove" if verb == "remove" else "Save or replace"
            if alert(self, f"{question} {name}?", "keys", [("Cancel", 0), (question, 1)], 0) != 1:
                return
        attributes = {"name": name}
        value = self.value.get_text()

        def job():
            if verb == "save":
                return self.secret.password_store_sync(self.schema, attributes, None, name, value, None)
            if verb == "remove":
                return self.secret.password_clear_sync(self.schema, attributes, None)
            return self.secret.password_lookup_sync(self.schema, attributes, None)

        def finish(result):
            if self.name.get_text().strip() != name:
                return
            self.value.set_text(result if verb == "load" and result else "")
            self.status.set_text("Item not found" if result is None or result is False else "Done")

        self.work(job, finish)
