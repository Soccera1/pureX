"""PDF reading, playback, clip editing and camera import."""
import json
import math
from pathlib import Path
import subprocess
import tempfile
import movie
import photos
from movie import export_movie

import gi
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk
from client import AppWindow, append, data_dir, scroll, selected, table
from alerts import alert, error


class Reader(AppWindow):
    def __init__(self, path):
        super().__init__("Reader")
        gi.require_version("Poppler", "0.18")
        from gi.repository import Poppler
        self.poppler = Poppler
        self.set_default_size(700, 615)
        self.document = None
        self.matches = []
        self.match_index = -1
        self.query = ""
        self.back_stack = []
        self.changed = False
        self.connect("delete-event", lambda *_: not self.can_discard())
        self.page = 0
        self.scale = 1
        self.tool("Open", self.open)
        self.tool("◀", lambda: self.show_page(-1))
        self.tool("▶", lambda: self.show_page(1))
        self.number = Gtk.Entry(width_chars=4, max_length=6)
        self.number.connect("activate", self.jump)
        self.tools.add(self.number)
        self.tool("−", lambda: self.zoom(.8))
        self.tool("+", lambda: self.zoom(1.25))
        self.tool("Fit", self.fit)
        self.tool("Fill Form…", self.fill)
        self.search = append(self.tools, Gtk.SearchEntry())
        self.search.connect("activate", self.find)
        self.canvas = Gtk.DrawingArea()
        self.canvas.connect("draw", self.draw)
        self.canvas.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.canvas.connect("button-press-event", self.follow)
        pane = append(self.body, Gtk.Paned())
        self.outline = Gtk.TreeStore(str, int)
        self.tree = Gtk.TreeView(model=self.outline, headers_visible=False)
        self.tree.append_column(Gtk.TreeViewColumn("Bookmarks", Gtk.CellRendererText(), text=0))
        self.tree.connect("row-activated", lambda _, row, column: self.visit(self.outline[row][1]))
        self.bookmarks = scroll(self.tree)
        self.bookmarks.set_no_show_all(True)
        self.tree.show()
        pane.pack1(self.bookmarks, False, False)
        pane.set_position(188)
        self.scroll = scroll(self.canvas)
        pane.pack2(self.scroll, True, False)
        self.file_menu(("Open PDF…", "<Control>o", self.open),
                       ("Save a Copy…", "<Control>s", self.save_copy),
                       ("Print…", "<Control>p", self.print_pdf))
        self.menu("Edit", [("Copy Page Text", "<Control>c", self.copy_text),
                           ("Fill Form…", None, self.fill)])
        self.menu("View", [("Next Page", "Page_Down", lambda: self.show_page(1)),
                           ("Previous Page", "Page_Up", lambda: self.show_page(-1)),
                           ("First Page", "<Control>Home", lambda: self.visit(0)),
                           ("Last Page", "<Control>End", self.last_page),
                           ("Go Back", "<Alt>Left", self.back),
                           ("Bookmarks", "<Control>b", self.toggle_bookmarks),
                           ("Find Next", "<Control>g", lambda: self.find(self.search)),
                           ("Fit Width", "<Control>0", self.fit)])
        if path:
            self.open(path)

    def open(self, path=None):
        path = path or self.choose_file()
        if path and self.can_discard():
            try:
                self.document = self.poppler.Document.new_from_file(path.absolute().as_uri(), None)
                self.path = path
                self.back_stack.clear()
                self.matches.clear()
                self.query = ""
                self.outline.clear()
                try:
                    root = self.poppler.IndexIter.new(self.document)
                except TypeError:
                    # GI reports a null constructor result for PDFs without outlines.
                    root = None
                self.load_outline(root)
                if not root:
                    self.bookmarks.hide()
                self.changed = False
                self.page = 0
                self.set_title(path.name + " — Acrobat Reader")
                self.show_page()
            except GLib.Error as exc:
                error(self, exc)

    def destination(self, action):
        if action.type == self.poppler.ActionType.GOTO_DEST:
            dest = action.goto_dest.dest
            if dest and dest.type == self.poppler.DestType.NAMED:
                dest = self.document.find_dest(dest.named_dest)
            if dest and 0 < dest.page_num <= self.document.get_n_pages():
                return dest.page_num - 1
        return -1

    def load_outline(self, iterator, parent=None, depth=0):
        if not iterator or depth >= 50:
            return
        while True:
            action = iterator.get_action()
            if action:
                page = self.destination(action)
                row = self.outline.append(parent, (action.any.title or "Untitled", page))
                self.load_outline(iterator.get_child(), row, depth + 1)
            if not iterator.next():
                break

    def toggle_bookmarks(self):
        if self.document and not len(self.outline):
            for page in range(self.document.get_n_pages()):
                self.outline.append(None, (f"Page {page + 1}", page))
        self.bookmarks.set_visible(not self.bookmarks.get_visible())
        self.tree.expand_all()

    def last_page(self):
        if self.document:
            self.visit(self.document.get_n_pages() - 1)

    def visit(self, page):
        if self.document and 0 <= page < self.document.get_n_pages() and page != self.page:
            self.back_stack.append(self.page)
            self.show_page(page - self.page)

    def back(self):
        if self.back_stack:
            self.show_page(self.back_stack.pop() - self.page)

    def follow(self, widget, event):
        if not self.document or event.button != 1:
            return False
        page = self.document.get_page(self.page)
        x = event.x / self.scale
        y = page.get_size()[1] - event.y / self.scale
        for link in page.get_link_mapping():
            rect = link.area
            if rect.x1 <= x <= rect.x2 and rect.y1 <= y <= rect.y2 and link.action:
                action = link.action
                if action.type == self.poppler.ActionType.URI:
                    uri = action.uri.uri
                    if uri and uri.startswith(("https://", "http://")):
                        self.launch("Explorer", uri)
                else:
                    self.visit(self.destination(action))
                return True
        return False

    def can_discard(self):
        return not self.changed or alert(self, "Discard unsaved form changes?", "pdf",
                                          [("Cancel", 0), ("Discard", 1)], 0) == 1

    def copy_text(self):
        if self.document:
            text = self.document.get_page(self.page).get_text() or ""
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)

    def save_copy(self):
        if not self.document:
            return
        path = self.choose_file("Save", self.path.stem + " copy.pdf")
        if path:
            try:
                with tempfile.TemporaryDirectory(dir=path.parent) as work:
                    result = Path(work) / "copy.pdf"
                    if not self.document.save(result.as_uri()):
                        raise ValueError("Could not save this document.")
                    result.replace(path)
                self.changed = False
                self.status.set_text("Saved " + str(path))
            except (GLib.Error, OSError, ValueError) as exc:
                error(self, exc)

    def field_control(self, field):
        kind = field.get_field_type()
        types = self.poppler.FormFieldType
        if kind == types.TEXT:
            widget = Gtk.Entry(text=field.text_get_text() or "", visibility=not field.text_is_password())
            widget.set_max_length(max(0, field.text_get_max_len()))
            return widget, lambda: field.text_set_text(widget.get_text())
        if kind == types.BUTTON and field.button_get_button_type() != self.poppler.FormButtonType.PUSH:
            widget = Gtk.CheckButton(active=field.button_get_state())
            return widget, lambda: field.button_set_state(widget.get_active())
        if kind == types.CHOICE and not field.choice_can_select_multiple():
            widget = Gtk.ComboBoxText()
            for index in range(field.choice_get_n_items()):
                widget.append_text(field.choice_get_item(index) or "")
                if field.choice_is_item_selected(index):
                    widget.set_active(index)
            def apply_choice():
                if widget.get_active() >= 0:
                    field.choice_select_item(widget.get_active())
            return widget, apply_choice

    def fill(self):
        if not self.document:
            return
        changes = []
        grid = Gtk.Grid(border_width=12, column_spacing=12, row_spacing=9)
        for mapping in self.document.get_page(self.page).get_form_field_mapping():
            field = mapping.field
            if field.is_read_only():
                continue
            control = self.field_control(field)
            if control:
                widget, apply_change = control
                name = field.get_alternate_ui_name() or field.get_name() or "Field"
                grid.attach(Gtk.Label(label=name, xalign=1, wrap=True), 0, len(changes), 1, 1)
                grid.attach(widget, 1, len(changes), 1, 1)
                changes.append(apply_change)
        if not changes:
            return self.status.set_text("No editable fields on this page")
        dialog = Gtk.Dialog(title="Fill Form", transient_for=self)
        dialog.set_default_size(480, 320)
        append(dialog.get_content_area(), scroll(grid))
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            for change in changes:
                change()
            self.changed = True
            self.canvas.queue_draw()
            self.status.set_text("Form updated. Choose Save a Copy to keep changes.")
        dialog.destroy()

    def show_page(self, offset=0):
        if not self.document:
            return
        count = self.document.get_n_pages()
        if offset:
            self.matches.clear()
            self.match_index = -1
        self.page = min(count - 1, max(0, self.page + offset))
        self.number.set_text(str(self.page + 1))
        self.status.set_text(f"Page {self.page + 1} of {count}    •    {self.scale:.0%}")
        w, h = self.document.get_page(self.page).get_size()
        self.canvas.set_size_request(int(w * self.scale), int(h * self.scale))
        self.scroll.get_vadjustment().set_value(0)
        self.canvas.queue_draw()

    def draw(self, widget, context):
        if self.document:
            context.set_source_rgb(1, 1, 1)
            context.paint()
            context.scale(self.scale, self.scale)
            page = self.document.get_page(self.page)
            page.render(context)
            for index, rect in enumerate(self.matches):
                context.set_source_rgba(1, .5 if index == self.match_index else .9, 0, .45)
                context.rectangle(rect.x1, page.get_size()[1] - rect.y2,
                                  rect.x2 - rect.x1, rect.y2 - rect.y1)
                context.fill()

    def jump(self, *_):
        if self.number.get_text().isdecimal():
            self.show_page(int(self.number.get_text()) - self.page - 1)

    def zoom(self, factor):
        self.scale = max(.1, min(5, self.scale * factor))
        self.show_page()

    def fit(self):
        if self.document:
            w, _ = self.document.get_page(self.page).get_size()
            self.zoom((self.scroll.get_allocated_width() - 22) / (self.scale * w))

    def find(self, entry):
        if not self.document or not entry.get_text():
            return
        query = entry.get_text()
        if query == self.query and self.match_index + 1 < len(self.matches):
            self.match_index += 1
        else:
            count = self.document.get_n_pages()
            start = 1 if query == self.query and self.matches else 0
            self.query = query
            self.matches.clear()
            self.match_index = -1
            for step in range(start, count + start):
                number = (self.page + step) % count
                matches = self.document.get_page(number).find_text(query)
                if matches:
                    self.visit(number)
                    self.matches = matches
                    self.match_index = 0
                    break
        self.canvas.queue_draw()
        if not self.matches:
            self.status.set_text("No matching page")
            return
        rect = self.matches[self.match_index]
        height = self.document.get_page(self.page).get_size()[1]
        self.scroll.get_vadjustment().set_value(max(0, (height - rect.y2) * self.scale - 50))
        self.status.set_text(f"Page {self.page + 1}    •    Match {self.match_index+1} of {len(self.matches)} on page")

    def print_pdf(self):
        if self.document:
            job = Gtk.PrintOperation()
            job.set_n_pages(self.document.get_n_pages())
            def render(job, context, index):
                page = self.document.get_page(index)
                width, height = page.get_size()
                scale = min(context.get_width()/width, context.get_height()/height)
                c = context.get_cairo_context()
                c.scale(scale, scale)
                page.render_for_printing(c)
            job.connect("draw-page", render)
            job.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)


class Player(AppWindow):
    def __init__(self, key, path):
        super().__init__(key)
        gi.require_version("Gst", "1.0")
        gi.require_version("GstVideo", "1.0")
        from gi.repository import Gst, GstVideo
        Gst.init(None)
        self.gst = Gst
        self.options = dict(movie.DEFAULTS)
        self.preview_dir = None
        self.player = Gst.ElementFactory.make("playbin")
        if not self.player:
            raise ValueError("Install GStreamer playback plugins.")
        self.bus_watch = self.player.get_bus()
        self.bus_watch.add_signal_watch()
        self.watch_id = self.bus_watch.connect("message", self.message)
        self.playing = False
        self.current = None
        self.tool("Import" if key == "iMovie" else "Open", self.add_files)
        self.tool("◀◀", lambda: self.skip(-1))
        self.play_btn = self.tool("Play", self.toggle)
        self.tool("▶▶", lambda: self.skip(1))
        self.tool("Stop", self.stop)
        self.tool("Remove", self.remove_item)
        if key == "DVDPlayer":
            self.tool("Play Disc", self.disc)
            self.tool("Root Menu", lambda: self.navigate_disc("MENU3"))
            buttons = [("Title Menu", None, "MENU2"), ("Root Menu", None, "MENU3"),
                       ("Chapters", None, "MENU7"), ("Audio", None, "MENU5"),
                       ("Subtitles", None, "MENU4"), ("Next Angle", None, "NEXT_ANGLE"),
                       ("Up", "Up", "UP"), ("Down", "Down", "DOWN"),
                       ("Left", "Left", "LEFT"), ("Right", "Right", "RIGHT"),
                       ("Select", "Return", "ACTIVATE")]
            self.menu("Disc", [(title, key, lambda name=name: self.navigate_disc(name))
                               for title, key, name in buttons])
        if key == "iMovie":
            self.tool("Trim", self.trim)
            self.tool("Split", self.split_clip)
            self.tool("Effects…", self.clip_settings)
            self.tool("Export", self.export)
            self.menu("Project", [("Project Settings…", None, lambda: movie.edit(self)),
                                  ("Clip Settings…", "<Control>i", self.clip_settings),
                                  ("Voiceover…", None, lambda: movie.voiceover(self)),
                                  ("Render Preview", "<Control>r", self.render_preview),
                                  ("Import from DV Camera…", None, self.capture_dv),
                                  ("Export Movie…", "<Control>e", self.export),
                                  ("Export QuickTime…", None, lambda: self.export("QuickTime")),
                                  ("Export PAL DV…", None, lambda: self.export("PAL DV")),
                                  ("Export NTSC DV…", None, lambda: self.export("NTSC DV"))])
        volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, .02)
        volume.set_draw_value(False)
        volume.set_value(.7)
        volume.set_size_request(85, -1)
        self.player.set_property("volume", .7)
        self.volume = volume
        volume.connect("value-changed", self.change_volume)
        append(self.tools, volume)
        self.video = None
        if key != "iTunes":
            self.video = Gtk.DrawingArea()
            self.video.set_size_request(420, 230)
            append(self.body, self.video)
            sink = Gst.ElementFactory.make("ximagesink")
            if not sink:
                raise ValueError("Install the GStreamer X11 video output plugin.")
            self.player.set_property("video-sink", sink)
            self.video.connect("realize", lambda w: GstVideo.VideoOverlay.set_window_handle(
                sink, w.get_window().get_xid()))
            self.set_default_size(760, 552)
        self.seek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.seek.set_draw_value(False)
        self.seek.connect("change-value", self.seek_to)
        self.body.add(self.seek)
        self.list, self.model = self.track_table()
        self.list.set_reorderable(True)
        for header in self.list.get_columns():
            header.set_sort_column_id(-1)
        self.list.connect("row-activated", lambda _, row, col: self.play(self.model[row][-1]))
        self.library = data_dir() / (key + ".json")
        if key == "iMovie" and self.library.exists():
            self.load(self.library)
        pane = scroll(self.list)
        pane.set_size_request(-1, 104)
        self.make_library(pane)
        noun = "Project" if key == "iMovie" else "Playlist"
        self.file_menu(("Add Files…", "<Control>o", self.add_files),
                       (f"Open {noun}…", None, self.open_list),
                       (f"Save {noun}…", "<Control>s", self.save_list))
        playback = [("Play or Pause", "space", self.toggle),
                    ("Next", "<Control>Right", lambda: self.skip(1)),
                    ("Previous", "<Control>Left", lambda: self.skip(-1)),
                    ("Full Screen", "F11", self.fullscreen_toggle)]
        if key in ("QuickTime", "iTunes"):
            playback.append(("Open Stream…", "<Control>l", self.open_stream))
        self.menu("Playback", playback)
        self.connect("destroy", self.shutdown)
        GLib.timeout_add(300, self.update)
        if path:
            self.add_path(path)
            GLib.idle_add(self.play, self.model[-1][-1])
        self.status.set_text("Double-click a track to play. Drag rows to reorder.")

    def change_volume(self, widget):
        self.player.set_property("volume", widget.get_value())

    def track_table(self):
        return table("Clip", "Start", "End")

    def make_library(self, pane):
        append(self.body, pane)

    def add_path(self, path, start=0, end=0, *settings):
        if self.key == "iMovie" and path.suffix.casefold() in photos.SUFFIXES and not end:
            end = start + 5
        item = [str(path.absolute()), start, end, *settings]
        self.model.append((path.name, str(start), str(end) if end else "Full", item))

    def add_files(self):
        for path in self.choose_file(multiple=True):
            self.add_path(path)

    def remove_item(self):
        _, row = self.list.get_selection().get_selected()
        if row:
            if self.model[row][-1] is self.current:
                self.stop()
            self.model.remove(row)

    def load(self, path):
        items = json.loads(path.read_text())
        options = dict(movie.DEFAULTS)
        if self.key == "iMovie" and isinstance(items, dict):
            options = movie.settings(items.get("options", {}))
            items = items.get("clips", [])
        parsed = []
        for name, start, end, *extra in items:
            if extra:
                if self.key != "iMovie" or len(extra) > 1:
                    raise ValueError("Unexpected clip settings.")
                extra = [movie.clip_settings(extra[0])]
            start, end = float(start), float(end)
            if not math.isfinite(start) or not math.isfinite(end) or start < 0 or (end and end <= start):
                raise ValueError("The playlist contains an invalid clip range.")
            parsed.append((Path(name), start, end, *extra))
        self.options = options
        self.model.clear()
        for item in parsed:
            self.add_path(*item)

    def open_list(self):
        path = self.choose_file()
        if path:
            self.stop()
            try:
                self.load(path)
            except (OSError, ValueError, TypeError) as exc:
                error(self, exc)

    def save_list(self):
        path = self.choose_file("Save", self.key + ".json")
        if path:
            path.write_text(self.project_data())

    def project_data(self):
        clips = [r[-1] for r in self.model]
        if self.key == "iMovie":
            return json.dumps({"clips": clips, "options": self.options})
        return json.dumps(clips)

    def navigate_disc(self, command):
        from gi.repository import GstVideo
        event = GstVideo.Navigation.event_new_command(getattr(GstVideo.NavigationCommand, command))
        if not self.player.send_event(event):
            self.status.set_text("This disc command is unavailable.")

    def render_preview(self):
        if not self.preview_dir:
            self.preview_dir = tempfile.TemporaryDirectory()
        path = Path(self.preview_dir.name) / "Preview.mp4"
        clips = [r[-1][:] for r in self.model]
        options = self.options.copy()
        self.work(lambda: export_movie(clips, path, options),
                  lambda result: self.play([str(result), 0, 0]), "Rendering preview…")

    def open_stream(self):
        from urllib.parse import urlsplit
        dialog = Gtk.Dialog(title="Open Stream", transient_for=self)
        address = Gtk.Entry(width_chars=45, activates_default=True, margin=14,
                            placeholder_text="https://…")
        dialog.get_content_area().add(address)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Play", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            url = address.get_text().strip()
            try:
                parts = urlsplit(url)
                if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
                    raise ValueError("Enter an HTTP or HTTPS media address without account details.")
                self.play([url, 0, 0])
            except ValueError as exc:
                error(dialog, exc)
        dialog.destroy()

    def play(self, item):
        self.stop()
        self.current = item
        if item[0].startswith(("http://", "https://", "dvd://")):
            uri = item[0]
        else:
            uri = Path(item[0]).as_uri()
        self.player.set_property("uri", uri)
        self.player.set_state(self.gst.State.PLAYING)
        self.playing = True
        self.play_btn.set_label("Pause")
        self.pending_seek = item[1]

    def disc(self):
        self.play(["dvd://", 0, 0])

    def toggle(self):
        if not self.current:
            if len(self.model):
                self.play(selected(self.list) or self.model[0][-1])
            else:
                self.add_files()
            return
        self.playing = not self.playing
        self.player.set_state(self.gst.State.PLAYING if self.playing else self.gst.State.PAUSED)
        self.play_btn.set_label("Pause" if self.playing else "Play")

    def skip(self, offset):
        index = next((i for i, row in enumerate(self.model) if row[-1] is self.current), -1)
        if 0 <= index + offset < len(self.model):
            self.play(self.model[index + offset][-1])
        else:
            self.stop()

    def stop(self):
        self.player.set_state(self.gst.State.NULL)
        self.playing = False
        self.current = None
        self.play_btn.set_label("Play")

    def shutdown(self, *_):
        self.bus_watch.disconnect(self.watch_id)
        self.bus_watch.remove_signal_watch()
        self.stop()
        if self.key == "iMovie":
            self.library.write_text(self.project_data())
            if self.preview_dir:
                self.preview_dir.cleanup()

    def fullscreen_toggle(self):
        if self.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
            self.unfullscreen()
        else:
            self.fullscreen()

    def message(self, bus, message):
        if message.type == self.gst.MessageType.EOS:
            self.finished_track()
        elif message.type == self.gst.MessageType.ERROR:
            failure, _ = message.parse_error()
            self.stop()
            self.status.set_text(failure.message)
        elif message.type == self.gst.MessageType.ASYNC_DONE and self.current and self.pending_seek:
            target = self.pending_seek
            self.pending_seek = 0
            self.seek_to(None, None, target)

    def finished_track(self):
        if self.current and any(row[-1] is self.current for row in self.model):
            self.skip(1)
        else:
            self.stop()

    def seek_to(self, widget, action, value):
        self.player.seek_simple(self.gst.Format.TIME, self.gst.SeekFlags.FLUSH, int(value*self.gst.SECOND))
        return True

    def update(self):
        if self.current:
            _, duration = self.player.query_duration(self.gst.Format.TIME)
            _, position = self.player.query_position(self.gst.Format.TIME)
            pos, total = position / self.gst.SECOND, duration / self.gst.SECOND
            if total > 0:
                self.seek.set_range(0, total)
                self.seek.set_value(pos)
                self.status.set_text(f"{Path(self.current[0]).name}    {pos:.1f} / {total:.1f} s")
            if self.current[2] and pos >= self.current[2]:
                self.skip(1)
        return True

    def clip_settings(self):
        model, row = self.list.get_selection().get_selected()
        if row is None:
            return error(self, "Select a clip to edit.")
        movie.edit_clip(self, model[row][-1])

    def trim(self):
        model, row = self.list.get_selection().get_selected()
        if not row:
            return error(self, "Select a clip to trim.")
        clip = model[row][3]
        dialog = Gtk.Dialog(title="Trim Clip", transient_for=self)
        fields = []
        for label, value in zip(("Start in seconds", "End in seconds (0 for full length)"), clip[1:]):
            field = Gtk.SpinButton.new_with_range(0, 86400, .1)
            field.set_value(value)
            dialog.get_content_area().add(Gtk.Label(label=label, margin=6))
            dialog.get_content_area().add(field)
            fields.append(field)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            start, end = (f.get_value() for f in fields)
            if end and start >= end:
                error(self, "End must be later than start.")
            else:
                clip[1:3] = [start, end]
                model.set(row, 1, str(start), 2, str(end) if end else "Full")
        dialog.destroy()

    def split_clip(self):
        if not self.current or not any(row[-1] is self.current for row in self.model):
            return error(self, "Play a clip and pause at the point where you want to split it.")
        valid, timestamp = self.player.query_position(self.gst.Format.TIME)
        duration_known, duration = self.player.query_duration(self.gst.Format.TIME)
        point = timestamp / self.gst.SECOND
        name, start, end, *extra = self.current
        if not valid or point <= start or (end and point >= end) or (duration_known and timestamp >= duration):
            return error(self, "Choose a point inside the clip.")
        index = next(i for i, row in enumerate(self.model) if row[-1] is self.current)
        self.stop()
        self.model[index][2] = f"{point:.3f}"
        self.model[index][3] = [name, start, point, *extra]
        self.model.insert(index + 1, (Path(name).name, f"{point:.3f}", str(end) if end else "Full",
                                      [name, point, end, *extra]))
        self.list.set_cursor(index + 1)
        self.status.set_text(f"Split at {point:.3f} seconds")

    def capture_dv(self):
        if not self.gst.ElementFactory.find("dv1394src"):
            return error(self, "Install the GStreamer dv1394src plugin to capture from a FireWire camera.")
        folder = self.choose_file("Save DV Footage", directory=True)
        if not folder:
            return
        self.stop()
        try:
            path = movie.record(self, self.gst, folder, "DV Camera", ".dv",
                                "Start playback on the connected FireWire camera, then choose Record.",
                                "dv1394src")
            if path:
                self.add_path(path)
                self.status.set_text("Imported " + path.name)
        except (OSError, GLib.Error, ValueError) as exc:
            error(self, exc)

    def export(self, format_name="MP4"):
        if len(self.model):
            suffix = {"MP4": ".mp4", "QuickTime": ".mov"}.get(format_name, ".dv")
            path = self.choose_file("Export", "Movie" + suffix)
            clips = [row[3][:] for row in self.model]
            if path:
                options = self.options.copy()
                self.work(lambda: export_movie(clips, path, options, format_name), description="Rendering movie…")


class ImageCapture(AppWindow):
    def __init__(self, source=None, automatic=False):
        super().__init__("ImageCapture")
        self.tool("Choose Source…", self.source)
        self.tool("Import Selected", lambda: self.copy(False))
        self.tool("Import All", lambda: self.copy(True))
        self.tool("Camera…", self.camera)
        self.tool("Scan…", self.scan_document)
        settings = photos.options()
        self.enhance = Gtk.CheckButton(label="Enhance copies", active=settings.get("enhance", False))
        self.tools.add(self.enhance)
        self.list, self.model = table("Photo", "Size")
        self.list.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        self.list.get_selection().connect("changed", self.preview)
        row = Gtk.Paned()
        row.pack1(scroll(self.list), True, False)
        row.set_position(320)
        self.image = Gtk.Image()
        row.pack2(self.image, True, False)
        append(self.body, row)
        self.file_menu(("Choose Source…", "<Control>o", self.source))
        self.menu("Camera", [("Set Automatic Import Folder…", None, self.auto_import),
                             ("Disable Automatic Import", None, self.disable_auto)])
        if source:
            GLib.idle_add(self.source, source, automatic)

    def auto_import(self):
        folder = self.choose_file("Import New Camera Volumes Here", directory=True)
        if folder:
            photos.configure(folder, self.enhance.get_active())
            self.status.set_text("New camera volumes will import into " + str(folder))

    def disable_auto(self):
        photos.configure(None, self.enhance.get_active())
        self.status.set_text("Automatic import disabled")

    def source(self, root=None, automatic=False):
        root = root or self.choose_file("Choose", directory=True)
        if root:
            def fill(items):
                self.model.clear()
                for item in items:
                    self.model.append(item)
                self.status.set_text(f"{len(items)} pictures")
                settings = photos.options()
                if automatic and settings.get("folder") and root.name.casefold() == "dcim":
                    self.import_photos([r[2] for r in items], Path(settings["folder"]))
            self.work(lambda: photos.scan(root), fill)

    def preview(self, selection):
        model, rows = selection.get_selected_rows()
        if rows:
            try:
                self.image.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(model[rows[0]][2]), 280, 260, True))
            except GLib.Error as exc:
                self.status.set_text(exc.message)

    def copy(self, all_items):
        model, rows = self.list.get_selection().get_selected_rows()
        files = [r[2] for r in model] if all_items else [model[row][2] for row in rows]
        if files:
            folder = self.choose_file("Import", directory=True)
            if folder:
                self.import_photos(files, folder)

    def import_photos(self, files, folder):
        enhance = self.enhance.get_active()
        self.work(lambda: photos.import_files(files, folder, enhance), self.status.set_text, "Importing…")

    def camera(self):
        folder = self.choose_file("Import", directory=True)
        if folder:
            self.work(lambda: subprocess.run(["gphoto2", "--skip-existing", "--get-all-files"],
                                             cwd=folder, check=True))

    def scan_document(self):
        target = self.choose_file("Scan", "Scan.png")
        if target:
            def scan():
                result = subprocess.run(["scanimage", "--format=png"], capture_output=True)
                if result.returncode:
                    raise ValueError(result.stderr.decode(errors="replace"))
                target.write_bytes(result.stdout)
                return target
            self.work(scan, lambda path: self.launch("Preview", path), "Scanning…")


def create(key, args):
    path = Path(args[0]) if args else None
    if key == "Reader":
        return Reader(path)
    if key == "iTunes":
        from music import Music
        return Music(path)
    if key == "ImageCapture":
        return ImageCapture(path, args[1:] == ["--camera-mounted"])
    return Player(key, path)
