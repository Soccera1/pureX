"""An Aqua browser with the WebKitGTK 4.1 engine."""
from pathlib import Path
import uuid
import favorites
from urllib.parse import quote_plus, urlsplit
import gi

gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, Gtk, WebKit2
from alerts import alert, error
from art import icon
from client import AppWindow, append, column, data_dir, database, table, scroll, selected

HOME = """<!doctype html><meta charset="utf-8"><title>Start Page</title>
<style>
body{margin:0;background:linear-gradient(158deg,#073f9a,#328bdf 63%,#86dcec);
font:14px sans-serif;color:white;min-height:100vh;display:grid;place-items:center}
main{width:min(78%,540px);text-align:center;padding:28px 0}
h1{letter-spacing:-2px;font-size:40px;margin:12px;text-shadow:0 2px 3px #08438a}
form{display:flex;margin:26px 0 36px;gap:8px}
input{flex:1;min-width:0;border:1px solid #175397;box-shadow:inset 0 2px 4px #778ca2;
padding:10px 16px;border-radius:24px;font-size:16px}
button{padding:0 20px;border:1px solid #174775;background:linear-gradient(#c8eaff,white 40%,#67bcff 50%,#a7edff);
border-radius:20px;color:#022954;font-weight:bold}
a{color:white;margin:8px;display:inline-block}
.globe{width:78px;height:78px;margin:auto;border-radius:50%;border:1px solid #c7eaff;
background:radial-gradient(ellipse 42% 23% at 50% 23%,white,transparent),
radial-gradient(circle at 50% 92%,#afffff,#009cff 44%,#053591);
box-shadow:0 5px 10px #08488d;font-size:56px;line-height:80px}
</style>
<main><div class="globe">@</div><h1>Internet Explorer</h1>PureX &nbsp; • &nbsp; WebKitGTK
<form action="https://duckduckgo.com/"><input aria-label="Web search" name="q"
placeholder="Search the web"><button>Search</button></form>
<a href="https://www.wikipedia.org/">Wikipedia</a>
<a href="https://archive.org/">Internet Archive</a>
<a href="https://webkitgtk.org/">WebKitGTK</a></main>"""


def address(text):
    text = text.strip()
    if text.startswith("/"):
        return Path(text).as_uri()
    if urlsplit(text).scheme.lower() in ("https", "http", "file", "about"):
        return text
    if not any(c.isspace() for c in text):
        host = text.partition("/")[0].split(":")[0]
        if host == "localhost" or host.startswith("127."):
            return "http://" + text
        if "." in host:
            return "https://" + text
    return "https://duckduckgo.com/?q=" + quote_plus(text)


class Browser(AppWindow):
    def __init__(self, target):
        super().__init__("Explorer")
        self.set_name("explorer")
        self.set_default_size(860, 570)
        self.db = database("explorer")
        self.db.execute("CREATE TABLE IF NOT EXISTS sites (url TEXT PRIMARY KEY, title TEXT, favorite INTEGER)")
        self.db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS scrapbook(id TEXT PRIMARY KEY, title TEXT, url TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS labels(url TEXT PRIMARY KEY, name TEXT, folder TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS visits(url TEXT PRIMARY KEY)")
        self.db.execute("INSERT OR IGNORE INTO visits SELECT url FROM sites WHERE favorite=0")
        self.view = WebKit2.WebView()
        self.back = self.navigation_button("Back", "previous", self.view.go_back)
        self.forward = self.navigation_button("Forward", "next", self.view.go_forward)
        self.stop = self.navigation_button("Stop", "stop", self.view.stop_loading)
        self.navigation_button("Refresh", "reload", self.view.reload)
        self.navigation_button("Home", "home", self.home)
        self.navigation_button("Favorites", "star", lambda: self.library(True))
        self.navigation_button("History", "clock", lambda: self.library(False))
        self.navigation_button("Find", "sherlock", self.find)
        self.navigation_button("Print", "printer", self.print_page)
        logo = Gtk.Image.new_from_pixbuf(icon("web", 38))
        self.tools.pack_end(logo, False, False, 8)
        row = Gtk.Box(spacing=6, border_width=5)
        row.add(Gtk.Label(label="Address"))
        self.location = append(row, Gtk.Entry())
        self.location.connect("activate", lambda *_: self.go())
        row.add(self.button("Go", self.go))
        row.add(self.button("★", self.favorite))
        self.body.add(row)
        self.progress = Gtk.ProgressBar()
        self.body.add(self.progress)
        split = append(self.body, Gtk.Paned())
        self.sidebar = column(spacing=5, border_width=5)
        self.sidebar.set_no_show_all(True)
        split.pack1(self.sidebar, False, False)
        split.pack2(self.view, True, False)
        split.set_position(265)
        self.sections = Gtk.ComboBoxText()
        for section in ("Favorites", "History", "Scrapbook", "Page Holder"):
            self.sections.append_text(section)
        header = Gtk.Box(spacing=5)
        append(header, self.sections)
        header.add(self.button("×", self.sidebar.hide))
        self.sidebar.add(header)
        self.panels = append(self.sidebar, Gtk.Stack())
        listings = column(spacing=6)
        self.filter = Gtk.SearchEntry(placeholder_text="Filter pages")
        listings.add(self.filter)
        self.items, self.links = table("Title", "Address")
        append(listings, scroll(self.items))
        actions = Gtk.Box(spacing=4)
        actions.add(self.button("Open", self.open_selected))
        actions.add(self.button("Remove", self.remove_selected))
        listings.add(actions)
        self.panels.add_named(listings, "list")
        self.holder = WebKit2.WebView()
        self.holder.set_zoom_level(.75)
        self.holder.connect("decide-policy", self.follow_holder)
        self.panels.add_named(self.holder, "holder")
        self.sections.connect("changed", self.panel_changed)
        self.filter.connect("search-changed", self.refresh_links)
        self.items.connect("row-activated", lambda *_: self.open_selected())
        for child in self.sidebar.get_children():
            child.show_all()
        self.view.connect("notify::uri", self.navigation)
        self.view.connect("load-changed", self.loaded)
        self.view.connect("notify::title", self.caption)
        self.view.connect("notify::estimated-load-progress", self.progress_changed)
        self.view.connect("create", self.popup)
        self.view.connect("decide-policy", self.policy)
        self.download_view, self.downloads = table("File", "Status", "Received")
        self.download_window = Gtk.Window(title="Download Manager", transient_for=self,
                                          destroy_with_parent=True)
        self.download_window.set_default_size(500, 280)
        self.download_window.connect("delete-event", lambda widget, event: widget.hide_on_delete())
        manager = column(spacing=8, border_width=10)
        self.download_window.add(manager)
        append(manager, scroll(self.download_view))
        controls = Gtk.Box(spacing=6)
        controls.add(self.button("Show in Finder", self.reveal_download))
        controls.add(self.button("Cancel Download", self.cancel_download))
        controls.add(self.button("Clear Finished", self.clear_downloads))
        manager.add(controls)
        self.connect("delete-event", self.confirm_close)
        self.view.get_context().connect("download-started", self.download)
        self.file_menu(("New Window", "<Control>n", lambda: self.launch("Explorer")),
                       ("Open Location", "<Control>l", self.focus_location),
                       ("Open File…", "<Control>o", self.open_file),
                       ("Save Web Archive…", "<Control>s", self.save_page),
                       ("Print…", "<Control>p", self.print_page))
        self.menu("Edit", [
            ("Copy", None, lambda: self.view.execute_editing_command("Copy")),
            ("Paste", None, lambda: self.view.execute_editing_command("Paste")),
            ("Find…", "<Control>f", self.find),
        ])
        self.menu("View", [
            ("Back", "<Alt>Left", self.view.go_back),
            ("Forward", "<Alt>Right", self.view.go_forward),
            ("Home", "<Alt>Home", self.home),
            ("Stop", "Escape", self.view.stop_loading),
            ("Refresh", "<Control>r", self.view.reload),
            ("Zoom In", "<Control>equal", lambda: self.zoom(1.2)),
            ("Zoom Out", "<Control>minus", lambda: self.zoom(1 / 1.2)),
            ("Download Manager", "<Control>j", self.download_window.show_all),
            ("Actual Size", "<Control>0", lambda: self.view.set_zoom_level(1)),
        ])
        self.menu("Favorites", [
            ("Add to Favorites", "<Control>d", self.favorite),
            ("Show Favorites", "<Control>b", lambda: self.library(True)),
            ("Edit Favorite…", None, self.edit_favorite),
            ("Import Favorites…", None, self.import_favorites),
            ("Export Favorites…", None, self.export_favorites),
            ("Show History", "<Control>h", lambda: self.library(False)),
            ("Clear History…", None, self.clear_history),
            ("Add to Scrapbook", "<Control><Shift>s", self.scrap),
            ("Show Scrapbook", None, lambda: self.open_panel(2)),
            ("Hold Current Page", None, self.hold),
            ("Set Home Page…", None, self.set_home),
        ])
        if target:
            self.view.load_uri(address(target))
        else:
            self.home()

    def navigation_button(self, title, image, action):
        widget = self.tool(title, action)
        widget.set_image(Gtk.Image.new_from_pixbuf(icon(image, 26)))
        widget.set_image_position(Gtk.PositionType.TOP)
        widget.set_always_show_image(True)
        return widget

    @staticmethod
    def button(text, action):
        from client import button
        return button(text, action)

    def home(self):
        row = self.db.execute("SELECT value FROM settings WHERE name='home'").fetchone()
        if row and row[0]:
            self.view.load_uri(row[0])
        else:
            self.view.load_html(HOME, "about:blank")

    def set_home(self):
        dialog = Gtk.Dialog(title="Home Page", transient_for=self)
        entry = Gtk.Entry(text=self.location.get_text(), width_chars=52, margin=12,
                          placeholder_text="Leave blank for the PureX start page")
        dialog.get_content_area().add(entry)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            text = entry.get_text().strip()
            self.db.execute("INSERT OR REPLACE INTO settings VALUES ('home',?)",
                            (address(text) if text else "",))
        dialog.destroy()

    def save_page(self):
        path = self.choose_file("Save", "Page.mhtml")
        self.archive(path)

    def archive(self, path, done=None):
        if path:
            def saved(view, task):
                try:
                    stream = view.save_finish(task)
                    with path.open("wb") as output:
                        while chunk := stream.read_bytes(65536, None).get_data():
                            output.write(chunk)
                    self.status.set_text("Saved " + path.name)
                    if done:
                        done()
                except (GLib.Error, OSError) as exc:
                    error(self, exc)
            self.view.save(WebKit2.SaveMode.MHTML, None, saved)

    def focus_location(self):
        self.location.grab_focus()
        self.location.select_region(0, -1)

    def go(self):
        text = self.location.get_text()
        if text.strip():
            self.view.load_uri(address(text))
        else:
            self.home()
        self.view.grab_focus()

    def open_file(self):
        path = self.choose_file()
        if path:
            self.view.load_uri(path.as_uri())

    def print_page(self):
        WebKit2.PrintOperation.new(self.view).run_dialog(self)

    def navigation(self, *_):
        uri = self.view.get_uri()
        self.location.set_text("" if uri == "about:blank" else uri or "")
        self.back.set_sensitive(self.view.can_go_back())
        self.forward.set_sensitive(self.view.can_go_forward())

    def caption(self, *_):
        title = self.view.get_title() or self.view.get_uri() or "Start Page"
        self.set_title(title[:100] + " — Internet Explorer")

    def progress_changed(self, *_):
        value = self.view.get_estimated_load_progress()
        self.progress.set_fraction(value if value < 1 else 0)

    def loaded(self, view, event):
        self.navigation()
        self.stop.set_sensitive(event != WebKit2.LoadEvent.FINISHED)
        if event == WebKit2.LoadEvent.FINISHED:
            self.caption()
            self.status.set_text("Done")
            uri = view.get_uri()
            if uri and uri.startswith(("http:", "https:", "file:")):
                self.db.execute("INSERT OR REPLACE INTO sites VALUES (?, ?, COALESCE("
                                "(SELECT favorite FROM sites WHERE url=?),0))",
                                (uri, view.get_title() or uri, uri))
                self.db.execute("INSERT OR REPLACE INTO visits VALUES (?)", (uri,))
                self.refresh_links()
        else:
            self.status.set_text("Loading…")

    def favorite(self):
        uri = self.view.get_uri()
        if uri and uri != "about:blank":
            self.db.execute("INSERT OR REPLACE INTO sites VALUES (?, ?, 1)",
                            (uri, self.view.get_title() or uri))
            self.status.set_text("Added to Favorites")
            self.refresh_links()

    def clear_history(self):
        if alert(self, "Clear the list of visited pages? Favorites and Scrapbook will be kept.",
                 "web", [("Cancel", 0), ("Clear", 1)], 0) == 1:
            self.db.execute("DELETE FROM visits")
            self.db.execute("DELETE FROM sites WHERE favorite=0")
            self.refresh_links()

    def favorite_rows(self):
        return self.db.execute("SELECT COALESCE(name,title),url,COALESCE(folder,'') FROM sites "
                               "LEFT JOIN labels USING(url) WHERE favorite=1 "
                               "ORDER BY 3 COLLATE NOCASE,1 COLLATE NOCASE")

    def edit_favorite(self):
        key = selected(self.items) if self.sections.get_active() == 0 else None
        key = key or self.view.get_uri()
        row = next((row for row in self.favorite_rows() if row[1] == key), None)
        if not row:
            self.library(True)
            self.status.set_text("Select a favorite to edit.")
            return
        dialog = Gtk.Dialog(title="Edit Favorite", transient_for=self)
        box = dialog.get_content_area()
        box.set_border_width(14)
        box.set_spacing(6)
        fields = []
        for label, value in zip(("Name", "Address", "Folder (use spaced / between levels)"), row):
            box.add(Gtk.Label(label=label, xalign=0))
            entry = Gtk.Entry(text=value, width_chars=45)
            box.add(entry)
            fields.append(entry)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        dialog.show_all()
        while dialog.run() == Gtk.ResponseType.OK:
            name, uri, folder = (field.get_text().strip() for field in fields)
            if uri != key and not favorites.valid(uri):
                error(dialog, "Enter an HTTP or HTTPS web address.")
                continue
            if uri != key:
                if self.db.execute("SELECT 1 FROM sites WHERE url=? AND favorite=1", (uri,)).fetchone():
                    error(dialog, "That page is already in Favorites.")
                    continue
                self.forget_favorite(key)
                self.db.execute("INSERT OR REPLACE INTO sites VALUES (?,?,1)", (uri, name or uri))
            self.db.execute("INSERT OR REPLACE INTO labels VALUES (?,?,?)", (uri, name or uri, folder))
            self.refresh_links()
            break
        dialog.destroy()

    def forget_favorite(self, uri):
        self.db.execute("DELETE FROM labels WHERE url=?", (uri,))
        self.db.execute("UPDATE sites SET favorite=0 WHERE url=?", (uri,))
        self.db.execute("DELETE FROM sites WHERE url=? AND url NOT IN (SELECT url FROM visits)", (uri,))

    def export_favorites(self):
        path = self.choose_file("Export Favorites", "Favorites.html")
        if path:
            try:
                favorites.write(path, self.favorite_rows())
                self.status.set_text("Saved " + path.name)
            except OSError as exc:
                error(self, exc)

    def import_favorites(self):
        path = self.choose_file("Import HTML Favorites")
        if not path:
            return
        try:
            entries = favorites.read(path)
        except (OSError, ValueError) as exc:
            return error(self, exc)
        added = 0
        self.db.execute("BEGIN")
        try:
            for title, uri, folder in entries:
                if self.db.execute("SELECT 1 FROM sites WHERE url=? AND favorite=1", (uri,)).fetchone():
                    continue
                self.db.execute("INSERT OR REPLACE INTO sites VALUES (?,?,1)", (uri, title))
                self.db.execute("INSERT OR REPLACE INTO labels VALUES (?,?,?)", (uri, title, folder))
                added += 1
        except Exception:
            self.db.rollback()
            raise
        else:
            self.db.commit()
        self.library(True)
        self.status.set_text(f"Imported {added} new web favorites.")

    def library(self, favorites):
        self.open_panel(0 if favorites else 1)

    def open_panel(self, index):
        self.sections.set_active(index)
        self.sidebar.show()
        self.panel_changed()

    def panel_changed(self, *_):
        self.filter.set_text("")
        if self.sections.get_active() == 3:
            self.panels.set_visible_child_name("holder")
            if not self.holder.get_uri():
                self.hold()
        else:
            self.panels.set_visible_child_name("list")
            self.refresh_links()

    def hold(self):
        uri = self.view.get_uri()
        if uri and uri.startswith(("http:", "https:", "file:")):
            self.holder.load_uri(uri)
        else:
            self.holder.load_html(HOME, "about:blank")
        if self.sections.get_active() != 3:
            self.open_panel(3)
        else:
            self.sidebar.show()

    def follow_holder(self, view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            action = decision.get_navigation_action()
            if action.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED:
                decision.ignore()
                uri = action.get_request().get_uri()
                if uri.startswith(("http:", "https:", "file:")):
                    self.view.load_uri(uri)
                return True
        return False

    def refresh_links(self, *_):
        index = self.sections.get_active()
        if index not in (0, 1, 2):
            return
        queries = ["SELECT title,url,url FROM sites WHERE favorite=1 ORDER BY title COLLATE NOCASE",
                   "SELECT title,url,url FROM visits JOIN sites USING(url) ORDER BY visits.rowid DESC",
                   "SELECT title,url,id FROM scrapbook ORDER BY rowid DESC"]
        term = self.filter.get_text().casefold()
        self.links.clear()
        if index == 0:
            for title, url, folder in self.favorite_rows():
                label = folder + " / " + title if folder else title
                if term in (label + " " + url).casefold():
                    self.links.append((label, url, url))
            return
        for title, url, key in self.db.execute(queries[index]):
            if term in (title + " " + url).casefold():
                self.links.append((title, url, key))

    def open_selected(self):
        key = selected(self.items)
        if key:
            if self.sections.get_active() == 2:
                key = self.scrap_path(key).as_uri()
            self.view.load_uri(key)

    def remove_selected(self):
        key = selected(self.items)
        if not key:
            return
        index = self.sections.get_active()
        if index == 2:
            if alert(self, "Delete this saved web archive?", "web",
                     [("Cancel", 0), ("Delete", 1)], 0) != 1:
                return
            self.scrap_path(key).unlink(missing_ok=True)
            self.db.execute("DELETE FROM scrapbook WHERE id=?", (key,))
        elif index == 0:
            self.forget_favorite(key)
        else:
            self.db.execute("DELETE FROM visits WHERE url=?", (key,))
        self.db.execute("DELETE FROM sites WHERE favorite=0 AND url NOT IN (SELECT url FROM visits)")
        self.refresh_links()

    @staticmethod
    def scrap_path(key):
        folder = data_dir() / "Scrapbook"
        folder.mkdir(exist_ok=True)
        return folder / (uuid.UUID(key).hex + ".mhtml")

    def scrap(self):
        uri = self.view.get_uri() or "about:blank"
        title = self.view.get_title() or uri
        key = uuid.uuid4().hex
        def complete():
            self.db.execute("INSERT INTO scrapbook VALUES (?,?,?)", (key, title, uri))
            self.open_panel(2)
            self.status.set_text("Added to Scrapbook")
        self.archive(self.scrap_path(key), complete)

    def zoom(self, factor):
        self.view.set_zoom_level(max(0.4, min(4, self.view.get_zoom_level() * factor)))

    def find(self):
        dialog = Gtk.Dialog(title="Find on Page", transient_for=self)
        entry = Gtk.SearchEntry(margin=12)
        dialog.get_content_area().add(entry)
        dialog.add_button("Done", Gtk.ResponseType.CLOSE)
        controller = self.view.get_find_controller()
        options = WebKit2.FindOptions.CASE_INSENSITIVE | WebKit2.FindOptions.WRAP_AROUND
        entry.connect("search-changed", lambda *_: controller.search(entry.get_text(), options, 1000))
        entry.connect("activate", lambda *_: controller.search_next())
        dialog.show_all()
        dialog.run()
        controller.search_finish()
        dialog.destroy()

    def policy(self, view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.RESPONSE and not decision.is_mime_type_supported():
            decision.download()
            return True
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri()
            if uri.startswith("mailto:"):
                decision.ignore()
                self.launch("Mail", uri)
                return True
        return False

    def popup(self, view, action):
        uri = action.get_request().get_uri()
        if action.is_user_gesture() and uri.startswith(("http:", "https:")):
            self.launch("Explorer", uri)

    def confirm_close(self, *_):
        if not any(row[-1]["active"] for row in self.downloads):
            return False
        return alert(self, "Closing this window cancels its active downloads.", "web",
                     [("Keep Downloading", 0), ("Cancel Downloads and Close", 1)], 0) != 1

    def clear_downloads(self):
        for row in reversed([row.iter for row in self.downloads if not row[-1]["active"]]):
            self.downloads.remove(row)

    def reveal_download(self):
        item = selected(self.download_view)
        if item and item["path"]:
            try:
                self.bus.call_sync("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                                   "org.freedesktop.FileManager1", "ShowItems",
                                   GLib.Variant("(ass)", ([item["path"].as_uri()], "")), None,
                                   Gio.DBusCallFlags.NONE, 3000, None)
            except GLib.Error as exc:
                error(self, exc)

    def cancel_download(self):
        item = selected(self.download_view)
        if item and item["active"]:
            item["cancelled"] = True
            item["active"].cancel()

    def download(self, context, transfer):
        item = dict(active=transfer, path=None, cancelled=False, failure=None)
        row = self.downloads.append(("Choosing destination…", "Waiting", "", item))

        def destination(download, suggested):
            path = self.choose_file("Save Download", save=Path(suggested).name)
            if path:
                item["path"] = path
                self.downloads.set(row, 0, path.name, 1, "Downloading")
                download.set_allow_overwrite(path.exists())
                download.set_destination(path.as_uri())
                self.download_window.show_all()
            else:
                item["cancelled"] = True
                download.cancel()
            return True

        def progress(download, *_):
            if item["active"]:
                size = GLib.format_size(download.get_received_data_length())
                amount = download.get_estimated_progress()
                self.downloads.set(row, 1, f"{amount:.0%}" if amount else "Downloading", 2, size)

        def failed(download, exc):
            item["failure"] = str(exc)

        def finished(download):
            progress(download)
            item["active"] = None
            if item["cancelled"]:
                status = "Cancelled"
            elif item["failure"]:
                status = item["failure"]
            else:
                status = "Finished"
            self.downloads.set_value(row, 1, status)
            self.status.set_text(status)
            if not item["path"] and item["cancelled"]:
                self.downloads.remove(row)

        transfer.connect("decide-destination", destination)
        transfer.connect("received-data", progress)
        transfer.connect("finished", finished)
        transfer.connect("failed", failed)


def create(key, args):
    return Browser(args[0] if args else None)
