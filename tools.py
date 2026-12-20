"""System and utility clients. External commands run without a shell."""
from collections import deque
import getpass
import grp
import os
from pathlib import Path
import platform
import pwd
import shutil
import subprocess
import tarfile
import zipfile

from gi.repository import Gio, GLib, Gtk

from alerts import alert, error
from client import AppWindow, append, scroll, selected, table


def run(*command):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, errors="replace", timeout=60)
    if result.returncode:
        raise ValueError(result.stdout.strip() or f"{command[0]} failed")
    return result.stdout


def report(key):
    import psutil
    if key == "SystemProfiler":
        machine = platform.uname()
        return [("Computer", machine.node), ("Operating system", platform.platform()),
                ("Processor", machine.machine), ("Cores", str(psutil.cpu_count(False))),
                ("Logical processors", str(psutil.cpu_count())),
                ("Memory", GLib.format_size(psutil.virtual_memory().total)),
                ("Display", os.environ.get("DISPLAY", "X11")),
                ("OS release", machine.release),
                ("Swap", GLib.format_size(psutil.swap_memory().total)),
                ("Available memory", GLib.format_size(psutil.virtual_memory().available)),
                ("Hostname", platform.node()),
                ("Local volumes", str(len(psutil.disk_partitions()))),
                ("Network interfaces", ", ".join(psutil.net_if_addrs())),
                ("Python", platform.python_version()),
                ("GTK", f"{Gtk.MAJOR_VERSION}.{Gtk.MINOR_VERSION}.{Gtk.MICRO_VERSION}")]
    if key == "DiskUtility":
        rows = []
        for disk in psutil.disk_partitions():
            try:
                usage = shutil.disk_usage(disk.mountpoint)
            except OSError:
                continue
            rows.append((disk.mountpoint, disk.device, disk.fstype,
                         GLib.format_size(usage.total), GLib.format_size(usage.free)))
        if os.environ.get("PUREX_PREVIEW") != "1":
            from volumes import removable
            try:
                for volume in removable().values():
                    if not volume.mount:
                        rows.append(("Unmounted", volume.device, volume.kind,
                                     GLib.format_size(volume.size), ""))
            except GLib.Error:
                pass
        return rows
    if key == "ProcessViewer":
        rows = []
        for process in psutil.process_iter():
            try:
                with process.oneshot():
                    rows.append((process.name(), str(process.pid), process.username(),
                                 process.status(), GLib.format_size(process.memory_info().rss)))
            except psutil.Error:
                continue
        return rows
    if key == "NetInfo":
        users = [(u.pw_name, "User", str(u.pw_uid), u.pw_dir) for u in pwd.getpwall()]
        groups = [(g.gr_name, "Group", str(g.gr_gid), ", ".join(g.gr_mem)) for g in grp.getgrall()]
        return users + groups
    if key == "DirectorySetup":
        lines = Path("/etc/nsswitch.conf").read_text().splitlines()
        return [tuple(item.strip() for item in line.split(":", 1))
                for line in lines if ":" in line and not line.lstrip().startswith("#")]
    stats = psutil.net_if_stats()
    counts = psutil.net_io_counters(pernic=True)
    rows = []
    for device, addresses in psutil.net_if_addrs().items():
        traffic = counts.get(device)
        rows.append((device, "Up" if device in stats and stats[device].isup else "Down",
                     ", ".join(a.address for a in addresses),
                     GLib.format_size(traffic.bytes_recv) if traffic else "",
                     GLib.format_size(traffic.bytes_sent) if traffic else ""))
    return rows


COLUMNS = {
    "SystemProfiler": ("Property", "Value"),
    "DiskUtility": ("Volume", "Device", "Format", "Capacity", "Available"),
    "NetInfo": ("Name", "Type", "ID", "Home or members"),
    "DirectorySetup": ("Directory", "Lookup order"),
    "ProcessViewer": ("Process", "PID", "User", "State", "Memory"),
    "NetworkUtility": ("Interface", "Status", "Addresses", "Received", "Sent"),
}


class Inspector(AppWindow):
    def __init__(self, key):
        super().__init__(key)
        self.view, self.model = table(*COLUMNS[key])
        self.tool("Refresh", self.refresh)
        self.tool("Save Report…", self.save)
        if key == "ProcessViewer":
            quit_button = self.tool("Quit Process…", self.quit_process)
            quit_button.set_sensitive(os.environ.get("PUREX_PREVIEW") != "1")
        if key == "DiskUtility":
            from volumes import controls
            controls(self)
            self.tool("Open Volume", self.open_volume)
            self.view.connect("row-activated", lambda *_: self.open_volume())
        self.query = append(self.tools, Gtk.SearchEntry())
        self.query.connect("search-changed", self.filter_rows)
        self.rows = []
        append(self.body, scroll(self.view))
        self.file_menu(("Save Report…", "<Control>s", self.save),
                       ("Refresh", "<Control>r", self.refresh))
        self.refresh()
        if key in ("ProcessViewer", "NetworkUtility"):
            GLib.timeout_add_seconds(3, self.refresh)

    def refresh(self):
        self.work(lambda: report(self.key), self.update)
        return True

    def open_volume(self):
        row = selected(self.view)
        if row and row[0] == "Unmounted":
            return error(self, "Mount this volume first.")
        if row:
            try:
                Gio.AppInfo.launch_default_for_uri(Path(row[0]).as_uri(), None)
            except GLib.Error as exc:
                error(self, exc)

    def quit_process(self):
        import psutil
        row = selected(self.view)
        if not row:
            return error(self, "Select a process first.")
        name, pid = row
        try:
            process = psutil.Process(int(pid))
            if process.name() != name or process.uids().real != os.getuid():
                return error(self, "Select one of your own running processes.")
            if process.pid == os.getpid() or process in psutil.Process().parents():
                return error(self, "Use the application or session menu to quit.")
            if alert(self, f"Ask {name} (PID {pid}) to quit? Unsaved work may be lost.",
                     "warning", [("Cancel", 0), ("Quit", 1)], 0) == 1:
                process.terminate()
        except psutil.Error as exc:
            error(self, exc)

    def update(self, rows):
        self.rows = rows
        self.filter_rows()

    def filter_rows(self, *_):
        term = self.query.get_text().casefold()
        active = selected(self.view)
        self.model.clear()
        for row in self.rows:
            if term in " ".join(row).casefold():
                identifier = row[:2]
                item = self.model.append((*row, identifier))
                if identifier == active:
                    self.view.get_selection().select_iter(item)
        self.status.set_text(f"{len(self.model)} items")

    def save(self):
        path = self.choose_file("Save", self.key + ".txt")
        if path:
            rows = [COLUMNS[self.key], *(list(row)[:-1] for row in self.model)]
            self.work(lambda: path.write_text("".join("\t".join(row) + "\n" for row in rows)))


class Monitor(AppWindow):
    def __init__(self):
        import psutil
        super().__init__("CPUMonitor")
        self.set_default_size(350, 175)
        self.history = deque(maxlen=120)
        self.graph = append(self.body, Gtk.DrawingArea())
        self.graph.connect("draw", self.draw_chart)
        self.file_menu()
        self.pause = Gtk.ToggleButton(label="Pause")
        self.tools.add(self.pause)
        self.tool("Clear", self.history.clear)
        self.sample = psutil.cpu_percent
        self.tick()
        GLib.timeout_add(500, self.tick)

    def tick(self):
        load = self.sample()
        if not self.pause.get_active():
            self.history.append(load)
            self.graph.queue_draw()
            self.status.set_text(f"CPU activity   {load:.1f}%")
        return True

    def draw_chart(self, area, ctx):
        height = area.get_allocated_height()
        width = area.get_allocated_width()
        ctx.set_source_rgb(.04, .1, .18)
        ctx.paint()
        ctx.set_source_rgb(.18, .32, .44)
        for y in range(1, 5):
            ctx.rectangle(0, height*y/5, width, 1)
        ctx.fill()
        ctx.set_source_rgb(.25, .81, 1)
        step = width / self.history.maxlen
        for i, value in enumerate(reversed(self.history)):
            ctx.rectangle(width - step*(i+1), height, max(1, step-1), -value*height/100)
        ctx.fill()


def unpack(source, destination):
    """Use a fresh output directory and allow only regular files and directories."""
    if source.suffix.lower() in (".sit", ".sitx"):
        if not shutil.which("unar"):
            raise ValueError("Install unar to expand StuffIt archives.")
        destination.mkdir(mode=0o700)
        run("unar", "-force-skip", "-no-directory", "-output-directory", destination, source)
        return f"Expanded into {destination}"
    if zipfile.is_zipfile(source):
        archive = zipfile.ZipFile(source)
    else:
        archive = tarfile.open(source)
    with archive:
        if isinstance(archive, tarfile.TarFile):
            for member in archive:
                if not (member.isfile() or member.isdir()):
                    raise ValueError("This archive contains links or special files.")
        for name in archive.namelist() if isinstance(archive, zipfile.ZipFile) else archive.getnames():
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("The archive contains a path outside its folder.")
        destination.mkdir(mode=0o700)
        try:
            if isinstance(archive, tarfile.TarFile) and hasattr(tarfile, "data_filter"):
                archive.extractall(destination, filter="data")
            else:
                archive.extractall(destination)
        except Exception:
            shutil.rmtree(destination)
            raise
    return f"Expanded into {destination}"


def tail_log(path):
    with path.open("rb") as stream:
        stream.seek(max(0, os.fstat(stream.fileno()).st_size - 128*1024))
        return stream.read().decode(errors="replace").replace("\x00", "")


class Utility(AppWindow):
    def __init__(self, key, args):
        super().__init__(key)
        self.path = Path(args[0]).absolute() if args else None
        self.output = Gtk.TextView(editable=False, monospace=True, left_margin=10,
                                   top_margin=8, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        append(self.body, scroll(self.output))
        self.busy = False
        self.tool("Refresh" if key in ("PrintCenter", "InternetConnect", "AirPortSetup",
                                      "AirPortAdmin") else "Open…", self.open)
        if key == "Console":
            self.follow = Gtk.CheckButton(label="Follow", active=True)
            self.tools.add(self.follow)
            self.tool("Clear", lambda: self.show_text(""))
            GLib.timeout_add_seconds(3, self.tick)
        elif key in ("InternetConnect", "AirPortAdmin", "AirPortSetup"):
            profiles = self.tool("Connections…", self.connections)
            profiles.set_sensitive(os.environ.get("PUREX_PREVIEW") != "1")
            setup = self.tool("Network Setup…", lambda: self.launch("Network"))
            setup.set_sensitive(os.environ.get("PUREX_PREVIEW") != "1")
        elif key == "PrintCenter":
            self.tool("Print File…", self.print_file)
            self.tool("My Jobs…", self.jobs)
        elif key == "DiskCopy":
            self.tool("New Image from Folder…", self.image)
            self.tool("Convert DMG to Raw…", self.convert)
        elif key == "Expander":
            self.tool("Expand…", self.expand)
        elif key in ("Installer", "JavaWebStart"):
            self.tool("Continue…", self.install)
        self.file_menu(("Open or Refresh", "<Control>o", self.open))
        GLib.idle_add(self.reload_data)

    def open(self):
        if self.key in ("Installer", "JavaWebStart", "DiskCopy", "Console", "Expander"):
            path = self.choose_file()
            if not path:
                return
            self.path = path
        self.reload_data()

    def show_text(self, text):
        buf = self.output.get_buffer()
        buf.set_text(text)
        if self.key == "Console":
            self.output.scroll_to_mark(buf.get_insert(), 0, True, 0, 1)
        self.status.set_text(str(self.path or self.get_title()))

    def tick(self):
        if self.follow.get_active() and not self.busy:
            self.reload_data()

        return True

    def reload_data(self):
        self.busy = True
        def result():
            try:
                return self.read_report()
            except Exception as exc:
                return str(exc)
            finally:
                self.busy = False
        self.work(result, self.show_text)

    def read_report(self):
        path = self.path
        if self.key == "Console":
            return tail_log(path) if path else run("journalctl", "--user", "-n", "200", "--no-pager")
        if self.key == "PrintCenter":
            return run("lpstat", "-t")
        if self.key == "InternetConnect":
            return run("nmcli", "device", "status")
        if self.key == "AirPortAdmin":
            return run("nmcli", "connection", "show")
        if self.key == "AirPortSetup":
            return run("nmcli", "device", "wifi", "list", "--rescan", "no")
        if not path:
            return {"Expander": "Open a ZIP or tar archive to review its contents before expanding.",
                    "DiskCopy": "Inspect an ISO or DMG image. To create one, choose a folder and save as .iso or .dmg.",
                    "Installer": "Open a local package to inspect it.",
                    "JavaWebStart": "Open a JNLP file to review its launch instructions."}[self.key]
        if self.key == "DiskCopy":
            if path.suffix.lower() == ".dmg":
                return run("qemu-img", "info", "-f", "dmg", path)
            return run("xorriso", "-indev", path, "-ls", "/")
        if self.key == "Expander":
            if path.suffix.lower() in (".sit", ".sitx"):
                if not shutil.which("lsar"):
                    return "Install unar and lsar for StuffIt archives."
                return run("lsar", path)
            if zipfile.is_zipfile(path):
                with zipfile.ZipFile(path) as archive:
                    return "\n".join(archive.namelist())
            with tarfile.open(path) as archive:
                return "\n".join(archive.getnames())
        if self.key == "JavaWebStart":
            return tail_log(path)
        if path.suffix == ".deb":
            return run("dpkg-deb", "--info", path)
        if path.suffix == ".rpm":
            return run("rpm", "-qip", path)
        return f"{path.name}\n{GLib.format_size(path.stat().st_size)}"

    def image(self):
        from diskcopy import new_image
        folder = self.choose_file("Choose Folder", directory=True)
        if folder:
            target = self.choose_file("Create", folder.name + ".dmg")
            if target:
                if target.suffix.lower() not in (".iso", ".dmg"):
                    return error(self, "Use a .dmg or .iso filename.")
                self.work(lambda: new_image(folder, target), self.show_text, "Creating disk image…")

    def convert(self):
        from diskcopy import convert_image
        path = self.path
        if not path or path.suffix.lower() != ".dmg":
            path = self.choose_file("Choose DMG")
        if path:
            target = self.choose_file("Convert", path.stem + ".img")
            if target:
                self.work(lambda: convert_image(path, target), self.show_text, "Converting image…")

    def expand(self):
        if not self.path:
            self.open()
        path = self.path
        if path:
            folder = self.choose_file("Choose Destination", directory=True)
            if folder:
                self.work(lambda: unpack(path, folder / (path.stem + " expanded")), self.show_text)

    def connections(self):
        import system_controls
        def show(profiles):
            if not profiles:
                return error(self, "No saved connections. Use Network Setup to add a profile.")
            dialog = Gtk.Dialog(title="Connections", transient_for=self)
            selector = Gtk.ComboBoxText(margin=12)
            for name, _, active in profiles:
                selector.append_text(name + (" — Connected" if active else ""))
            dialog.get_content_area().add(selector)
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            action = dialog.add_button("Connect", Gtk.ResponseType.OK)
            def changed(combo):
                action.set_label("Disconnect" if profiles[combo.get_active()][2] else "Connect")
            selector.connect("changed", changed)
            selector.set_active(0)
            dialog.show_all()
            result = dialog.run()
            _, uuid, active = profiles[selector.get_active()]
            dialog.destroy()
            if result == Gtk.ResponseType.OK:
                self.work(lambda: system_controls.switch_network(uuid, active),
                          lambda _: self.reload_data())
        self.work(system_controls.network, show)

    def jobs(self):
        def show(output):
            jobs = [line for line in output.splitlines() if line.strip()]
            if not jobs:
                return self.status.set_text("No pending jobs")
            dialog = Gtk.Dialog(title="My Print Jobs", transient_for=self)
            choices = Gtk.ComboBoxText(margin=12)
            for job in jobs:
                choices.append_text(job)
            choices.set_active(0)
            dialog.get_content_area().add(choices)
            dialog.add_button("Close", Gtk.ResponseType.CANCEL)
            dialog.add_button("Hold", 1)
            dialog.add_button("Resume", 2)
            dialog.add_button("Cancel Job…", 3)
            dialog.show_all()
            response = dialog.run()
            job = choices.get_active_text().split()[0]
            dialog.destroy()
            if response in (1, 2):
                cmd = ["lp", "-i", job, "-H", "hold" if response == 1 else "resume"]
            elif response == 3 and alert(self, f"Cancel print job {job}?", "printer",
                                         [("Keep", 0), ("Cancel Job", 1)], 0) == 1:
                cmd = ["cancel", job]
            else:
                return
            self.work(lambda: run(*cmd), lambda _: self.reload_data())
        self.work(lambda: run("lpstat", "-W", "not-completed", "-u", getpass.getuser()), show)

    def print_file(self):
        path = self.choose_file("Choose Document")
        if not path:
            return
        def show(output):
            dialog = Gtk.Dialog(title="Print", transient_for=self)
            box = dialog.get_content_area()
            box.set_border_width(12)
            box.set_spacing(8)
            box.add(Gtk.Label(label=path.name))
            printer = Gtk.ComboBoxText()
            printer.append_text("Default printer")
            for line in output.splitlines():
                if line:
                    printer.append_text(line.split()[0])
            printer.set_active(0)
            box.add(printer)
            copies = Gtk.SpinButton.new_with_range(1, 99, 1)
            box.add(Gtk.Label(label="Copies"))
            box.add(copies)
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            dialog.add_button("Print", Gtk.ResponseType.OK)
            dialog.show_all()
            result = dialog.run()
            cmd = ["lp", "-n", str(copies.get_value_as_int())]
            if printer.get_active() > 0:
                cmd.extend(["-d", printer.get_active_text()])
            dialog.destroy()
            if result == Gtk.ResponseType.OK:
                self.work(lambda: run(*cmd, path), self.show_text)
        self.work(lambda: run("lpstat", "-a"), show)

    def install(self):
        if not self.path:
            self.open()
        if not self.path:
            return
        command = (["javaws", str(self.path)] if self.key == "JavaWebStart" else
                   ["gnome-software", "--local-filename=" + str(self.path)])
        if alert(self, f"Open {self.path} with {command[0]}? Only continue if you trust the source.",
                 "warning", [("Cancel", 0), ("Continue", 1)], 0) == 1:
            try:
                subprocess.Popen(command)
            except OSError as exc:
                error(self, exc)


def create(key, args):
    if key in COLUMNS:
        return Inspector(key)
    if key == "CPUMonitor":
        return Monitor()
    if key in ("ScriptEditor", "ScriptRunner", "KeychainAccess"):
        from automation import Script, Keychain
        return Keychain() if key == "KeychainAccess" else Script(key, args)
    if key in ("KeyCaps", "Grab", "DigitalColorMeter", "DisplayCalibrator", "ColorSync"):
        from graphics import create as graphics_window
        return graphics_window(key, args)
    return Utility(key, args)
