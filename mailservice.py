"""Mail message display and TLS transports. Account preferences exclude passwords."""
from html.parser import HTMLParser
import imaplib
import json
import poplib
import smtplib
import ssl
import subprocess
from gi.repository import Gtk


class BodyText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.hidden += 1
        if not self.hidden and tag in ("br", "p", "div", "li", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def readable(message):
    part = message.get_body(preferencelist=("plain", "html"))
    if not part:
        return ""
    try:
        content = part.get_content()
    except LookupError:
        content = part.get_payload(decode=True).decode(errors="replace")
    if part.get_content_type() == "text/html":
        parser = BodyText()
        parser.feed(content)
        parser.close()
        return "".join(parser.parts).strip()
    return content


ACCOUNT_FIELDS = ("address", "incoming", "user", "folder", "outgoing", "smtp_user", "signature", "protocol")


def mailbox_for(db, message):
    for field, pattern, folder in db.execute("SELECT field,pattern,folder FROM rules ORDER BY rowid"):
        if pattern.casefold() in str(message.get(field, "")).casefold():
            return folder
    return "Inbox"


def rules(parent):
    dialog = Gtk.Dialog(title="Incoming Mail Rules", transient_for=parent)
    dialog.set_default_size(530, 300)
    from client import append, button, scroll, table
    box = dialog.get_content_area()
    box.set_border_width(12)
    box.set_spacing(8)
    box.add(Gtk.Label(label="New messages move to the first matching mailbox.", xalign=0))
    view, model = table("Header", "Contains", "Mailbox")
    append(box, scroll(view))
    for rule in parent.db.execute("SELECT field,pattern,folder,rowid FROM rules ORDER BY rowid"):
        model.append(rule)
    row = Gtk.Box(spacing=5)
    field = Gtk.ComboBoxText()
    for name in ("From", "To", "Cc", "Subject", "List-Id"):
        field.append_text(name)
    field.set_active(0)
    row.add(field)
    pattern = append(row, Gtk.Entry(placeholder_text="Contains"))
    folder = Gtk.ComboBoxText()
    for name in parent.mailboxes:
        if name not in ("Drafts", "Sent"):
            folder.append_text(name)
    folder.set_active(0)
    row.add(folder)

    def add():
        value = pattern.get_text().strip()
        if value:
            model.append((field.get_active_text(), value, folder.get_active_text(), None))
            pattern.set_text("")

    def remove():
        _, selected = view.get_selection().get_selected()
        if selected:
            model.remove(selected)

    view.set_reorderable(True)
    row.add(button("Add", add))
    row.add(button("Remove", remove))
    box.add(row)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Save", Gtk.ResponseType.OK)
    dialog.show_all()
    if dialog.run() == Gtk.ResponseType.OK:
        parent.db.execute("BEGIN")
        with parent.db:
            parent.db.execute("DELETE FROM rules")
            parent.db.executemany("INSERT INTO rules VALUES (?,?,?)", [rule[:3] for rule in model])
    dialog.destroy()


def accounts(db):
    db.execute("CREATE TABLE IF NOT EXISTS profiles(address TEXT PRIMARY KEY, config TEXT)")
    profiles = {address: json.loads(data) for address, data in db.execute("SELECT address,config FROM profiles ORDER BY address COLLATE NOCASE")}
    old = dict(db.execute("SELECT key,value FROM settings"))
    if old.get("address") and old["address"] not in profiles:
        profiles[old["address"]] = {key: old[key] for key in ACCOUNT_FIELDS if key in old}
        save_account(db, old)
    return profiles


def save_account(db, account, previous=None):
    config = {key: account[key] for key in ACCOUNT_FIELDS if key in account}
    if previous and previous != config.get("address"):
        db.execute("DELETE FROM profiles WHERE address=?", (previous,))
    if config.get("address"):
        db.execute("INSERT OR REPLACE INTO profiles VALUES (?,?)", (config["address"], json.dumps(config)))
    db.execute("DELETE FROM settings")
    db.executemany("INSERT INTO settings VALUES (?,?)", config.items())


def preferences(parent, db, receive=False):
    old = dict(db.execute("SELECT key,value FROM settings"))
    profiles = accounts(db)
    dialog = Gtk.Dialog(title="Get Mail" if receive else "Account Settings", transient_for=parent)
    grid = Gtk.Grid(column_spacing=12, row_spacing=7, border_width=14)
    picker = Gtk.ComboBoxText(margin_top=10, margin_start=14, margin_end=14)
    for address in profiles:
        picker.append(address, address)
    picker.append("", "New Account…")
    picker.set_active_id(old.get("address", ""))
    dialog.get_content_area().add(picker)
    dialog.get_content_area().add(grid)
    fields = {}
    defaults = {}
    protocol = Gtk.ComboBoxText()
    for name in ("IMAP", "POP3"):
        protocol.append(name, name + " over TLS")
    protocol.set_active_id(old.get("protocol", "IMAP"))
    grid.attach(Gtk.Label(label="Account type", xalign=1), 0, 0, 1, 1)
    grid.attach(protocol, 1, 0, 1, 1)
    for key, title, default in [
            ("address", "Email", ""), ("incoming", "Incoming server", ""),
            ("user", "Username", ""), ("folder", "IMAP mailbox", "INBOX"),
            ("outgoing", "SMTP over TLS", ""), ("smtp_user", "SMTP username", ""),
            ("signature", "Signature", "")]:
        entry = Gtk.Entry(text=old.get(key, default), width_chars=32)
        if key == "outgoing":
            entry.set_placeholder_text("Leave blank for sendmail")
        fields[key] = entry
        defaults[key] = default
        grid.attach(Gtk.Label(label=title, xalign=1), 0, len(fields), 1, 1)
        grid.attach(entry, 1, len(fields), 1, 1)
    if receive:
        password = Gtk.Entry(visibility=False, activates_default=True)
        grid.attach(Gtk.Label(label="Incoming password", xalign=1), 0, len(fields)+1, 1, 1)
        grid.attach(password, 1, len(fields)+1, 1, 1)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    if not receive:
        dialog.add_button("Remove Account…", Gtk.ResponseType.REJECT)

    def select(combo):
        values = profiles.get(combo.get_active_id(), {})
        protocol.set_active_id(values.get("protocol", "IMAP"))
        for key, entry in fields.items():
            entry.set_text(values.get(key, defaults[key]))
        if receive:
            password.set_text("")

    picker.connect("changed", select)
    dialog.add_button("Get Mail" if receive else "Save", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    try:
        response = dialog.run()
        previous = picker.get_active_id()
        if response == Gtk.ResponseType.REJECT and previous:
            from alerts import alert
            if alert(dialog, f"Remove settings for {previous}? Local messages will be kept.",
                     "mail", [("Cancel", 0), ("Remove", 1)], 0) == 1:
                profiles.pop(previous)
                remaining = profiles.get(old.get("address"), next(iter(profiles.values()), {}))
                save_account(db, remaining, previous)
        if response != Gtk.ResponseType.OK:
            return
        account = {key: widget.get_text().strip() for key, widget in fields.items()}
        account["protocol"] = protocol.get_active_id()
        if account["address"] != previous and account["address"] in profiles:
            from alerts import error
            return error(dialog, "That account already exists. Select it from the account list.")
        save_account(db, account, previous)
        if receive:
            return account, password.get_text()
    finally:
        dialog.destroy()


def download(account, password, known):
    host = account["incoming"]
    if not host or not account["user"]:
        raise ValueError("Enter the incoming server and username.")
    context = ssl.create_default_context()
    if account["protocol"] == "POP3":
        with poplib.POP3_SSL(host, context=context, timeout=30) as client:
            client.user(account["user"])
            client.pass_(password)
            for entry in client.uidl()[1]:
                number, uid = entry.split()
                key = uid.decode("ascii")
                if key not in known:
                    yield key, b"\r\n".join(client.retr(int(number))[1]) + b"\r\n"
    else:
        with imaplib.IMAP4_SSL(host, ssl_context=context, timeout=30) as client:
            client.login(account["user"], password)
            folder = account["folder"].replace("\\", "\\\\").replace('"', '\\"')
            status, _ = client.select('"' + folder + '"', readonly=True)
            if status != "OK":
                raise ValueError("Could not open this IMAP mailbox.")
            generation = client.response("UIDVALIDITY")[1][0]
            status, ids = client.uid("search", None, "ALL")
            if status != "OK":
                raise ValueError("Could not list this IMAP mailbox.")
            for uid in ids[0].split():
                key = f"{generation}:{uid.decode('ascii')}"
                if key not in known:
                    status, parts = client.uid("fetch", uid, "(BODY.PEEK[])")
                    if status == "OK" and parts and isinstance(parts[0], tuple):
                        yield key, parts[0][1]


def send(parent, account, message):
    host = account.get("outgoing")
    if not host:
        subprocess.run(["sendmail", "-t", "-i"], input=message.as_bytes(), check=True, timeout=30)
        return True
    dialog = Gtk.Dialog(title="Send via " + host, transient_for=parent)
    password = Gtk.Entry(visibility=False, activates_default=True, margin=12,
                         placeholder_text="SMTP password")
    dialog.get_content_area().add(password)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Send", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    accepted = dialog.run() == Gtk.ResponseType.OK
    secret = password.get_text()
    dialog.destroy()
    if not accepted:
        return False
    with smtplib.SMTP_SSL(host, context=ssl.create_default_context(), timeout=30) as smtp:
        smtp.login(account["smtp_user"] or account["user"], secret)
        refused = smtp.send_message(message)
        if refused:
            raise ValueError("Some recipients were refused. Check before resending.\n" + "\n".join(refused))
    return True
