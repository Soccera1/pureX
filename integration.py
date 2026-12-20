"""Expose the bundled clients to application launchers only inside PureX."""
import os
from pathlib import Path
import sys
from gi.repository import Gio, GLib
from catalog import APPS


def command_arg(path):
    escaped = str(path).replace("%", "%%")
    for char in ('\\', '"', '`', '$'):
        escaped = escaped.replace(char, '\\' + char)
    return '"' + escaped + '"'


def prepare(profile):
    data = profile / "share"
    apps = data / "applications"
    apps.mkdir(parents=True)
    base = Path(__file__).resolve().parent
    # Constrain GTK styling to clients launched from this login.
    theme = data / "themes/PureX/gtk-3.0"
    theme.mkdir(parents=True)
    (theme / "gtk.css").write_text(
        '@import url("resource:///org/gtk/libgtk/theme/Adwaita/gtk-contained.css");\n'
        + (base / "style.css").read_text())
    config = profile / "config/gtk-3.0"
    config.mkdir(parents=True)
    (config / "settings.ini").write_text("[Settings]\ngtk-theme-name=PureX\n")
    dirs = os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg"
    os.environ["XDG_CONFIG_DIRS"] = str(config.parent) + ":" + dirs
    associations = {}
    for key in ["Finder", *APPS]:
        if key == "Finder":
            name, types = "Finder", ("inode/directory",)
            script, args = "integration.py", "%U"
            image = "system-file-manager"
        else:
            app = APPS[key]
            name, types = app.title, app.types
            script = "applications.py"
            args = key + (" %u" if key in ("Mail", "Explorer") else " %f" if types else "")
            image = str(data / f"{key}.png")
            from art import icon
            icon(app.icon, 64).savev(image, "png", [], [])
        file = GLib.KeyFile()
        for field, value in {
            "Type": "Application",
            "Name": name,
            "Icon": image,
            "Exec": f"{command_arg(sys.executable)} -B {command_arg(base / script)} {args}",
            "Categories": "Utility;",
            "StartupWMClass": "PureX" + key,
        }.items():
            file.set_string("Desktop Entry", field, value)
        filename = f"purex-{key.lower()}.desktop"
        if types:
            file.set_string("Desktop Entry", "MimeType", ";".join(types) + ";")
            for kind in types:
                associations[kind] = filename
        file.save_to_file(str(apps / filename))
    entries = "".join(f"{kind}={file};\n" for kind, file in associations.items())
    (apps / "mimeinfo.cache").write_text("[MIME Cache]\n" + entries)
    (apps / "purex-mimeapps.list").write_text("[Default Applications]\n" + entries)
    previous = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    os.environ["XDG_DATA_DIRS"] = str(data) + ":" + previous


def open_folders(arguments):
    files = [Gio.File.new_for_commandline_arg(arg) for arg in arguments or [str(Path.home())]]
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    bus.call_sync("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                  "org.freedesktop.FileManager1", "ShowFolders",
                  GLib.Variant("(ass)", ([file.get_uri() for file in files], "")),
                  None, Gio.DBusCallFlags.NONE, 5000, None)


if __name__ == "__main__":
    open_folders(sys.argv[1:])
