"""Non-destructive camera import, duplicate detection and optional copies with auto contrast."""
import filecmp
import json
from pathlib import Path
import shutil
import tempfile

from gi.repository import GLib

SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff", ".bmp", ".webp"}


def preferences():
    return Path(GLib.get_user_config_dir()) / "purex" / "capture.json"


def options():
    try:
        config = json.loads(preferences().read_text())
        if isinstance(config, dict):
            return config
    except (OSError, ValueError):
        pass
    return {}


def configure(folder, enhance):
    path = preferences()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    GLib.file_set_contents(str(path), json.dumps(dict(folder=str(folder) if folder else "",
                                                      enhance=enhance)).encode())


def camera_folder(root):
    for name in ("DCIM", "dcim"):
        folder = root / name
        if folder.is_dir() and not folder.is_symlink():
            return folder


def scan(root):
    return [(p.name, GLib.format_size(p.stat().st_size), p) for p in sorted(root.rglob("*"))
            if not p.is_symlink() and p.suffix.lower() in SUFFIXES and p.is_file()]


def enhanced(source, target):
    from PIL import Image, ImageOps
    with Image.open(source) as photo:
        corrected = ImageOps.exif_transpose(photo).convert("RGB")
        ImageOps.autocontrast(corrected, cutoff=1).save(target, format="PNG")


def import_files(files, folder, enhance=False):
    folder.mkdir(parents=True, exist_ok=True)
    imported = 0
    skipped = 0
    for path in files:
        if not path.is_file() or path.is_symlink():
            continue
        target = folder / path.name
        number = 1
        while target.exists() or target.is_symlink():
            if not target.is_symlink() and target.is_file() and filecmp.cmp(path, target, shallow=False):
                break
            number += 1
            target = folder / f"{path.stem} {number}{path.suffix}"
        if target.exists():
            skipped += 1
        else:
            with path.open("rb") as source, target.open("xb") as output:
                shutil.copyfileobj(source, output)
            imported += 1
        if enhance:
            output = target.with_name(target.name + " enhanced.png")
            if not output.exists() and not output.is_symlink():
                with tempfile.TemporaryFile() as preview:
                    enhanced(target, preview)
                    preview.seek(0)
                    with output.open("xb") as stream:
                        shutil.copyfileobj(preview, stream)
    return f"{imported} imported   •   {skipped} already present"
