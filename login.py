"""Own the X11 session independently of the desktop shell."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkX11, Gio, GLib
try:
    from gi.repository import GioUnix
except ImportError:
    GioUnix = Gio

from theme import start_manager
from control import read_settings
from integration import prepare


def login_items():
    from catalog import APPS
    for key in dict.fromkeys(read_settings().get("login_apps", [])):
        if key in APPS:
            path = Path(os.environ["PUREX_RUNTIME"]) / "share/applications" / f"purex-{key.lower()}.desktop"
            app = GioUnix.DesktopAppInfo.new_from_filename(str(path))
            if app:
                yield app
    seen = set()
    for root in [GLib.get_user_config_dir(), *GLib.get_system_config_dirs()]:
        for path in sorted((Path(root) / "autostart").glob("*.desktop")):
            if path.name in seen:
                continue
            seen.add(path.name)
            app = GioUnix.DesktopAppInfo.new_from_filename(str(path))
            if app and not app.get_is_hidden() and app.get_show_in("PureX"):
                yield app


def launch_items(children):
    def started(app, pid, data):
        children.add(pid)
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, lambda pid, status: children.discard(pid))

    flags = GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.DO_NOT_REAP_CHILD
    for item in login_items():
        try:
            item.launch_uris_as_manager([], None, flags, None, None, started, None)
        except GLib.Error as exc:
            print(f"Login item {item.get_name()}: {exc}", file=sys.stderr)


def supervise(profile, screen):
    children = set()
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    manager = start_manager(profile)
    shell = None
    started = False
    failures = []
    manager_failures = []
    try:
        for _ in range(120):
            GLib.MainContext.default().iteration(False)
            if manager.poll() is not None:
                sys.exit("Marco could not start.")
            if screen.get_window_manager_name() != "unknown":
                break
            time.sleep(0.03)
        else:
            sys.exit("Timed out waiting for Marco.")
        while not stopping:
            while GLib.MainContext.default().pending():
                GLib.MainContext.default().iteration(False)
            if manager.poll() is not None:
                if screen.get_window_manager_name() != "unknown":
                    sys.exit("Window manager changed.")
                manager_failures = [stamp for stamp in manager_failures if time.monotonic() - stamp < 30]
                if len(manager_failures) >= 3:
                    sys.exit("Window manager repeatedly failed.")
                manager_failures.append(time.monotonic())
                manager = start_manager(profile)
            if shell is None or shell.poll() is not None:
                if shell is not None and shell.returncode == 0:
                    break
                failures = [stamp for stamp in failures if time.monotonic() - stamp < 30]
                if len(failures) >= 4:
                    sys.exit("Desktop shell repeatedly failed.")
                failures.append(time.monotonic())
                shell = subprocess.Popen([sys.executable, "-B", Path(__file__).with_name("session.py")])
            if not started and (profile / "ready").exists():
                started = True
                if os.environ.get("PUREX_AUTOSTART", "1") != "0" and read_settings().get("autostart", True):
                    launch_items(children)
            time.sleep(0.1)
    finally:
        for pid in children:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for process in (shell, manager):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    screen = Gdk.Screen.get_default()
    if not screen:
        sys.exit("PureX needs an X11 display.")
    if screen.get_window_manager_name() != "unknown":
        sys.exit("This display already has a window manager. Start PureX on a separate X server.")
    with tempfile.TemporaryDirectory(prefix="purex-") as directory:
        os.environ["PUREX_RUNTIME"] = directory
        prepare(Path(directory))
        supervise(Path(directory), screen)


if __name__ == "__main__":
    main()
