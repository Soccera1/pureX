"""File operations shared by Finder and desktop drop targets."""
import os
from pathlib import Path
import shutil
import threading
from urllib.parse import unquote

from gi.repository import Gio, GLib

pending = set()


COMMENT = "user.purex.comment"


def comment(item):
    try:
        return os.getxattr(item, COMMENT, follow_symlinks=False).decode("utf-8", "replace")
    except (OSError, AttributeError):
        return ""


def write_comment(item, value):
    if not hasattr(os, "setxattr"):
        raise OSError("This platform does not support Finder comments.")
    if value:
        os.setxattr(item, COMMENT, value.encode(), follow_symlinks=False)
    elif comment(item):
        os.removexattr(item, COMMENT, follow_symlinks=False)


def copy(source, directory, name=None):
    target = directory / (name or source.name)
    if source.is_dir() and not source.is_symlink():
        if target.resolve().is_relative_to(source.resolve()):
            raise ValueError("A folder cannot be copied into itself.")
        shutil.copytree(source, target, symlinks=True)
    elif source.is_file() or source.is_symlink():
        Gio.File.new_for_path(str(source)).copy(
            Gio.File.new_for_path(str(target)), Gio.FileCopyFlags.NOFOLLOW_SYMLINKS, None, None)
    else:
        raise ValueError("Select a regular file or folder.")


def duplicate(source, alias=False):
    suffix = "" if alias or source.is_dir() else source.suffix
    stem = source.name[:-len(suffix)] if suffix else source.name
    base = stem + (" alias" if alias else " copy")
    number = 1
    while True:
        name = base + (f" {number}" if number > 1 else "") + suffix
        target = source.with_name(name)
        if not target.exists() and not target.is_symlink():
            break
        number += 1
    if alias:
        target.symlink_to(source.name)
    else:
        copy(source, source.parent, name)
    return target


def background(operation, finished):
    token = object()
    pending.add(token)

    def complete(message):
        pending.discard(token)
        finished(message)

    def worker():
        try:
            operation()
        except (ValueError, GLib.Error, OSError, RuntimeError) as exc:
            GLib.idle_add(complete, str(exc))
        else:
            GLib.idle_add(complete, None)
    threading.Thread(target=worker, daemon=True).start()


def metadata(item):
    return item.parent.parent / "info" / (item.name + ".trashinfo")


def restore(item):
    info = metadata(item)
    key = GLib.KeyFile()
    key.load_from_file(str(info), GLib.KeyFileFlags.NONE)
    target = Path(unquote(key.get_string("Trash Info", "Path"), errors="strict"))
    if not target.is_absolute() or ".." in target.parts:
        raise ValueError("This item has no valid original location.")
    Gio.File.new_for_path(str(item)).move(
        Gio.File.new_for_path(str(target)), Gio.FileCopyFlags.NOFOLLOW_SYMLINKS, None, None)
    info.unlink()


def empty(items):
    for item in items:
        if item.is_symlink() or not item.is_dir():
            item.unlink()
        else:
            shutil.rmtree(item)
        metadata(item).unlink(missing_ok=True)
