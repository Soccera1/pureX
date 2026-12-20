"""Image files and removable filesystem operations for Disk Utility."""
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from gi.repository import Gio, GLib, Gtk

from alerts import alert, error
from client import selected

BUS = "org.freedesktop.UDisks2"
ROOT = "/org/freedesktop/UDisks2"


def make_image(path, megabytes):
    if not 16 <= megabytes <= 32768:
        raise ValueError("Choose an image size from 16 to 32768 MiB.")
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        image = Path(work) / "volume.img"
        with image.open("xb") as stream:
            stream.truncate(megabytes * 1024 * 1024)
        subprocess.run(["mkfs.ext4", "-q", "-L", "PureX", image], check=True)
        os.link(image, path)
    return "Created " + str(path)


def check_image(path, repair_to=None):
    if not path.is_file():
        raise ValueError("Choose an ext filesystem image file.")
    if repair_to:
        with repair_to.open("xb") as target, path.open("rb") as source:
            shutil.copyfileobj(source, target)
    command = ["e2fsck", "-f", "-p" if repair_to else "-n", repair_to or path]
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    details = result.stdout + result.stderr
    if result.returncode not in ((0, 1) if repair_to else (0,)):
        raise ValueError(details or "Could not verify this image.")
    return details


@dataclass(frozen=True)
class Volume:
    path: str
    device: str
    uuid: str
    size: int
    mount: str
    kind: str
    writable: bool

    def check_action(self, action):
        if os.environ.get("PUREX_PREVIEW") == "1":
            raise ValueError("Device changes are disabled in preview.")
        if action == "Unmount":
            if not self.mount:
                raise ValueError("This volume is already unmounted.")
        elif self.mount:
            raise ValueError("Unmount the volume first.")
        if action in ("Repair", "Erase") and not self.writable:
            raise ValueError("This volume is read-only.")


def bus_call(path, interface, method, params=None):
    connection = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    result = connection.call_sync(BUS, path, interface, method, params, None,
                                  Gio.DBusCallFlags.NONE, 600000, None)
    return result.unpack()


def removable():
    objects, = bus_call(ROOT, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
    result = {}
    for path, interfaces in objects.items():
        block = interfaces.get(BUS + ".Block")
        fs = interfaces.get(BUS + ".Filesystem")
        if not block or fs is None or block["HintSystem"] or block["HintIgnore"]:
            continue
        drive = objects.get(block["Drive"], {}).get(BUS + ".Drive", {})
        if not drive.get("Removable") and drive.get("ConnectionBus") != "usb":
            continue
        if drive.get("Optical") or not block["IdUUID"]:
            continue
        device = os.fsdecode(bytes(block["Device"]).rstrip(b"\0"))
        mounts = [os.fsdecode(bytes(m).rstrip(b"\0")) for m in fs["MountPoints"]]
        if any(not m.startswith(("/media/", "/run/media/", "/mnt/")) for m in mounts):
            continue
        result[device] = Volume(path, device, block["IdUUID"], block["Size"],
                                mounts[0] if mounts else "", block["IdType"], not block["ReadOnly"])
    return result


def execute(volume, action, kind):
    volume.check_action(action)
    if removable().get(volume.device) != volume:
        raise ValueError("The device changed. Refresh and select it again.")
    if action == "Erase":
        if kind not in ("ext4", "vfat"):
            raise ValueError("Choose an available filesystem.")
        bus_call(volume.path, BUS + ".Block", "Format", GLib.Variant("(sa{sv})", (kind, {})))
        return
    result = bus_call(volume.path, BUS + ".Filesystem", action, GLib.Variant("(a{sv})", ({},)))
    if action in ("Check", "Repair") and not result[0]:
        raise ValueError("The filesystem still needs repair.")


def operate(window, action):
    row = selected(window.view)
    if not row:
        return error(window, "Select a removable volume first.")
    def choose(devices):
        volume = devices.get(row[1])
        if not volume:
            return error(window, "Choose a removable filesystem managed by UDisks.")
        try:
            volume.check_action(action)
        except ValueError as exc:
            return error(window, exc)
        kind = ""
        if action == "Erase":
            dialog = Gtk.Dialog(title="Erase Volume", transient_for=window)
            box = dialog.get_content_area()
            box.set_border_width(14)
            box.set_spacing(8)
            box.add(Gtk.Label(label=f"All files on {volume.device} ({GLib.format_size(volume.size)}) "
                                    f"will be lost.\nType {volume.device} to confirm."))
            format_choice = Gtk.ComboBoxText()
            format_choice.append("ext4", "Linux (ext4)")
            format_choice.append("vfat", "FAT")
            format_choice.set_active(0)
            box.add(format_choice)
            entry = Gtk.Entry()
            box.add(entry)
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            erase = dialog.add_button("Erase", Gtk.ResponseType.OK)
            erase.set_sensitive(False)
            entry.connect("changed", lambda e: erase.set_sensitive(e.get_text() == volume.device))
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
            dialog.show_all()
            accepted = dialog.run() == Gtk.ResponseType.OK and entry.get_text() == volume.device
            kind = format_choice.get_active_id()
            dialog.destroy()
            if not accepted:
                return
        elif action != "Check":
            if alert(window, f"{action} {volume.device}?", "disk", [("Cancel", 0), (action, 1)], 0) != 1:
                return
        def done(_):
            window.refresh()
            alert(window, f"{action} completed for {volume.device}.", "disk", [("OK", 1)], 1)
        window.work(lambda: execute(volume, action, kind), done)
    window.work(removable, choose)


def image_operation(window, action):
    def report(result):
        alert(window, result, "disk", [("OK", 1)], 1)
    if action == "New":
        dialog = Gtk.Dialog(title="New ext4 Image", transient_for=window)
        size = Gtk.SpinButton.new_with_range(16, 32768, 1)
        size.set_value(128)
        dialog.get_content_area().add(Gtk.Label(label="Size in MiB", margin=12))
        dialog.get_content_area().add(size)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Continue", Gtk.ResponseType.OK)
        dialog.show_all()
        accepted = dialog.run() == Gtk.ResponseType.OK
        megabytes = size.get_value_as_int()
        dialog.destroy()
        if accepted:
            path = window.choose_file("Create", "Volume.img")
            if path:
                window.work(lambda: make_image(path, megabytes), report)
    else:
        path = window.choose_file("Choose ext Image")
        if path:
            target = None
            if action == "Repair":
                target = window.choose_file("Save Repaired Copy", path.stem + " repaired.img")
                if not target:
                    return
            window.work(lambda: check_image(path, target), report)


def controls(window):
    window.menu("Image", [(name + "…", None, lambda a=name: image_operation(window, a))
                          for name in ("New", "Check", "Repair")])
    if os.environ.get("PUREX_PREVIEW") != "1":
        window.menu("Volume", [(name + "…", None, lambda a=name: operate(window, a))
                               for name in ("Mount", "Unmount", "Check", "Repair", "Erase")])
