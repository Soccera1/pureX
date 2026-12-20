"""Host integrations for the menu extras and Energy Saver preferences."""
import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading

from gi.repository import GLib, Gtk
from alerts import error
from finder import confirm

PREVIEW = os.environ.get("PUREX_PREVIEW") == "1"


def run(*command):
    result = subprocess.run(command, env=dict(os.environ, LC_ALL="C"),
                            capture_output=True, text=True, timeout=12)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{command[0]} failed")
    return result.stdout.strip()


def async_call(action, done, failed):
    def worker():
        try:
            value = action()
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
            GLib.idle_add(failed, str(exc))
        else:
            GLib.idle_add(done, value)
    threading.Thread(target=worker, daemon=True).start()


def volume():
    if shutil.which("pactl"):
        value = run("pactl", "get-sink-volume", "@DEFAULT_SINK@")
        percent = re.search(r"(\d+)%", value)
        if not percent:
            raise ValueError("No output volume reported.")
        muted = run("pactl", "get-sink-mute", "@DEFAULT_SINK@").endswith("yes")
        return int(percent[1]), muted
    value = run("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
    match = re.search(r"Volume:\s*([\d.]+)", value)
    if not match:
        raise ValueError("No output volume reported.")
    return round(float(match[1]) * 100), "MUTED" in value


def set_sound(value):
    if PREVIEW:
        return
    if shutil.which("pactl"):
        verb = "set-sink-mute" if value == "toggle" else "set-sink-volume"
        run("pactl", verb, "@DEFAULT_SINK@", value)
    else:
        verb = "set-mute" if value == "toggle" else "set-volume"
        run("wpctl", verb, "@DEFAULT_AUDIO_SINK@", value)


def network():
    rows = run("nmcli", "-t", "--escape", "no", "-f", "UUID,NAME", "connection", "show")
    active = run("nmcli", "-g", "UUID", "connection", "show", "--active").splitlines()
    profiles = []
    for row in rows.splitlines():
        uuid, _, name = row.partition(":")
        if name and name != "lo":
            profiles.append((name, uuid, uuid in active))
    return profiles


def switch_network(uuid, connected):
    if not PREVIEW:
        run("nmcli", "--wait", "10", "connection", "down" if connected else "up", "uuid", uuid)


def battery():
    for device in Path("/sys/class/power_supply").glob("*"):
        try:
            if (device / "type").read_text().strip() == "Battery":
                return int((device / "capacity").read_text()), (device / "status").read_text().strip()
        except (ValueError, OSError):
            continue
    return None


def power(method):
    if method not in ("Suspend", "PowerOff", "Reboot"):
        raise ValueError("Unknown power action")
    if not PREVIEW:
        run("gdbus", "call", "--system", "--dest", "org.freedesktop.login1",
            "--object-path", "/org/freedesktop/login1",
            "--method", "org.freedesktop.login1.Manager." + method, "true")


def check_power(method):
    answer = run("gdbus", "call", "--system", "--dest", "org.freedesktop.login1",
                 "--object-path", "/org/freedesktop/login1",
                 "--method", "org.freedesktop.login1.Manager.Can" + method)
    if "'yes'" not in answer and "'challenge'" not in answer:
        raise RuntimeError("This power action is unavailable for your session.")


def lock():
    if PREVIEW:
        return
    if shutil.which("i3lock"):
        run("i3lock", "-c", "164b8e")
    elif shutil.which("mate-screensaver-command"):
        run("mate-screensaver-command", "--lock")
    else:
        raise RuntimeError("Install i3lock or start MATE Screensaver to lock this display.")


class IdleInfo(ctypes.Structure):
    _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                ("until", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("mask", ctypes.c_ulong)]


def idle_seconds(screen):
    xss = ctypes.CDLL("libXss.so.1")
    info = IdleInfo()
    display = ctypes.c_void_p(hash(screen.get_display().get_xdisplay()))
    root = ctypes.c_ulong(screen.get_root_window().get_xid())
    if not xss.XScreenSaverQueryInfo(display, root, ctypes.byref(info)):
        raise RuntimeError("XScreenSaver extension unavailable")
    return info.idle // 1000


def display_modes(output):
    screens = {}
    name = None
    for line in output.splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            fields = line.split()
            name = fields[0] if len(fields) > 1 and fields[1] == "connected" else None
            if name:
                screens[name] = {}
        elif name:
            mode, *rates = line.split()
            if re.fullmatch(r"\d+x\d+", mode):
                screens[name][mode] = any("*" in rate for rate in rates)
    return {key: modes for key, modes in screens.items() if any(modes.values())}


def set_mode(output, mode):
    if PREVIEW:
        raise RuntimeError("Display changes are disabled during preview.")
    run("xrandr", "--output", output, "--mode", mode)


class SystemControls:
    def __init__(self, desktop, panel):
        self.desktop = desktop
        self.networks = []
        self.audio = None
        self.pending = set()
        self.idle_locked = False
        self.idle_error = False
        self.volume_button = self.extra(panel, "speaker", "Sound", self.sound_menu)
        self.network_button = self.extra(panel, "wifi", "Network", self.network_menu)
        self.extra(panel, "displays", "Displays", self.display_menu)
        self.charge = Gtk.Label(margin_end=6)
        panel.pack_end(self.charge, False, False, 0)
        self.refresh()
        GLib.timeout_add_seconds(20, self.refresh)
        GLib.timeout_add_seconds(5, self.idle)

    def extra(self, panel, image, name, callback):
        from art import icon
        button = Gtk.Button()
        button.set_image(Gtk.Image.new_from_pixbuf(icon(image, 19)))
        button.get_style_context().add_class("extra")
        button.set_tooltip_text(name)
        button.connect("clicked", callback)
        panel.pack_end(button, False, False, 0)
        return button

    def idle(self):
        minutes = self.desktop.settings.get("idle_lock", 0)
        if minutes and not PREVIEW and not self.idle_error:
            try:
                expired = idle_seconds(self.desktop.screen) >= minutes * 60
                if expired and not self.idle_locked:
                    self.execute(lock)
                self.idle_locked = expired
            except (OSError, RuntimeError) as exc:
                self.idle_error = True
                error(None, exc)
        return True

    def refresh(self):
        def read(name, func, update):
            if name in self.pending:
                return
            self.pending.add(name)

            def complete(value):
                self.pending.discard(name)
                update(value)

            async_call(func, complete, lambda _: complete(None))

        def sound(value):
            self.audio = value
            label = "Sound service unavailable"
            if value:
                label = "Muted" if value[1] else f"Output volume {value[0]}%"
            self.volume_button.set_tooltip_text(label)

        def connections(profiles):
            self.networks = profiles
            names = [name for name, _, active in profiles or [] if active]
            self.network_button.set_tooltip_text(", ".join(names) or "Network")

        read("sound", volume, sound)
        read("network", network, connections)
        charge = battery()
        self.charge.set_text(f"{charge[0]}%" if charge else "")
        self.charge.set_tooltip_text(charge[1] if charge else None)
        return True

    def execute(self, action):
        if PREVIEW:
            return error(None, "Host controls are disabled in the nested preview.")

        def complete(_):
            self.refresh()

        async_call(action, complete, lambda message: error(None, message))

    def request_power(self, label, method):
        if PREVIEW:
            return error(None, "Host controls are disabled in the nested preview.")
        async_call(lambda: check_power(method), lambda _: self.confirm_power(label, method),
                   lambda message: error(None, message))

    def confirm_power(self, label, method):
        if method != "Suspend" and not self.desktop.ready_to_exit():
            return
        message = "Put this computer to sleep?" if method == "Suspend" else f"{label} this computer?"
        if confirm(None, message, label):
            if method == "Suspend":
                self.execute(lambda: power(method))
            else:
                self.desktop.close_clients(lambda: self.execute(lambda: power(method)))

    def popup(self, button, actions):
        from gi.repository import Gdk
        menu = Gtk.Menu()
        for label, action in actions:
            item = Gtk.MenuItem(label=label)
            item.set_sensitive(bool(action) and not PREVIEW)
            if action:
                item.connect("activate", lambda _, call=action: call())
            menu.append(item)
        if PREVIEW:
            menu.append(Gtk.MenuItem(label="Read-only preview", sensitive=False))
        menu.show_all()
        menu.popup_at_widget(button, Gdk.Gravity.SOUTH_EAST, Gdk.Gravity.NORTH_EAST, None)

    def display_menu(self, button):
        try:
            screens = display_modes(run("xrandr", "--query"))
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            return error(None, exc)
        actions = []
        for name, modes in screens.items():
            current = next(mode for mode, active in modes.items() if active)
            actions.append((name, None))
            for mode, active in modes.items():
                def choose(output=name, old=current, new=mode):
                    self.change_display(output, old, new)
                label = ("✓  " if active else "    ") + mode.replace("x", " × ")
                actions.append((label, None if active else choose))
        self.popup(button, actions or [("No active displays found", None)])

    def change_display(self, output, old, new):
        try:
            set_mode(output, new)
            dialog = Gtk.Dialog(title="Displays", modal=True)
            label = Gtk.Label(margin=18)
            dialog.get_content_area().add(label)
            dialog.add_button("Revert", Gtk.ResponseType.CANCEL)
            dialog.add_button("Keep Changes", Gtk.ResponseType.OK)
            seconds = 15

            def tick():
                nonlocal seconds
                label.set_text(f"Keep {new} on {output}? Reverting in {seconds} seconds.")
                if seconds == 0:
                    dialog.response(Gtk.ResponseType.CANCEL)
                seconds -= 1
                return True

            tick()
            timer = GLib.timeout_add_seconds(1, tick)
            dialog.show_all()
            response = dialog.run()
            GLib.source_remove(timer)
            dialog.destroy()
            if response != Gtk.ResponseType.OK:
                set_mode(output, old)
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            error(None, exc)

    def sound_menu(self, button):
        self.refresh()
        if self.audio is None:
            return self.popup(button, [("No sound output available", None)])
        percent, muted = self.audio
        actions = [("Unmute" if muted else "Mute", lambda: self.execute(lambda: set_sound("toggle")))]
        for level in sorted({0, 10, 25, 50, 75, 100, min(percent, 100)}, reverse=True):
            label = ("✓  " if level == percent else "     ") + f"{level}%"
            actions.append((label, lambda n=level: self.execute(lambda: set_sound(f"{n}%"))))
        self.popup(button, actions)

    def network_menu(self, button):
        self.refresh()
        if self.networks is None:
            return self.popup(button, [("NetworkManager unavailable", None)])
        actions = []
        for name, uuid, active in self.networks:
            verb = "Disconnect" if active else "Connect"
            def change(profile=uuid, connected=active, title=name, action=verb):
                if confirm(None, f"{action} “{title}”?", action):
                    self.execute(lambda: switch_network(profile, connected))
            actions.append((f"{verb} {name}", change))
        if shutil.which("nmtui"):
            actions.append(("Network Setup…", lambda: self.desktop.application("Network")))
        self.popup(button, actions or [("No saved networks", None)])
