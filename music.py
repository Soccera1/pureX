"""Music library, user playlists and transport controls."""
from pathlib import Path
from urllib.parse import urlsplit
import os
import random
import shutil
import subprocess
import tempfile

from gi.repository import GLib, Gtk, Pango

from alerts import alert, error
from client import append, button, database, scroll, selected, table
from media import Player


def read_m3u(path):
    entries = []
    title = ""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("#EXTINF:"):
            title = line.partition(",")[2]
        elif line and not line.startswith("#"):
            parsed = urlsplit(line)
            if parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None:
                entries.append((title or parsed.hostname, line))
            elif not parsed.scheme:
                source = path.parent / line
                if source.is_file():
                    entries.append((title or source.stem, source))
            title = ""
    return entries


def copy_playlist(songs, destination):
    destination.mkdir()
    entries = []
    for number, song in enumerate(songs, 1):
        name = f"{number:02d} - {song.name}".replace("\n", " ").replace("\r", " ")
        with song.open("rb") as source, (destination / name).open("xb") as output:
            shutil.copyfileobj(source, output)
        entries.append(name)
    (destination / "Playlist.m3u8").write_text("#EXTM3U\n" + "\n".join(entries) + "\n")
    return destination


def audio_tracks(songs, directory):
    tracks = []
    for index, song in enumerate(songs):
        target = directory / f"{index:02d}.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", song, "-vn",
                        "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", target], check=True)
        tracks.append(target)
    return tracks


def burn_cd(songs):
    with tempfile.TemporaryDirectory() as temp:
        tracks = audio_tracks(songs, Path(temp))
        subprocess.run(["cdrskin", "dev=/dev/cdrom", "-sao", "-audio", "-pad", *tracks], check=True)


def describe(path):
    import mutagen
    try:
        track = mutagen.File(path, easy=True)
    except (OSError, mutagen.MutagenError):
        track = None
    if track is None:
        return path.stem, "", "", ""
    minutes, seconds = divmod(round(track.info.length), 60)
    tags = track.tags or {}

    def label(name, fallback=""):
        values = tags.get(name)
        return str(values[0]) if values else fallback

    return label("title", path.stem), label("artist"), label("album"), f"{minutes}:{seconds:02d}"


class Music(Player):
    def __init__(self, path):
        self.outgoing = None
        self.fade_timer = None
        self.mix = 1
        super().__init__("iTunes", None)
        self.db.execute("CREATE TABLE IF NOT EXISTS stations(url TEXT PRIMARY KEY, name TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS playback(name TEXT PRIMARY KEY, seconds REAL)")
        row = self.db.execute("SELECT seconds FROM playback WHERE name='fade'").fetchone()
        self.crossfade = row[0] if row else 0
        self.set_default_size(790, 468)
        self.set_name("music")
        self.equalizer = self.gst.ElementFactory.make("equalizer-10bands")
        if self.equalizer:
            self.player.set_property("audio-filter", self.equalizer)
            self.db.execute("CREATE TABLE IF NOT EXISTS equalizer(band TEXT PRIMARY KEY, gain REAL)")
            for band, gain in self.db.execute("SELECT band,gain FROM equalizer"):
                self.equalizer.set_property(band, gain)
        self.menu("Library", [("New Playlist…", "<Control>n", self.new_list),
                              ("Add Folder…", None, self.add_folder),
                              ("Add Song to Playlist…", None, self.add_to_playlist),
                              ("Internet Radio…", None, self.radio),
                              ("Import M3U…", None, self.import_m3u),
                              ("Export M3U…", None, self.export_m3u),
                              ("Equalizer…", "<Control>e", self.adjust_equalizer),
                              ("Crossfade Playback…", None, self.adjust_fade),
                              ("Copy Playlist to Device…", None, self.copy_device),
                              ("Import Audio CD…", None, self.import_cd),
                              ("Burn Audio CD…", None, self.burn),
                              ("Create MP3 Disc…", None, self.mp3_disc),
                              ("Delete Playlist…", None, self.delete_list)])
        if path:
            self.add_path(path)
            self.play(next(row[-1] for row in self.model if row[-1][0] == str(path.absolute())))

    def track_table(self):
        return table("Song Name", "Artist", "Album", "Time")

    def add_to_playlist(self):
        item = selected(self.list)
        if not item:
            return error(self, "Select a song first.")
        lists = [name for name, in self.db.execute("SELECT name FROM playlists ORDER BY name")]
        if not lists:
            return error(self, "Create a playlist first.")
        dialog = Gtk.Dialog(title="Add Song to Playlist", transient_for=self)
        picker = Gtk.ComboBoxText(margin=10)
        for name in lists:
            picker.append_text(name)
        picker.set_active(0)
        dialog.get_content_area().add(picker)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Add", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            group = picker.get_active_text()
            self.db.execute("INSERT OR IGNORE INTO songs SELECT ?,?,COALESCE(MAX(position)+1,0) "
                            "FROM songs WHERE list_name=?", (group, item[0], group))
            self.status.set_text("In playlist " + group)
        dialog.destroy()

    def radio(self):
        dialog = Gtk.Dialog(title="Internet Radio", transient_for=self)
        dialog.set_default_size(540, 340)
        box = dialog.get_content_area()
        box.set_border_width(10)
        box.set_spacing(6)
        stations, model = table("Station", "Stream")
        append(box, scroll(stations))
        title = Gtk.Entry(placeholder_text="Station name")
        url = Gtk.Entry(placeholder_text="HTTP or HTTPS audio stream")
        box.add(title)
        box.add(url)

        def refresh():
            model.clear()
            for name, uri in self.db.execute("SELECT name,url FROM stations ORDER BY name COLLATE NOCASE"):
                model.append((name, uri, uri))

        def save():
            try:
                uri = url.get_text().strip()
                parsed = urlsplit(uri)
                if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
                    raise ValueError("Use an HTTP or HTTPS address without account details.")
                self.db.execute("INSERT OR REPLACE INTO stations VALUES (?,?)",
                                (uri, title.get_text().strip() or parsed.hostname))
                refresh()
            except ValueError as exc:
                error(dialog, exc)

        def remove():
            self.db.execute("DELETE FROM stations WHERE url=?", (selected(stations),))
            refresh()

        row = Gtk.Box(spacing=6)
        row.add(button("Save Station", save))
        row.add(button("Remove", remove))
        box.add(row)
        dialog.add_button("Close", Gtk.ResponseType.CANCEL)
        dialog.add_button("Play", Gtk.ResponseType.OK)
        stations.connect("row-activated", lambda *_: dialog.response(Gtk.ResponseType.OK))
        refresh()
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK and selected(stations):
            self.play([selected(stations), 0, 0])
        dialog.destroy()

    def import_m3u(self):
        path = self.choose_file("Import Playlist")
        if not path:
            return
        try:
            for name, source in read_m3u(path):
                if isinstance(source, Path):
                    self.add_path(source)
                else:
                    self.db.execute("INSERT OR IGNORE INTO stations VALUES (?,?)", (source, name))
            self.status.set_text("Added local songs to this playlist and web streams to Internet Radio.")
        except (OSError, ValueError) as exc:
            error(self, exc)

    def export_m3u(self):
        path = self.choose_file("Export Playlist", "Playlist.m3u8")
        if path:
            try:
                lines = ["#EXTM3U"]
                for row in self.model:
                    name = row[-1][0]
                    if "\n" in name or "\r" in name:
                        raise ValueError("A song filename contains a line break.")
                    lines.append(name)
                path.write_text("\n".join(lines) + "\n")
            except (OSError, ValueError) as exc:
                error(self, exc)

    def adjust_fade(self):
        dialog = Gtk.Dialog(title="Crossfade Playback", transient_for=self)
        box = dialog.get_content_area()
        box.set_border_width(16)
        box.add(Gtk.Label(label="Overlap songs in seconds (0 turns crossfade off)"))
        seconds = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 12, .5)
        seconds.set_value(self.crossfade)
        box.add(seconds)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.OK)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            self.crossfade = seconds.get_value()
            self.db.execute("INSERT OR REPLACE INTO playback VALUES ('fade',?)", (self.crossfade,))
        dialog.destroy()

    def next_song(self):
        if not len(self.model):
            return None
        if self.shuffle.get_active():
            return self.model[random.randrange(len(self.model))][-1]
        for i, row in enumerate(self.model):
            if row[-1] is self.current:
                if i + 1 < len(self.model):
                    return self.model[i + 1][-1]
                if self.repeat.get_active():
                    return self.model[0][-1]
                break
        return None

    def change_volume(self, widget):
        level = widget.get_value()
        self.player.set_property("volume", level * self.mix)
        if self.outgoing:
            self.outgoing.set_property("volume", level * (1 - self.mix))

    def finish_fade(self):
        if self.outgoing:
            self.outgoing.set_state(self.gst.State.NULL)
            self.outgoing = None
            self.mix = 1
            self.change_volume(self.volume)
        if self.fade_timer:
            GLib.source_remove(self.fade_timer)
            self.fade_timer = None

    def stop(self):
        self.finish_fade()
        super().stop()

    def toggle(self):
        super().toggle()
        if self.outgoing:
            self.outgoing.set_state(self.gst.State.PLAYING if self.playing else self.gst.State.PAUSED)

    def seek_to(self, *args):
        self.finish_fade()
        return super().seek_to(*args)

    def new_player(self):
        return self.gst.ElementFactory.make("playbin")

    def begin_fade(self, song, seconds):
        incoming = self.new_player()
        if self.equalizer:
            equalizer = self.gst.ElementFactory.make("equalizer-10bands")
            for index in range(10):
                band = f"band{index}"
                equalizer.set_property(band, self.equalizer.get_property(band))
            incoming.set_property("audio-filter", equalizer)
            self.equalizer = equalizer
        self.outgoing = self.player
        self.bus_watch.disconnect(self.watch_id)
        self.bus_watch.remove_signal_watch()
        self.player = incoming
        self.bus_watch = incoming.get_bus()
        self.bus_watch.add_signal_watch()
        self.watch_id = self.bus_watch.connect("message", self.message)
        self.current = song
        self.mix = 0
        self.change_volume(self.volume)
        incoming.set_property("uri", Path(song[0]).as_uri())
        incoming.set_state(self.gst.State.PLAYING)

        def advance():
            valid, position = incoming.query_position(self.gst.Format.TIME)
            if valid:
                self.mix = min(1, max(0, position / self.gst.SECOND / seconds))
                self.change_volume(self.volume)
            if self.mix >= 1:
                self.fade_timer = None
                self.finish_fade()
                return False
            return True

        self.fade_timer = GLib.timeout_add(40, advance)

    def adjust_equalizer(self):
        if not self.equalizer:
            return error(self, "Install the GStreamer equalizer plugin.")
        dialog = Gtk.Dialog(title="Equalizer", transient_for=self)
        grid = Gtk.Grid(column_spacing=8, border_width=12)
        dialog.get_content_area().add(grid)
        sliders = []
        def changed(scale, band):
            value = scale.get_value()
            self.equalizer.set_property(band, value)
            self.db.execute("INSERT OR REPLACE INTO equalizer VALUES (?,?)", (band, value))
        for index, hz in enumerate("29 59 119 237 474 947 1.9k 3.8k 7.5k 15k".split()):
            band = f"band{index}"
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -24, 12, 1)
            scale.set_inverted(True)
            scale.set_size_request(40, 160)
            scale.set_value(self.equalizer.get_property(band))
            scale.connect("value-changed", changed, band)
            sliders.append(scale)
            grid.attach(scale, index, 0, 1, 1)
            grid.attach(Gtk.Label(label=hz), index, 1, 1, 1)
        dialog.add_button("Flat", Gtk.ResponseType.APPLY)
        dialog.add_button("Done", Gtk.ResponseType.OK)
        dialog.show_all()
        while dialog.run() == Gtk.ResponseType.APPLY:
            for slider in sliders:
                slider.set_value(0)
        dialog.destroy()

    def copy_device(self):
        songs = [Path(row[-1][0]) for row in self.model]
        if not songs:
            return error(self, "Choose a playlist with songs first.")
        folder = self.choose_file("Choose Destination", directory=True)
        if folder:
            destination = folder / ("PureX - " + self.source.replace("/", "-"))
            self.work(lambda: copy_playlist(songs, destination),
                      lambda path: self.status.set_text("Copied to " + str(path)), "Copying playlist…")

    def import_cd(self):
        folder = self.choose_file("Choose Music Folder", directory=True)
        if folder:
            def rip():
                album = Path(tempfile.mkdtemp(prefix="Audio CD ", dir=folder))
                subprocess.run(["cdparanoia", "-B"], cwd=album, check=True)
                return sorted(album.glob("*.wav"))
            self.work(rip, self.import_paths, "Importing CD…")

    def mp3_disc(self):
        from optical import mp3_disc
        songs = [Path(row[-1][0]) for row in self.model]
        if not songs:
            return error(self, "Choose a playlist containing songs.")
        buttons = [("Cancel", 0), ("Save Image…", 1)]
        if os.environ.get("PUREX_PREVIEW") != "1":
            buttons.append(("Burn", 2))
        response = alert(self, f"Create an MP3 disc with {len(songs)} tracks? Burning writes permanently "
                         "to blank media in /dev/cdrom.", "disc", buttons, 0)
        if response not in (1, 2):
            return
        target = self.choose_file("Save", "Music.iso") if response == 1 else None
        if target or response == 2:
            self.work(lambda: mp3_disc(songs, target), description="Preparing MP3 disc…")

    def burn(self):
        songs = [Path(row[-1][0]) for row in self.model]
        if os.environ.get("PUREX_PREVIEW") == "1":
            return error(self, "Disc writing is disabled in preview.")
        if not 1 <= len(songs) <= 99:
            return error(self, "Choose a playlist containing 1 to 99 tracks.")
        message = f"Write {len(songs)} tracks to a blank CD in /dev/cdrom? This cannot be undone."
        if alert(self, message, "disc", [("Cancel", 0), ("Burn", 1)], 0) == 1:
            self.work(lambda: burn_cd(songs), description="Preparing and writing audio CD…")

    def make_library(self, pane):
        self.db = database("music")
        self.db.execute("CREATE TABLE IF NOT EXISTS tracks(path TEXT PRIMARY KEY, title, artist, album, length)")
        self.db.execute("CREATE TABLE IF NOT EXISTS playlists(name TEXT PRIMARY KEY)")
        self.db.execute("CREATE TABLE IF NOT EXISTS songs(list_name, path, position INTEGER, PRIMARY KEY(list_name,path))")
        self.source = "Library"
        actions = Gtk.Box(spacing=5, border_width=5)
        self.body.pack_end(actions, False, False, 0)
        actions.add(button("+ Playlist", self.new_list))
        self.shuffle = Gtk.ToggleButton(label="Shuffle")
        self.repeat = Gtk.ToggleButton(label="Repeat")
        actions.add(self.shuffle)
        actions.add(self.repeat)
        for index, control in enumerate(self.tools.get_children()):
            if index in (1, 2, 3):
                control.get_style_context().add_class("transport")
                control.set_size_request(44, 44)
                self.tools.reorder_child(control, index - 1)
            elif index == 5:
                self.tools.set_child_packing(control, False, False, 0, Gtk.PackType.START)
        self.display = Gtk.Label(label="iTunes\n0:00", justify=Gtk.Justification.CENTER,
                                 ellipsize=Pango.EllipsizeMode.END, width_chars=15)
        self.display.set_name("music-display")
        append(self.tools, self.display)
        self.tools.reorder_child(self.display, 3)
        self.query = Gtk.SearchEntry(placeholder_text="Find a song", margin=5)
        self.query.connect("search-changed", self.find_song)
        self.query.connect("activate", self.find_song)
        append(actions, self.query)
        split = append(self.body, Gtk.Paned())
        self.sources, self.names = table("Source")
        self.names.append(("Library", "Library"))
        for name, in self.db.execute("SELECT name FROM playlists ORDER BY name"):
            self.names.append((name, name))
        split.pack1(scroll(self.sources), False, False)
        split.set_position(155)
        split.pack2(pane, True, False)
        self.sources.set_cursor(0)
        self.sources.get_selection().connect("changed", self.switch)
        self.load_source()
        self.dirty = False
        self.model.connect("row-deleted", self.reordered)
        self.model.connect("rows-reordered", self.reordered)
        if self.library.exists() and not len(self.model):
            self.load(self.library)

    def reordered(self, *_):
        self.dirty = True

    def load_source(self):
        self.model.clear()
        for row in self.db.execute(
                "SELECT title,artist,album,length,path FROM songs JOIN tracks USING(path) "
                "WHERE list_name=? ORDER BY position", (self.source,)):
            self.model.append((*row[:4], [row[4], 0, 0]))
        self.dirty = False
        self.status.set_text(f"{self.source}    •    {len(self.model)} songs")

    def save_order(self):
        if self.dirty:
            self.db.executemany("UPDATE songs SET position=? WHERE list_name=? AND path=?",
                                ((i, self.source, row[-1][0]) for i, row in enumerate(self.model)))
            self.dirty = False

    def switch(self, *_):
        name = selected(self.sources)
        if name and name != self.source:
            self.save_order()
            self.stop()
            self.source = name
            self.load_source()

    def new_list(self):
        dialog = Gtk.Dialog(title="New Playlist", transient_for=self)
        entry = Gtk.Entry(placeholder_text="Name", margin=12, activates_default=True)
        dialog.get_content_area().add(entry)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Create", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        result = dialog.run()
        name = entry.get_text().strip()
        dialog.destroy()
        if result == Gtk.ResponseType.OK and name:
            if any(row[0].casefold() == name.casefold() for row in self.names):
                return error(self, "Choose another name.")
            self.db.execute("INSERT INTO playlists VALUES (?)", (name,))
            item = self.names.append((name, name))
            self.sources.get_selection().select_iter(item)

    def delete_list(self):
        if self.source == "Library":
            return
        if alert(self, f"Delete playlist {self.source}? Songs remain in the library.", "music",
                 [("Cancel", 0), ("Delete", 1)], 0) == 1:
            name = self.source
            model, row = self.sources.get_selection().get_selected()
            self.sources.set_cursor(0)
            self.db.execute("DELETE FROM songs WHERE list_name=?", (name,))
            self.db.execute("DELETE FROM playlists WHERE name=?", (name,))
            model.remove(row)

    def find_song(self, entry):
        term = entry.get_text().casefold()
        if not term:
            return
        matches = [i for i, row in enumerate(self.model) if term in " ".join(row[:3]).casefold()]
        if matches:
            cursor = self.list.get_cursor()[0]
            current = cursor.get_indices()[0] if cursor else -1
            self.list.set_cursor(next((i for i in matches if i > current), matches[0]))
        self.status.set_text(f"{len(matches)} matches")

    def update(self):
        super().update()
        if self.current:
            if self.playing and self.crossfade and not self.outgoing:
                known, duration = self.player.query_duration(self.gst.Format.TIME)
                valid, position = self.player.query_position(self.gst.Format.TIME)
                remaining = (duration - position) / self.gst.SECOND
                if known and valid and position >= duration / 2 and 0 < remaining <= self.crossfade:
                    song = self.next_song()
                    if song:
                        self.begin_fade(song, remaining)
            seconds = int(self.seek.get_value())
            self.display.set_text(f"{Path(self.current[0]).stem}\n{seconds//60}:{seconds%60:02d}")
        else:
            self.display.set_text(f"iTunes\n{len(self.model)} songs")
        return True

    def add_folder(self):
        root = self.choose_file("Add", directory=True)
        if root:
            extensions = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".opus", ".aiff"}
            self.import_paths(path for path in root.rglob("*") if path.suffix.lower() in extensions)

    def add_files(self):
        self.import_paths(self.choose_file(multiple=True))

    def import_paths(self, paths):
        source = self.source
        def store(rows):
            for path, info in rows:
                self.record(source, path, info)
            self.status.set_text(f"Imported {len(rows)} tracks into {source}")
        self.work(lambda: [(p, describe(p)) for p in paths if p.is_file()], store, "Reading music tags…")

    def record(self, source, path, info):
        name = str(path.absolute())
        self.db.execute("INSERT OR REPLACE INTO tracks VALUES (?,?,?,?,?)", (name, *info))
        for group in dict.fromkeys(("Library", source)):
            inserted = self.db.execute(
                "INSERT OR IGNORE INTO songs SELECT ?,?,COALESCE(MAX(position)+1,0) FROM songs WHERE list_name=?",
                (group, name, group))
            if group == self.source and inserted.rowcount:
                self.model.append((*info, [name, 0, 0]))

    def add_path(self, path, start=0, end=0):
        self.record(self.source, path, describe(path))

    def load(self, path):
        import json
        items = json.loads(path.read_text())
        paths = [Path(name) for name, start, end in items]
        for song in paths:
            self.add_path(song)

    def remove_item(self):
        item = selected(self.list)
        if item:
            if self.source == "Library":
                if alert(self, "Remove the song from your library and playlists? The file will stay on disk.",
                         "music", [("Cancel", 0), ("Remove", 1)], 0) != 1:
                    return
                self.db.execute("DELETE FROM songs WHERE path=?", (item[0],))
                self.db.execute("DELETE FROM tracks WHERE path=?", (item[0],))
            else:
                self.db.execute("DELETE FROM songs WHERE path=? AND list_name=?", (item[0], self.source))
            super().remove_item()

    def finished_track(self):
        song = self.next_song()
        if song:
            self.play(song)
        else:
            self.stop()

    def shutdown(self, *_):
        self.save_order()
        super().shutdown()
