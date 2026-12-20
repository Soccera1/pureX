"""Run each application on an isolated X display with local fixtures."""
import os
from email.message import EmailMessage
from email.parser import BytesParser
from email import policy
from pathlib import Path
from unittest.mock import patch
import subprocess
import sys
import tempfile
import time
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cairo
import applications
from catalog import APPS
from gi.repository import GLib, Gtk


def suite():
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, HOME=temp, XDG_DATA_HOME=temp + "/data", XDG_CONFIG_HOME=temp + "/config",
                   XDG_CACHE_HOME=temp + "/cache", PUREX_PREVIEW="1", NO_AT_BRIDGE="1", SHELL="/bin/sh")
        for key in ["Finder", *APPS]:
            child = subprocess.run([sys.executable, "-B", __file__, key], env=env, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=25)
            if child.returncode or "Traceback" in child.stdout or "CRITICAL" in child.stdout:
                raise RuntimeError(f"{key} failed\n{child.stdout}")
        print(f"PureX application checks passed for {len(APPS)} clients")


def wait_until(predicate):
    limit = time.monotonic() + 10
    while not predicate():
        if time.monotonic() > limit:
            raise AssertionError("Timed out waiting for application")
        GLib.MainContext.default().iteration(False)
        time.sleep(.005)


def form_fixture(path):
    # An AcroForm with one text field and an empty page.
    objects = [
        "<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R] /NeedAppearances true "
        "/DA (/Helv 12 Tf 0 g) /DR << /Font << /Helv 5 0 R >> >> >> >>",
        "<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Annots [4 0 R] >>",
        "<< /Type /Annot /Subtype /Widget /FT /Tx /T (Name) /V (Test) /Rect [5 30 180 60] /P 3 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = "%PDF-1.4\n"
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{index} 0 obj\n{obj}\nendobj\n"
    start = len(data)
    data += "xref\n0 6\n0000000000 65535 f \n"
    data += "".join(f"{n:010d} 00000 n \n" for n in offsets)
    data += f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    path.write_text(data)


def test_window(key, window):
    if key == "Explorer":
        wait_until(lambda: window.view.get_title() == "First" and not window.view.is_loading())
        window.favorite()
        window.location.set_text(str(Path.home() / "second.html"))
        window.go()
        wait_until(lambda: window.view.get_title() == "Second" and not window.view.is_loading())
        window.view.go_back()
        wait_until(lambda: window.view.get_title() == "First" and not window.view.is_loading())
        assert window.db.execute("SELECT count(*), sum(favorite) FROM sites").fetchone() == (2, 1)
        archive = Path.home() / "archive.mhtml"
        window.choose_file = lambda *_: archive
        window.save_page()
        wait_until(lambda: archive.exists() and archive.stat().st_size > 0)
        window.library(False)
        assert len(window.links) == 2
        window.library(True)
        assert len(window.links) == 1
        window.hold()
        wait_until(lambda: window.holder.get_title() == "First")
        window.scrap()
        wait_until(lambda: window.sections.get_active() == 2 and len(window.links) == 1)
        assert window.scrap_path(window.links[0][-1]).exists()
        import favorites
        bookmarks = Path.home() / "links.html"
        rows = [("A & B", "https://example.invalid/?a=1&b=2", "Work / Research")]
        favorites.write(bookmarks, rows)
        assert favorites.read(bookmarks) == rows
        window.choose_file = lambda *args, **kwargs: bookmarks
        window.import_favorites()
        window.import_favorites()
        assert len(window.links) == 2
        window.export_favorites()
        assert favorites.read(bookmarks) == rows
        destination = Path.home() / "download.html"
        window.choose_file = lambda *args, **kwargs: destination
        window.view.get_context().download_uri(bookmarks.as_uri())
        wait_until(lambda: len(window.downloads) and not window.downloads[0][-1]["active"])
        assert window.downloads[0][1] == "Finished", window.downloads[0][1]
        assert destination.read_bytes() == bookmarks.read_bytes()
        window.clear_downloads()
        assert not len(window.downloads)
    elif key == "TextEdit":
        import richtext
        buf = window.buffer
        buf.set_text("Hello world")
        buf.select_range(buf.get_start_iter(), buf.get_iter_at_offset(5))
        window.format_text("strong")
        import formatted
        formatted.apply(buf, "font", "DejaVu Sans")
        formatted.apply(buf, "size", "28")
        formatted.apply(buf, "color", "#2255ff")
        converted = richtext.write_rtf(buf)
        assert b"Hello world" in richtext.convert(converted, "rtf", "plain")
        assert formatted.decode(formatted.encode("🍎\\\t{}\n")) == "🍎\\\t{}\n"
        buf.set_text("")
        richtext.read_rtf(buf, converted)
        assert buf.get_text(*buf.get_bounds(), True) == "Hello world"
        assert buf.get_start_iter().has_tag(buf.get_tag_table().lookup("strong"))
        for name in ("font:DejaVu Sans", "size:28", "color:#2255ff"):
            assert buf.get_start_iter().has_tag(buf.get_tag_table().lookup(name))
        assert richtext.replace_all(buf, "world", "worlds", Gtk.TextSearchFlags.TEXT_ONLY) == 1
        printed = Path.home() / "printed.pdf"
        richtext.print_text(window.view, printed)
        assert printed.read_bytes().startswith(b"%PDF")
    elif key == "Reader":
        window.search.set_text("Example")
        window.find(window.search)
        assert window.page == 1 and len(window.matches) == 1
        window.toggle_bookmarks()
        assert window.outline[0][0] == "Second" and window.outline[0][1] == 1
        window.back()
        assert window.page == 0
        window.tree.row_activated(window.outline[0].path, window.tree.get_column(0))
        assert window.page == 1
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 200, 200)
        window.draw(None, cairo.Context(surface))
        assert len(set(surface.get_data())) > 2
        original = Path.home() / "form.pdf"
        saved = Path.home() / "filled.pdf"
        form_fixture(original)
        window.open(original)
        mapping, = window.document.get_page(0).get_form_field_mapping()
        widget, apply_change = window.field_control(mapping.field)
        widget.set_text("PureX")
        apply_change()
        window.choose_file = lambda *_: saved
        window.save_copy()
        window.open(saved)
        mapping, = window.document.get_page(0).get_form_field_mapping()
        assert mapping.field.text_get_text() == "PureX"
    elif key == "Mail":
        import mailservice
        def accept_smtp():
            prompt = next(w for w in Gtk.Window.list_toplevels() if w.get_title() == "Send via smtp.invalid")
            prompt.response(Gtk.ResponseType.OK)
        with patch("mailservice.smtplib.SMTP_SSL") as connection:
            connection.return_value.__enter__.return_value.send_message.return_value = {}
            GLib.idle_add(accept_smtp)
            message = EmailMessage()
            settings = dict(outgoing="smtp.invalid", smtp_user="fixture")
            assert mailservice.send(window, settings, message)
            connection.return_value.__enter__.return_value.send_message.assert_called_once_with(message)
        assert window.model[0][1] == "Incoming"
        assert window.model[0][3] == "Unread"
        window.list.set_cursor(0)
        assert window.model[0][3] == ""
        window.mark("flagged")
        assert "★" in window.model[0][3]
        window.mark("seen", False)
        assert "Unread" in window.model[0][3]
        window.db.execute("INSERT INTO rules VALUES ('Subject','meeting','Meetings')")
        window.store(b"Subject: Monthly Meeting\n\nDetails")
        assert window.db.execute("SELECT count(*) FROM mail WHERE folder='Meetings'").fetchone()[0] == 1
        mailservice.accounts(window.db)
        for name in ("first", "second"):
            mailservice.save_account(window.db, dict(address=name+"@example.invalid", signature=name,
                                                     password="not persisted", outgoing=name+".invalid"))
        profiles = mailservice.accounts(window.db)
        assert len(profiles) == 2 and all("password" not in account for account in profiles.values())
        def accept_account():
            dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_title() == "Account Settings")
            picker = dialog.get_content_area().get_children()[0]
            picker.set_active_id("first@example.invalid")
            dialog.response(Gtk.ResponseType.OK)
        GLib.idle_add(accept_account)
        mailservice.preferences(window, window.db)
        def save_draft():
            dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_title() == "New Message")
            identity = dialog.get_content_area().get_children()[0]
            assert identity.get_active_text() == "first@example.invalid"
            identity.set_active(1)
            dialog.response(Gtk.ResponseType.APPLY)
        GLib.idle_add(save_draft)
        part = EmailMessage()
        part.set_content(b"fixture", maintype="application", subtype="octet-stream")
        part.add_header("Content-Disposition", "attachment", filename="sample.bin")
        window.compose("test@example.invalid", "Local draft", "Test", parts=[part])
        raw, = window.db.execute("SELECT raw FROM mail WHERE folder='Drafts'").fetchone()
        draft = BytesParser(policy=policy.default).parsebytes(raw)
        assert draft["Subject"] == "Local draft"
        assert draft["From"] == "second@example.invalid"
        assert draft.get_body().get_content().strip().endswith("second")
        assert next(draft.iter_attachments()).get_payload(decode=True) == b"fixture"
    elif key == "Terminal":
        def accept_settings():
            dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_title() == "Terminal Settings")
            dialog.response(Gtk.ResponseType.OK)
        GLib.idle_add(accept_settings)
        window.preferences()
        assert window.db.execute("SELECT count(*) FROM settings").fetchone()[0] == 4
        output = Path.home() / "scrollback.txt"
        with patch.object(applications.AppWindow, "choose_file", return_value=output):
            window.save_history()
        assert output.is_file()
    elif key == "Stickies":
        window.buffer.set_text("Remember")
        window.buffer.select_range(*window.buffer.get_bounds())
        window.style("em")
        window.load()
        assert window.buffer.get_start_iter().has_tag(window.buffer.get_tag_table().lookup("em"))
        assert window.db.execute("SELECT text FROM notes").fetchone() == ("Remember",)
    elif key == "AddressBook":
        from organizer import group_members
        window.db.execute("INSERT INTO groups VALUES ('Team')")
        window.groups.append("Team", "Team")
        window.groups.set_active_id("Team")
        window.fields[1].set_text("sample@example.invalid")
        window.fields[0].set_text("Sample")
        window.save()
        assert window.db.execute("SELECT name FROM contacts").fetchone() == ("Sample",)
        assert group_members(window.db, "Team") == ["sample@example.invalid"]
        window.groups.set_active(0)
        assert window.current is None and len(window.model) == 1
    elif key == "Calculator":
        for symbol in "12÷3=":
            window.press(symbol)
        assert window.display.get_text() == "4"
    elif key == "KeyCaps":
        assert window.group.get_active_id() == "keyboard"
        key_button = next(b for b in window.grid if b.get_label() == "a")
        key_button.clicked()
        window.shift.set_active(True)
        next(b for b in window.grid if b.get_label() == "A").clicked()
        assert window.text.get_text() == "aA"
        window.group.set_active_id(str(0x370))
        assert len(window.grid.get_children()) == 96
    elif key == "DigitalColorMeter":
        window.aperture.set_active_id("9")
        window.tick()
        assert window.region and len(window.rgb) == 3
        assert window.value.startswith("#")
        window.hold.set_active(True)
        region = window.region
        window.tick()
        assert window.region is region
    elif key == "Grab":
        window.capture(10)
        wait_until(lambda: window.picture.get_pixbuf() is not None)
        window.selection()
        wait_until(lambda: any(w.get_mapped() and w.get_window_type() == Gtk.WindowType.POPUP
                               for w in Gtk.Window.list_toplevels()))
        subprocess.run(["xdotool", "mousemove", "140", "80", "mousedown", "1",
                        "mousemove", "320", "220", "mouseup", "1"], check=True)
        wait_until(lambda: window.get_visible())
        assert window.picture.get_pixbuf().get_width() == 180
    elif key == "Preview":
        width = window.original.get_width()
        from gi.repository import Gdk
        from types import SimpleNamespace
        window.zoom(1)
        window.select_area(None, SimpleNamespace(type=Gdk.EventType.BUTTON_PRESS, x=2, y=2, button=1))
        window.select_area(None, SimpleNamespace(type=Gdk.EventType.BUTTON_RELEASE, x=122, y=92))
        window.copy_image()
        window.crop()
        assert window.original.get_width() == 120 and window.original.get_height() == 90
        window.step(window.history, window.future)
        assert window.original.get_width() == width
        window.rotate()
        window.flip()
        destination = Path.home() / "export.png"
        window.choose_file = lambda *_: destination
        window.export()
        assert cairo.ImageSurface.create_from_png(str(destination)).get_height() == width
    elif key in ("QuickTime", "iMovie"):
        source = Path.home() / "sample.mp4"
        if not source.exists():
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                            "color=c=blue:s=320x180:d=3", "-pix_fmt", "yuv420p", source], check=True)
        window.add_path(source)
        window.toggle()
        wait_until(lambda: window.player.query_position(window.gst.Format.TIME)[1] > 100_000_000)
        window.toggle()
        assert not window.playing
        if key == "iMovie":
            window.split_clip()
            assert len(window.model) == 2
            assert window.model[0][-1][2] == window.model[1][-1][1] > 0
            import movie

            def respond(title):
                dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_title() == title)
                dialog.response(Gtk.ResponseType.OK)

            GLib.idle_add(respond, "Record Voiceover")
            GLib.timeout_add(600, respond, "Recording")
            track = movie.record_voice(window, window.gst, Path.home(), "audiotestsrc is-live=true")
            assert track.stat().st_size > 1024
            window.model[0][-1].append(dict(effect="Ripple"))
            window.options.update(title="PureX", transition="Dissolve", narration=str(track))
            project = Path.home() / "project.json"
            project.write_text(window.project_data())
            window.load(project)
            assert window.options["title"] == "PureX"
            assert window.options["narration"] == str(track)
            assert window.model[0][-1][3]["effect"] == "Ripple"
        window.stop()
    elif key == "iTunes":
        audio = Path.home() / "audio.wav"
        with wave.open(str(audio), "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(bytes(48000))
        sink = window.gst.ElementFactory.make("fakesink")
        sink.set_property("sync", True)
        window.player.set_property("audio-sink", sink)
        window.names.append(("Favorites", "Favorites"))
        window.sources.set_cursor(1)
        window.add_path(audio)
        window.sources.set_cursor(0)
        window.add_path(audio)
        assert len(window.model) == 1
        window.query.set_text("audio")
        window.find_song(window.query)
        assert window.list.get_cursor()[0] is not None
        def silent_player():
            player = window.gst.ElementFactory.make("playbin")
            sink = window.gst.ElementFactory.make("fakesink")
            sink.set_property("sync", True)
            player.set_property("audio-sink", sink)
            return player

        window.new_player = silent_player
        second = audio.with_name("second.wav")
        second.write_bytes(audio.read_bytes())
        window.add_path(second)
        playlist = Path.home() / "Music.m3u8"
        window.choose_file = lambda *_: playlist
        window.export_m3u()
        assert playlist.read_text().splitlines()[1:] == [str(audio), str(second)]
        with playlist.open("a") as stream:
            stream.write("#EXTINF:-1,Demo\nhttps://example.invalid/audio\n")
        window.import_m3u()
        assert len(window.model) == 2
        assert window.db.execute("SELECT name FROM stations").fetchone()[0] == "Demo"
        window.crossfade = 1.5
        window.toggle()
        wait_until(lambda: window.outgoing is not None and .1 < window.mix < .9)
        window.toggle()
        assert not window.playing
        assert window.current[0] == str(second)
        assert abs(window.player.get_property("volume") + window.outgoing.get_property("volume")
                   - window.volume.get_value()) < .01
        window.toggle()
        wait_until(lambda: window.outgoing is None)
        assert window.mix == 1
        window.stop()


def check_finder():
    from unittest.mock import Mock
    import control
    import session
    from places import Places
    desktop = session.Desktop.__new__(session.Desktop)
    desktop.settings = dict(hide_extensions=True, show_sizes=True)
    desktop.places = Places(desktop)
    desktop.application = Mock()
    folder = Path.home() / "FinderFixture"
    folder.mkdir()
    path = folder / "Text.txt"
    path.write_text("Contents")
    window = session.Finder(folder, desktop)
    assert window.model[0][1] == "Text"
    assert window.model[0][6] == 8
    window.reveal(path)
    window.add_favorites()
    assert desktop.places.items("favorite") == [str(path)]

    def choose():
        dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_title() == "Open With")
        _, picker, remember = dialog.get_content_area().get_children()[:3]
        picker.set_active_id("TextEdit")
        remember.set_active(True)
        dialog.response(Gtk.ResponseType.OK)

    GLib.idle_add(choose)
    window.open_with()
    assert control.read_settings()["handlers"]["text/plain"] == "TextEdit"
    desktop.application.assert_called_once_with("TextEdit", path)
    drop = Mock()
    drop.get_uris.return_value = [path.as_uri(), path.as_uri()]
    desktop.update = Mock(return_value=False)
    desktop.dock_drop(None, None, 0, 0, drop, 0, 0, "Pin")
    assert control.read_settings()["shortcuts"] == [str(path)]
    window.view("columns")
    window.reveal(path)
    assert window.preview.get_children()
    window.destroy()


def check(key):
    sys.argv = ["applications.py", key]
    home = Path.home()
    if key == "Explorer":
        (home / "first.html").write_text("<title>First</title>")
        (home / "second.html").write_text("<title>Second</title>")
        sys.argv.append(str(home / "first.html"))
    elif key == "Mail":
        path = home / "test.eml"
        path.write_text("From: sample@example.invalid\nSubject: Incoming\n\nHello")
        sys.argv.append(path.as_uri())
    elif key == "Reader":
        path = home / "two.pdf"
        with cairo.PDFSurface(str(path), 200, 200) as surface:
            ctx = cairo.Context(surface)
            ctx.show_page()
            ctx.move_to(10, 30)
            ctx.show_text("Example")
            surface.add_outline(cairo.PDF_OUTLINE_ROOT, "Second", "page=2", cairo.PDFOutlineFlags.OPEN)
            ctx.show_page()
        sys.argv.append(str(path))
    elif key == "Preview":
        sys.argv.append("screenshot.png")

    completed = []
    def exercise():
        window = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, applications.Client))
        try:
            assert window.get_mapped()
            test_window(key, window)
            completed.append(key)
        finally:
            window.destroy()
    GLib.timeout_add(450, exercise)
    applications.main()
    assert completed == [key]


if __name__ == "__main__":
    if len(sys.argv) == 1:
        suite()
    elif sys.argv[1] == "Finder":
        check_finder()
    else:
        check(sys.argv[1])
