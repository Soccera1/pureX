"""Data CD and DVD preparation shared by Finder and iTunes."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from gi.repository import Gtk

from alerts import alert, error
from client import append, button, scroll, table
import fileops


def run(command):
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    if result.returncode:
        raise ValueError(result.stderr[-1200:] or result.stdout[-1200:] or "Disc operation failed.")


def graft(path):
    def escape(value):
        return value.replace("\\", "\\\\").replace("=", "\\=")
    return "/" + escape(path.name) + "=" + escape(str(path.absolute()))


def build(files, label, target=None):
    if not files or any(not p.name for p in files):
        raise ValueError("Choose one or more files or folders.")
    if len({p.name.casefold() for p in files}) != len(files):
        raise ValueError("Two items have the same name. Rename one before creating this disc.")
    if target is None and os.environ.get("PUREX_PREVIEW") == "1":
        raise ValueError("Use Save Image during a preview.")
    if target and target.exists():
        raise ValueError("Choose a new image filename.")
    with tempfile.TemporaryDirectory(dir=target.parent if target else None) as work:
        image = Path(work) / "disc.iso"
        if any(image.resolve().is_relative_to(p.resolve()) for p in files):
            raise ValueError("Create the disc outside the selected folders.")
        run(["xorriso", "-as", "mkisofs", "-iso-level", "3", "-J", "-R", "-hfsplus",
             "-V", label or "PureX", "-o", image, "-graft-points", *(graft(p) for p in files)])
        if target:
            os.link(image, target)
        else:
            run(["cdrskin", "dev=/dev/cdrom", "-data", image])


def mp3_disc(songs, target=None):
    with tempfile.TemporaryDirectory() as folder:
        tracks = []
        for index, song in enumerate(songs, 1):
            name = f"{index:03d} {song.stem[:50]}.mp3"
            output = Path(folder) / name
            if song.suffix.lower() == ".mp3":
                shutil.copyfile(song, output)
            elif shutil.which("lame"):
                pcm = Path(folder) / "audio.wav"
                run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", song, "-map", "0:a:0",
                     "-ar", "44100", "-ac", "2", pcm])
                run(["lame", "--silent", "-V2", pcm, output])
            else:
                run(["ffmpeg", "-nostdin", "-v", "error", "-i", song, "-map", "0:a:0",
                     "-c:a", "libmp3lame", "-q:a", "2", output])
            tracks.append(output)
        build(tracks, "Music", target)


def prepare(parent, files):
    dialog = Gtk.Dialog(title="Burn Data CD or DVD", transient_for=parent)
    dialog.set_default_size(540, 355)
    box = dialog.get_content_area()
    box.set_border_width(12)
    box.set_spacing(8)
    title = Gtk.Entry(text="PureX", max_length=30)
    box.add(title)
    view, model = table("Name", "Location")
    append(box, scroll(view))

    def add(path):
        if not any(row[-1] == path for row in model):
            model.append((path.name, str(path.parent), path))

    for path in files:
        add(path)

    def choose(directory):
        mode = Gtk.FileChooserAction.SELECT_FOLDER if directory else Gtk.FileChooserAction.OPEN
        chooser = Gtk.FileChooserDialog(title="Add to Disc", transient_for=dialog, action=mode)
        chooser.set_select_multiple(True)
        chooser.add_button("Cancel", Gtk.ResponseType.CANCEL)
        chooser.add_button("Add", Gtk.ResponseType.OK)
        if chooser.run() == Gtk.ResponseType.OK:
            for path in chooser.get_filenames():
                add(Path(path))
        chooser.destroy()

    def remove():
        _, row = view.get_selection().get_selected()
        if row:
            model.remove(row)

    tools = Gtk.Box(spacing=6)
    tools.add(button("Add Files…", lambda: choose(False)))
    tools.add(button("Add Folders…", lambda: choose(True)))
    tools.add(button("Remove", remove))
    box.add(tools)
    box.add(Gtk.Label(label="Folders include their contents, including hidden files.", xalign=0))
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Save Image…", Gtk.ResponseType.APPLY)
    burn = dialog.add_button("Burn…", Gtk.ResponseType.OK)
    burn.set_sensitive(os.environ.get("PUREX_PREVIEW") != "1")
    dialog.show_all()
    while True:
        response = dialog.run()
        if response not in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY):
            break
        paths = [row[-1] for row in model]
        if not paths:
            error(dialog, "Add files or folders before continuing.")
            continue
        label = title.get_text()
        target = None
        if response == Gtk.ResponseType.APPLY:
            chooser = Gtk.FileChooserDialog(title="Save Disc Image", transient_for=dialog,
                                            action=Gtk.FileChooserAction.SAVE)
            chooser.set_current_name("Disc.iso")
            chooser.add_button("Cancel", Gtk.ResponseType.CANCEL)
            chooser.add_button("Save", Gtk.ResponseType.OK)
            if chooser.run() == Gtk.ResponseType.OK:
                target = Path(chooser.get_filename())
            chooser.destroy()
            if not target:
                continue
        elif alert(dialog, "Write these items to blank media in /dev/cdrom? This cannot be undone.",
                   "disc", [("Cancel", 0), ("Burn", 1)], 0) != 1:
            continue
        parent.status.set_text("Preparing disc…")
        def finished(message):
            parent.finished(message)
            if not message and parent.get_visible():
                parent.status.set_text("Saved " + str(target) if target else "Finished writing disc")
        fileops.background(lambda: build(paths, label, target), finished)
        break
    dialog.destroy()
