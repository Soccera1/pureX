"""Personal applications and the shared address book."""
import csv
from datetime import datetime
from decimal import Decimal, DecimalException, localcontext
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid, parseaddr
import json
import mailservice
import richtext
import vcard
import mailbox
import mimetypes
import math
from pathlib import Path
import subprocess
from urllib.parse import parse_qs, quote, unquote, urlsplit
from zoneinfo import ZoneInfo, available_timezones

from gi.repository import Gdk, GLib, Gtk
from client import AppWindow, append, button, database, scroll, selected, table
from alerts import error
from finder import confirm


class Calculator(AppWindow):
    def __init__(self):
        super().__init__("Calculator")
        self.set_default_size(265, 315)
        self.set_resizable(False)
        self.display = Gtk.Label(xalign=1)
        self.display.set_name("digits")
        self.tools.pack_start(self.display, True, True, 0)
        keys = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, row_spacing=5,
                        column_spacing=5, border_width=10)
        append(self.body, keys)
        for index, key in enumerate("MC MR M+ M− AC ± % ÷ 7 8 9 × 4 5 6 − 1 2 3 +".split()):
            keys.attach(button(key, lambda k=key: self.press(k)), index % 4, index // 4, 1, 1)
        keys.attach(button("0", lambda: self.press("0")), 0, 6, 2, 1)
        keys.attach(button(".", lambda: self.press(".")), 2, 6, 1, 1)
        equals = button("=", lambda: self.press("="))
        equals.get_style_context().add_class("chosen")
        keys.attach(equals, 3, 6, 1, 1)
        self.memory = Decimal(0)
        self.press("AC")
        self.connect("key-press-event", self.keypress)
        self.file_menu()
        self.menu("Edit", [("Copy", "<Control>c", self.copy)])

    def copy(self):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.display.get_text(), -1)

    def keypress(self, widget, event):
        key = {"Return": "=", "KP_Enter": "=", "Escape": "AC", "BackSpace": "Delete",
               "KP_Add": "+", "KP_Subtract": "−", "KP_Divide": "÷", "KP_Multiply": "×",
               "KP_Decimal": "."}.get(Gdk.keyval_name(event.keyval), event.string)
        key = {"*": "×", "/": "÷", "-": "−"}.get(key, key)
        if key and (key in "1234567890.+−×÷=%" or key in ("AC", "Delete")):
            self.press(key)
            return True
        return False

    def press(self, key):
        if key == "AC":
            self.op = ""
            self.total = Decimal(0)
            self.fresh = True
            self.value = "0"
        elif key in "0123456789.":
            if self.fresh:
                self.value = "0"
            self.fresh = False
            if len(self.value) < 15 and not (key == "." and "." in self.value):
                self.value = ("" if self.value == "0" and key != "." else self.value) + key
        elif key == "Delete":
            self.value = self.value[:-1] if len(self.value.lstrip("-")) > 1 else "0"
        else:
            number = Decimal(self.value)
            try:
                with localcontext() as context:
                    context.prec = 14
                    if key == "±":
                        number = -number
                    elif key == "%":
                        number = number / 100 * (self.total if self.op in ("+", "−") else 1)
                    elif key == "MC":
                        self.memory = Decimal(0)
                    elif key == "MR":
                        number = self.memory
                    elif key in ("M+", "M−"):
                        self.memory += number if key == "M+" else -number
                    else:
                        if self.op and not self.fresh:
                            number = {"+": self.total.__add__, "−": self.total.__sub__,
                                      "×": self.total.__mul__, "÷": self.total.__truediv__}[self.op](number)
                        self.total = number
                        self.op = "" if key == "=" else key
                self.value = str(number)
                self.fresh = key not in ("±", "%", "MR")
            except DecimalException:
                self.press("AC")
                self.display.set_text("Error")
                return
        self.status.set_text(("Memory   " if self.memory else "") + self.op)
        self.display.set_text(self.value)


class Clock(AppWindow):
    def __init__(self):
        super().__init__("Clock")
        self.set_default_size(310, 358)
        self.zone = Gtk.ComboBoxText()
        self.zone.append_text("Local time")
        for zone in sorted(available_timezones()):
            self.zone.append_text(zone)
        self.zone.set_active(0)
        append(self.tools, self.zone)
        self.face = Gtk.DrawingArea()
        self.face.connect("draw", self.draw)
        append(self.body, self.face)
        self.tool("Float", self.toggle)
        self.floating = False
        self.file_menu()
        self.tick()
        GLib.timeout_add(500, self.tick)

    def toggle(self):
        self.floating = not self.floating
        self.set_keep_above(self.floating)

    def tick(self):
        zone = ZoneInfo(self.zone.get_active_text()) if self.zone.get_active() else None
        self.now = datetime.now(zone)
        self.status.set_text(self.now.strftime("%a %d %b %Y     %H:%M:%S"))
        self.face.queue_draw()
        return True

    def draw(self, widget, c):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        c.translate(w / 2, h / 2)
        radius = max(1, min(w, h) / 2 - 12)
        c.scale(radius, radius)
        c.arc(0, 0, 1, 0, math.tau)
        c.set_source_rgb(1, 1, 1)
        c.fill_preserve()
        c.set_line_width(.05)
        c.set_source_rgb(.15, .27, .45)
        c.stroke()
        for mark in range(60):
            c.rotate(math.tau / 60)
            c.set_line_width(.025 if mark % 5 == 0 else .008)
            c.move_to(0, -.91)
            c.line_to(0, -.81 if mark % 5 == 0 else -.86)
            c.stroke()
        for angle, length, width in [((self.now.hour + self.now.minute/60)/12, .54, .055),
                                     (self.now.minute/60, .72, .035), (self.now.second/60, .79, .015)]:
            c.save()
            c.rotate(angle * math.tau)
            if length == .79:
                c.set_source_rgb(.85, .12, .08)
            c.set_line_width(width)
            c.move_to(0, .1)
            c.line_to(0, -length)
            c.stroke()
            c.restore()


def contacts():
    db = database("contacts")
    db.execute("CREATE TABLE IF NOT EXISTS contacts(name TEXT,email TEXT,phone TEXT,address TEXT,notes TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS groups(name TEXT PRIMARY KEY COLLATE NOCASE)")
    db.execute("CREATE TABLE IF NOT EXISTS members(group_name TEXT, contact INTEGER, UNIQUE(group_name,contact))")
    return db


def group_members(db, group):
    return [email for email, in db.execute(
        "SELECT DISTINCT email FROM contacts JOIN members ON contacts.rowid=contact "
        "WHERE group_name=? AND email!='' ORDER BY email", (group,))]


class AddressBook(AppWindow):
    def __init__(self):
        super().__init__("AddressBook")
        self.db = contacts()
        self.current = None
        self.tool("New", self.new)
        self.tool("Save", self.save)
        self.tool("Delete", self.delete)
        self.tool("Write Mail", lambda: self.launch("Mail", "mailto:" + self.fields[1].get_text()))
        self.query = append(self.tools, Gtk.SearchEntry())
        self.query.connect("changed", lambda *_: self.refresh())
        split = Gtk.Paned()
        append(self.body, split)
        self.list, self.model = table("Name")
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.groups = Gtk.ComboBoxText()
        self.groups.append("", "All Contacts")
        for name, in self.db.execute("SELECT name FROM groups ORDER BY name"):
            self.groups.append(name, name)
        self.groups.set_active(0)
        self.groups.connect("changed", self.switch_group)
        sidebar.add(self.groups)
        append(sidebar, scroll(self.list))
        split.pack1(sidebar, True, False)
        split.set_position(210)
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, border_width=14)
        split.pack2(grid, True, False)
        self.fields = []
        for row, label in enumerate(("Name", "Email", "Phone", "Address", "Notes")):
            entry = Gtk.Entry(hexpand=True)
            grid.attach(Gtk.Label(label=label, xalign=1), 0, row, 1, 1)
            grid.attach(entry, 1, row, 1, 1)
            self.fields.append(entry)
        self.list.get_selection().connect("changed", self.load)
        self.file_menu(("New Contact", "<Control>n", self.new), ("Save", "<Control>s", self.save),
                       ("Import CSV…", None, self.import_csv), ("Export CSV…", None, self.export_csv),
                       ("Import vCard…", "<Control>o", self.import_card),
                       ("Export vCards…", None, self.export_cards))
        self.menu("Groups", [("New Group…", None, self.new_group),
                             ("Edit Membership…", None, self.membership),
                             ("Write to Group", None, self.write_group),
                             ("Delete Group…", None, self.delete_group)])
        self.refresh()

    def switch_group(self, *_):
        self.new()
        self.refresh()

    def new_group(self):
        entry = Gtk.Entry()
        if confirm(self, "New Group", "Create", entry):
            name = entry.get_text().strip()
            if not name or not self.db.execute("INSERT OR IGNORE INTO groups VALUES (?)", (name,)).rowcount:
                return error(self, "Choose a unique group name.")
            self.groups.append(name, name)
            self.groups.set_active_id(name)

    def delete_group(self):
        name = self.groups.get_active_id()
        if name and confirm(self, f"Delete the group “{name}”? Its contacts will be kept.", "Delete"):
            self.db.execute("DELETE FROM members WHERE group_name=?", (name,))
            self.db.execute("DELETE FROM groups WHERE name=?", (name,))
            index = self.groups.get_active()
            self.groups.set_active(0)
            self.groups.remove(index)

    def write_group(self):
        emails = group_members(self.db, self.groups.get_active_id())
        if not emails:
            return error(self, "Choose a group with email addresses.")
        self.launch("Mail", "mailto:" + quote(", ".join(emails), safe="@,"))

    def membership(self):
        if not self.current:
            return error(self, "Select a saved contact first.")
        names = list(self.db.execute("SELECT name FROM groups ORDER BY name"))
        if not names:
            return error(self, "Create a group first.")
        dialog = Gtk.Dialog(title="Group Membership", transient_for=self)
        dialog.set_default_size(300, 240)
        choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, border_width=10)
        dialog.get_content_area().add(scroll(choices))
        current = {name for name, in self.db.execute("SELECT group_name FROM members WHERE contact=?", (self.current,))}
        for name, in names:
            choices.add(Gtk.CheckButton(label=name, active=name in current))
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            self.db.execute("DELETE FROM members WHERE contact=?", (self.current,))
            self.db.executemany("INSERT INTO members VALUES (?,?)",
                                [(box.get_label(), self.current) for box in choices if box.get_active()])
            self.refresh()
        dialog.destroy()

    def import_card(self, path=None):
        path = path or self.choose_file("Import")
        if not path:
            return
        try:
            contacts = list(vcard.cards(path.read_text(encoding="utf-8-sig")))
            if not contacts:
                return error(self, "No contacts were found.")
            if confirm(self, f"Add {len(contacts)} contacts to Address Book?", "Import"):
                self.db.executemany("INSERT INTO contacts VALUES (?,?,?,?,?)", contacts)
                self.refresh()
        except (OSError, UnicodeError) as exc:
            error(self, exc)

    def export_cards(self):
        path = self.choose_file("Export", "Contacts.vcf")
        if path:
            try:
                path.write_text(vcard.encode(self.db.execute("SELECT * FROM contacts")))
            except OSError as exc:
                error(self, exc)

    def refresh(self):
        self.model.clear()
        q = "%" + self.query.get_text() + "%"
        group = self.groups.get_active_id()
        query = ("SELECT rowid,name FROM contacts WHERE (name LIKE ? OR email LIKE ? OR phone LIKE ? "
                 "OR address LIKE ? OR notes LIKE ?) AND (?='' OR rowid IN "
                 "(SELECT contact FROM members WHERE group_name=?)) ORDER BY name COLLATE NOCASE")
        for row, name in self.db.execute(query, (q, q, q, q, q, group, group)):
            self.model.append((name, row))
        self.status.set_text(f"{len(self.model)} contacts")

    def new(self):
        self.list.get_selection().unselect_all()
        self.current = None
        for field in self.fields:
            field.set_text("")
        self.fields[0].grab_focus()

    def load(self, *_):
        row = selected(self.list)
        if row:
            self.current = row
            record = self.db.execute("SELECT * FROM contacts WHERE rowid=?", (row,)).fetchone()
            if record:
                for field, value in zip(self.fields, record):
                    field.set_text(value)

    def save(self):
        fields = [entry.get_text().strip() for entry in self.fields]
        if not fields[0]:
            return error(self, "Enter a name for the contact.")
        if self.current:
            self.db.execute("UPDATE contacts SET name=?,email=?,phone=?,address=?,notes=? WHERE rowid=?",
                            (*fields, self.current))
        else:
            self.current = self.db.execute("INSERT INTO contacts VALUES (?,?,?,?,?)", fields).lastrowid
            group = self.groups.get_active_id()
            if group:
                self.db.execute("INSERT INTO members VALUES (?,?)", (group, self.current))
        self.refresh()
        self.status.set_text("Saved " + fields[0])

    def delete(self):
        if self.current and confirm(self, "Delete this contact?", "Delete"):
            self.db.execute("DELETE FROM members WHERE contact=?", (self.current,))
            self.db.execute("DELETE FROM contacts WHERE rowid=?", (self.current,))
            self.new()
            self.refresh()

    def import_csv(self):
        path = self.choose_file("Import")
        if path:
            with path.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.reader(stream):
                    if row and row[0].lower() != "name":
                        self.db.execute("INSERT INTO contacts VALUES (?,?,?,?,?)", (row + [""] * 5)[:5])
            self.refresh()

    def export_csv(self):
        path = self.choose_file("Export", "Contacts.csv")
        if path:
            with path.open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("Name", "Email", "Phone", "Address", "Notes"))
                writer.writerows(self.db.execute("SELECT * FROM contacts"))


class Stickies(AppWindow):
    colors = ["#fff3a4", "#b3ebff", "#ffccd1", "#c7fac3", "#e7d5ff"]

    def __init__(self, note=None):
        super().__init__("Stickies")
        self.db = database("notes")
        self.db.execute("CREATE TABLE IF NOT EXISTS notes(text TEXT,color INTEGER)")
        self.db.execute("CREATE TABLE IF NOT EXISTS styles(note INTEGER PRIMARY KEY, ranges TEXT)")
        if note is None:
            note = self.db.execute("SELECT max(rowid) FROM notes").fetchone()[0]
        self.note = note or self.db.execute("INSERT INTO notes VALUES ('',0)").lastrowid
        self.set_default_size(320, 250)
        self.tool("New", self.new)
        self.tool("Notes", self.pick)
        self.tool("Color", self.change_color)
        self.tool("Delete", self.delete)
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=10, right_margin=10, top_margin=10)
        append(self.body, scroll(self.view))
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.buffer = self.view.get_buffer()
        for tag, properties in richtext.STYLES.items():
            self.buffer.create_tag(tag, **properties)
        self.load()
        self.buffer.connect("changed", self.save)
        self.file_menu(("New Note", "<Control>n", self.new), ("Show Notes", "<Control>o", self.pick),
                       ("Export…", "<Control>s", self.export))
        self.menu("Format", [("Bold", "<Control>b", lambda: self.style("strong")),
                             ("Italic", "<Control>i", lambda: self.style("em")),
                             ("Underline", "<Control>u", lambda: self.style("u")),
                             ("Float on Top", None, self.float_note)])
        self.floating = False

    def style(self, tag):
        richtext.toggle(self.buffer, tag)
        self.save()

    def float_note(self):
        self.floating = not self.floating
        self.set_keep_above(self.floating)

    def export(self):
        path = self.choose_file("Export", "Note.rtf")
        if path:
            try:
                if path.suffix.lower() == ".rtf":
                    path.write_bytes(richtext.write_rtf(self.buffer))
                else:
                    path.write_text(self.buffer.get_text(*self.buffer.get_bounds(), True))
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                error(self, exc)

    def new(self):
        row = self.db.execute("INSERT INTO notes VALUES ('',0)").lastrowid
        self.launch("Stickies", str(row))

    def load(self):
        record = self.db.execute("SELECT * FROM notes WHERE rowid=?", (self.note,)).fetchone()
        if not record:
            raise ValueError("This note has been deleted.")
        text, self.color = record
        self.loading = True
        self.buffer.set_text(text)
        styles = self.db.execute("SELECT ranges FROM styles WHERE note=?", (self.note,)).fetchone()
        if styles:
            for name, start, end in json.loads(styles[0]):
                self.buffer.apply_tag_by_name(name, self.buffer.get_iter_at_offset(start),
                                              self.buffer.get_iter_at_offset(end))
        self.loading = False
        self.set_title(text.splitlines()[0][:35] if text.strip() else "Stickies")
        self.paint()
        self.status.set_text("Saved automatically")

    def save(self, *_):
        if self.loading:
            return
        text = self.buffer.get_text(*self.buffer.get_bounds(), True)
        spans = []
        start, end = self.buffer.get_bounds()
        while start.compare(end) < 0:
            limit = start.copy()
            limit.forward_to_tag_toggle(None)
            for tag in start.get_tags():
                name = tag.get_property("name")
                if name in richtext.STYLES:
                    spans.append((name, start.get_offset(), limit.get_offset()))
            start = limit
        self.db.execute("INSERT OR REPLACE INTO styles VALUES (?,?)", (self.note, json.dumps(spans)))
        self.db.execute("UPDATE notes SET text=?,color=? WHERE rowid=?", (text, self.color, self.note))
        self.set_title(text.splitlines()[0][:35] if text.strip() else "Stickies")

    def paint(self):
        self.css.load_from_data(("textview text { background: " + self.colors[self.color] + "; }").encode())

    def change_color(self):
        self.color = (self.color + 1) % len(self.colors)
        self.paint()
        self.save()

    def pick(self):
        menu = Gtk.Menu()
        for row, text in self.db.execute("SELECT rowid,text FROM notes ORDER BY rowid DESC"):
            item = Gtk.MenuItem(label=text.strip().split("\n")[0][:45] or "Untitled")
            item.connect("activate", lambda _, key=row: self.switch(key))
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(None)

    def switch(self, row):
        self.note = row
        self.load()

    def delete(self):
        if confirm(self, "Delete this note?", "Delete"):
            self.db.execute("DELETE FROM notes WHERE rowid=?", (self.note,))
            self.db.execute("DELETE FROM styles WHERE note=?", (self.note,))
            self.close()


class Mail(AppWindow):
    def __init__(self, target):
        super().__init__("Mail")
        self.set_default_size(780, 510)
        self.db = database("mail")
        self.db.execute("CREATE TABLE IF NOT EXISTS mail(folder TEXT, sender TEXT, subject TEXT, date TEXT, raw BLOB UNIQUE)")
        self.db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS folders(name TEXT PRIMARY KEY)")
        self.db.execute("CREATE TABLE IF NOT EXISTS rules(field TEXT,pattern TEXT,folder TEXT)")
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(mail)")}
        for key in ("seen", "flagged"):
            if key not in columns:
                self.db.execute(f"ALTER TABLE mail ADD COLUMN {key} INTEGER DEFAULT 0")
        self.db.execute("CREATE TABLE IF NOT EXISTS fetched(account TEXT, uid TEXT, PRIMARY KEY(account,uid))")
        self.tool("Get Mail", self.receive)
        self.tool("Compose", self.compose)
        self.tool("Reply", self.reply)
        self.tool("Forward", self.forward)
        self.tool("Delete", self.delete)
        self.tool("Import…", self.import_file)
        self.tool("Addresses", lambda: self.launch("AddressBook"))
        self.query = append(self.tools, Gtk.SearchEntry())
        self.query.connect("changed", lambda *_: self.refresh())
        row = Gtk.Paned()
        append(self.body, row)
        self.folders = Gtk.ListBox()
        self.mailboxes = ["Inbox", "Drafts", "Sent", "Trash"]
        self.mailboxes.extend(name for name, in self.db.execute("SELECT name FROM folders ORDER BY name"))
        for name in self.mailboxes:
            self.folders.add(Gtk.Label(label=name, margin=9, xalign=0))
        row.pack1(self.folders, False, False)
        row.set_position(126)
        split = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        row.pack2(split, True, False)
        split.set_position(165)
        self.list, self.model = table("From", "Subject", "Date", "Status")
        split.pack1(scroll(self.list), True, False)
        self.list.get_selection().connect("changed", self.read)
        self.list.connect("row-activated", self.edit_draft)
        self.reader = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                   left_margin=12, right_margin=12, top_margin=10)
        split.pack2(scroll(self.reader), True, False)
        self.folders.select_row(self.folders.get_row_at_index(0))
        self.folders.connect("row-selected", lambda *_: self.refresh())
        self.file_menu(("New Message", "<Control>n", self.compose), ("Import…", "<Control>o", self.import_file),
                       ("Save Message…", "<Control>s", self.export), ("Save Attachments…", None, self.attachments))
        self.menu("Mailbox", [("Account Settings…", None, lambda: mailservice.preferences(self, self.db)),
                              ("Get Mail…", "<Control>m", self.receive),
                              ("New Mailbox…", None, self.new_mailbox),
                              ("Move Message…", None, self.move_message),
                              ("Rules…", None, lambda: mailservice.rules(self)),
                              ("Mark as Unread", "<Control><Shift>u", lambda: self.mark("seen", False)),
                              ("Flag or Unflag", "<Control><Shift>f", lambda: self.mark("flagged")),
                              ("Mark Mailbox as Read", None, self.read_folder),
                              ("Empty Trash…", None, self.empty_trash)])
        self.refresh()
        if target and target.startswith("mailto:"):
            uri = urlsplit(target)
            params = parse_qs(uri.query)
            GLib.idle_add(self.compose, unquote(uri.path), params.get("subject", [""])[0], params.get("body", [""])[0])
        elif target:
            self.import_file(Path(target))

    def folder(self):
        return self.folders.get_selected_row().get_child().get_text()

    def refresh(self):
        self.model.clear()
        self.reader.get_buffer().set_text("")
        query = "%" + self.query.get_text() + "%"
        sql = ("SELECT sender,subject,date,seen,flagged,rowid FROM mail "
               "WHERE folder=? AND (sender LIKE ? OR subject LIKE ?) ORDER BY rowid DESC")
        for sender, subject, date, seen, flagged, key in self.db.execute(sql, (self.folder(), query, query)):
            status = ("★ " if flagged else "") + ("" if seen else "Unread")
            self.model.append((sender, subject, date, status, key))
        self.status.set_text(f"{len(self.model)} messages")

    def mark(self, field, value=None):
        key = selected(self.list)
        if not key:
            return
        if field == "flagged":
            self.db.execute("UPDATE mail SET flagged=1-flagged WHERE rowid=?", (key,))
        else:
            self.db.execute("UPDATE mail SET seen=? WHERE rowid=?", (value, key))
        seen, flagged = self.db.execute("SELECT seen,flagged FROM mail WHERE rowid=?", (key,)).fetchone()
        model, row = self.list.get_selection().get_selected()
        model[row][3] = ("★ " if flagged else "") + ("" if seen else "Unread")

    def read_folder(self):
        self.db.execute("UPDATE mail SET seen=1 WHERE folder=?", (self.folder(),))
        self.refresh()

    def empty_trash(self):
        if confirm(self, "Permanently delete all messages in the local Trash?", "Empty Trash"):
            self.db.execute("DELETE FROM mail WHERE folder='Trash'")
            self.refresh()

    def store(self, raw, folder="Inbox", db=None):
        message = BytesParser(policy=policy.default).parsebytes(raw)
        connection = db or self.db
        incoming = folder == "Inbox"
        if incoming:
            folder = mailservice.mailbox_for(connection, message)
        connection.execute("INSERT OR IGNORE INTO mail(folder,sender,subject,date,raw,seen) VALUES (?,?,?,?,?,?)",
                           (folder, str(message.get("From", "")), str(message.get("Subject", "")),
                            str(message.get("Date", "")), raw, not incoming))

    def import_file(self, path=None):
        path = path or self.choose_file("Import")
        if path:
            if path.suffix.lower() == ".mbox":
                box = mailbox.mbox(path, create=False)
                for message in box:
                    self.store(message.as_bytes())
                box.close()
            else:
                self.store(path.read_bytes())
            self.refresh()

    def new_mailbox(self):
        entry = Gtk.Entry()
        if confirm(self, "New Mailbox", "Create", entry):
            name = entry.get_text().strip()
            if not name or name.casefold() in {n.casefold() for n in self.mailboxes}:
                return error(self, "Choose a unique mailbox name.")
            self.db.execute("INSERT INTO folders VALUES (?)", (name,))
            self.mailboxes.append(name)
            self.folders.add(Gtk.Label(label=name, margin=9, xalign=0))
            self.folders.show_all()

    def move_message(self):
        key = selected(self.list)
        if key is None:
            return
        dialog = Gtk.Dialog(title="Move Message", transient_for=self)
        choices = Gtk.ComboBoxText(margin=12)
        for name in self.mailboxes:
            if name != self.folder():
                choices.append_text(name)
        choices.set_active(0)
        dialog.get_content_area().add(choices)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Move", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            self.db.execute("UPDATE mail SET folder=? WHERE rowid=?", (choices.get_active_text(), key))
            self.refresh()
        dialog.destroy()

    def receive(self):
        settings = mailservice.preferences(self, self.db, receive=True)
        if not settings:
            return
        account, password = settings
        identifier = json.dumps([account[k] for k in ("protocol", "incoming", "user", "folder")])

        def fetch():
            db = database("mail")
            count = 0
            try:
                known = {row[0] for row in db.execute("SELECT uid FROM fetched WHERE account=?", (identifier,))}
                for uid, raw in mailservice.download(account, password, known):
                    self.store(raw, db=db)
                    db.execute("INSERT OR IGNORE INTO fetched VALUES (?,?)", (identifier, uid))
                    count += 1
            finally:
                db.close()
            return count

        def received(count):
            self.refresh()
            self.status.set_text(f"Fetched {count} messages")

        self.work(fetch, received, "Checking mail…")

    def current(self):
        key = selected(self.list)
        if key:
            raw = self.db.execute("SELECT raw FROM mail WHERE rowid=?", (key,)).fetchone()
            if raw:
                return BytesParser(policy=policy.default).parsebytes(raw[0])

    def read(self, *_):
        message = self.current()
        if message:
            self.mark("seen", True)
            body = mailservice.readable(message)
            headers = "\n".join(f"{k}: {message.get(k, '')}" for k in ("From", "To", "Subject", "Date"))
            self.reader.get_buffer().set_text(headers + "\n\n" + body)

    def reply(self):
        message = self.current()
        if message:
            body = mailservice.readable(message)
            quote = "\n\n" + "\n".join("> " + line for line in body.splitlines()) if body else ""
            self.compose(parseaddr(message.get("Reply-To") or message.get("From", ""))[1],
                         "Re: " + str(message.get("Subject", "")), quote)

    def forward(self):
        message = self.current()
        if message:
            body = mailservice.readable(message)
            self.compose("", "Fwd: " + str(message.get("Subject", "")),
                         body, parts=list(message.iter_attachments()))

    def edit_draft(self, *_):
        msg = self.current()
        if msg and self.folder() == "Drafts":
            body = msg.get_body(preferencelist=("plain",))
            self.compose(str(msg["To"]), str(msg["Subject"]), body.get_content() if body else "",
                         str(msg["From"]), list(msg.iter_attachments()), selected(self.list),
                         str(msg.get("Cc", "")), str(msg.get("Bcc", "")))

    def delete(self):
        key = selected(self.list)
        if key and self.folder() != "Trash":
            self.db.execute("UPDATE mail SET folder='Trash' WHERE rowid=?", (key,))
        elif key and confirm(self, "Delete this message permanently?", "Delete"):
            self.db.execute("DELETE FROM mail WHERE rowid=?", (key,))
        self.refresh()

    def export(self):
        msg = self.current()
        if msg:
            path = self.choose_file("Save", "Message.eml")
            if path:
                path.write_bytes(msg.as_bytes())

    def attachments(self):
        message = self.current()
        if not message:
            return
        for part in message.iter_attachments():
            path = self.choose_file("Save", Path(part.get_filename() or "Attachment").name)
            if path:
                path.write_bytes(part.get_payload(decode=True))

    def compose(self, recipient="", subject="", body="", origin="", parts=None, draft=None, copies="", blind=""):
        dialog = Gtk.Dialog(title="New Message", transient_for=self)
        dialog.set_default_size(520, 355)
        content = dialog.get_content_area()
        content.set_border_width(10)
        content.set_spacing(6)
        account = dict(self.db.execute("SELECT key,value FROM settings"))
        profiles = mailservice.accounts(self.db)
        account = profiles.get(origin, account)
        identities = Gtk.ComboBoxText.new_with_entry()
        for address in profiles:
            identities.append_text(address)
        sender = identities.get_child()
        sender.set_placeholder_text("From")
        sender.set_text(origin or account.get("address", ""))
        cc = Gtk.Entry(placeholder_text="Cc", text=copies)
        bcc = Gtk.Entry(placeholder_text="Bcc", text=blind)
        if account.get("signature") and not draft:
            body += "\n\n-- \n" + account["signature"]
        to = Gtk.Entry(placeholder_text="To", text=recipient)
        names = Gtk.ListStore(str)
        book = contacts()
        for email, in book.execute("SELECT DISTINCT email FROM contacts WHERE email != ''"):
            names.append((email,))
        book.close()
        completion = Gtk.EntryCompletion(model=names)
        completion.set_text_column(0)
        to.set_completion(completion)
        title = Gtk.Entry(placeholder_text="Subject", text=subject)
        for field in (identities, to, cc, bcc, title):
            content.add(field)
        text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        text.get_buffer().set_text(body)
        append(content, scroll(text))

        def switch_identity(combo):
            nonlocal account
            address = combo.get_active_text()
            if address not in profiles:
                return
            buf = text.get_buffer()
            current = buf.get_text(*buf.get_bounds(), True)
            old = account.get("signature")
            account = profiles[address]
            if draft:
                return
            if old:
                suffix = "\n\n-- \n" + old
                if not current.endswith(suffix):
                    return
                current = current[:-len(suffix)]
            if account.get("signature"):
                current += "\n\n-- \n" + account["signature"]
            buf.set_text(current)

        identities.connect("changed", switch_identity)
        attachments = list(parts or [])
        row = Gtk.Box(spacing=6)
        files = Gtk.ComboBoxText()
        for part in attachments:
            files.append_text(part.get_filename() or "Attachment")
        files.set_active(0)

        def attach():
            for path in self.choose_file("Attach", multiple=True):
                attachments.append(path)
                files.append_text(path.name)
                files.set_active(len(attachments) - 1)

        def detach():
            index = files.get_active()
            if index >= 0:
                attachments.pop(index)
                files.remove(index)
                files.set_active(0)

        row.add(button("Attach…", attach))
        append(row, files)
        row.add(button("Remove", detach))
        content.add(row)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save Draft", Gtk.ResponseType.APPLY)
        dialog.add_button("Send", Gtk.ResponseType.OK)
        dialog.show_all()
        while True:
            response = dialog.run()
            if response not in (Gtk.ResponseType.APPLY, Gtk.ResponseType.OK):
                break
            msg = EmailMessage()
            try:
                msg["From"] = sender.get_text()
                msg["To"] = to.get_text()
                if cc.get_text():
                    msg["Cc"] = cc.get_text()
                if bcc.get_text():
                    msg["Bcc"] = bcc.get_text()
                msg["Subject"] = title.get_text()
                msg["Date"] = formatdate(localtime=True)
                msg["Message-ID"] = make_msgid()
                buf = text.get_buffer()
                msg.set_content(buf.get_text(*buf.get_bounds(), True))
                if attachments:
                    msg.make_mixed()
                for part in attachments:
                    if isinstance(part, Path):
                        kind = mimetypes.guess_type(str(part))[0] or "application/octet-stream"
                        main, sub = kind.split("/", 1)
                        msg.add_attachment(part.read_bytes(), maintype=main, subtype=sub, filename=part.name)
                    else:
                        msg.attach(part)
                raw = msg.as_bytes()
                if response == Gtk.ResponseType.APPLY:
                    self.store(raw, "Drafts")
                else:
                    if not sender.get_text() or not to.get_text():
                        raise ValueError("Enter both sender and recipient.")
                    recipients = ", ".join(e.get_text() for e in (to, cc, bcc) if e.get_text())
                    if not confirm(dialog, "Send this message to " + recipients + "?", "Send"):
                        continue
                    if not mailservice.send(dialog, account, msg):
                        continue
                    self.store(raw, "Sent")
                if draft:
                    self.db.execute("DELETE FROM mail WHERE rowid=? AND folder='Drafts' AND raw!=?", (draft, raw))
                self.refresh()
                break
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                error(dialog, exc)
        dialog.destroy()


def create(key, args):
    first = args[0] if args else None
    if key == "AddressBook" and first:
        window = AddressBook()
        GLib.idle_add(window.import_card, Path(first))
        return window
    if key == "Stickies":
        return Stickies(int(first) if first else None)
    if key == "Mail":
        return Mail(first)
    return {"Clock": Clock, "Calculator": Calculator, "AddressBook": AddressBook}[key]()
