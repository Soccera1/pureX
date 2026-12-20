"""Desktop interoperability over the session bus."""
from collections import deque
from pathlib import Path
from gi.repository import Gio, GLib, Gtk, Gdk, Pango

NOTIFICATIONS = "org.freedesktop.Notifications"
FILES = "org.freedesktop.FileManager1"
INTERFACES = Gio.DBusNodeInfo.new_for_xml(f"""
<node>
  <interface name="{NOTIFICATIONS}">
    <method name="GetCapabilities"><arg type="as" direction="out"/></method>
    <method name="GetServerInformation">
      <arg type="s" direction="out"/><arg type="s" direction="out"/>
      <arg type="s" direction="out"/><arg type="s" direction="out"/>
    </method>
    <method name="Notify">
      <arg type="s"/><arg type="u"/><arg type="s"/><arg type="s"/>
      <arg type="s"/><arg type="as"/><arg type="a{{sv}}"/><arg type="i"/>
      <arg type="u" direction="out"/>
    </method>
    <method name="CloseNotification"><arg type="u"/></method>
    <signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
    <signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
  </interface>
  <interface name="{FILES}">
    <method name="ShowFolders"><arg type="as"/><arg type="s"/></method>
    <method name="ShowItems"><arg type="as"/><arg type="s"/></method>
    <method name="ShowItemProperties"><arg type="as"/><arg type="s"/></method>
  </interface>
</node>""")


class Services:
    def __init__(self, desktop):
        self.desktop = desktop
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.serial = 0
        self.history = deque(maxlen=40)
        self.visible = {}
        for interface in INTERFACES.interfaces:
            name = interface.name
            self.bus.register_object("/" + name.replace(".", "/"), interface, self.call)
            Gio.bus_own_name_on_connection(self.bus, name, Gio.BusNameOwnerFlags.DO_NOT_QUEUE)

    def call(self, bus, sender, path, interface, method, parameters, invocation):
        args = parameters.unpack()
        result = None
        try:
            if interface == FILES:
                files = [Gio.File.new_for_uri(uri).get_path() for uri in args[0]]
                if not all(files):
                    raise ValueError("Finder supports local paths only.")
                for filename in files:
                    item = Path(filename)
                    if method == "ShowFolders":
                        self.desktop.browse(item)
                    elif method == "ShowItems":
                        self.desktop.browse(item.parent).reveal(item)
                    else:
                        self.desktop.properties(item)
            elif method == "GetServerInformation":
                result = GLib.Variant("(ssss)", ("PureX", "PureX", "0.2", "1.2"))
            elif method == "GetCapabilities":
                result = GLib.Variant("(as)", (["body", "actions"],))
            elif method == "Notify":
                result = GLib.Variant("(u)", (self.notify(*args),))
            elif method == "CloseNotification":
                self.close(args[0], 3)
        except (ValueError, OSError, GLib.Error) as exc:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(exc))
            return
        invocation.return_value(result)

    def emit(self, name, value):
        self.bus.emit_signal(None, "/org/freedesktop/Notifications", NOTIFICATIONS, name, value)

    def close(self, ident, reason):
        if ident in self.visible:
            window, timer = self.visible.pop(ident)
            if timer:
                GLib.source_remove(timer)
            window.destroy()
            if reason:
                self.emit("NotificationClosed", GLib.Variant("(uu)", (ident, reason)))
            self.position()

    def position(self):
        y = 34
        for window, timer in self.visible.values():
            window.move(self.desktop.width - 342, y)
            y += window.get_preferred_height()[1] + 8

    def action(self, ident, key):
        self.emit("ActionInvoked", GLib.Variant("(us)", (ident, key)))
        self.close(ident, 2)

    def notify(self, app, replaces, image, summary, body, actions, hints, timeout):
        if replaces in self.visible:
            ident = replaces
            self.close(ident, 0)
        else:
            self.serial += 1
            ident = self.serial
        if not hints.get("transient"):
            self.history.appendleft((app[:80], summary[:160], body[:600]))
        if len(self.visible) >= 4:
            self.close(next(iter(self.visible)), 1)
        window = Gtk.Window(type=Gtk.WindowType.POPUP, title="PureX Notification")
        window.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        window.set_accept_focus(False)
        window.set_size_request(330, -1)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, border_width=10)
        window.add(box)
        header = Gtk.Box(spacing=6)
        header.pack_start(Gtk.Label(label=app[:32], xalign=0, ellipsize=Pango.EllipsizeMode.END),
                          True, True, 0)
        dismiss = Gtk.Button(label="×")
        dismiss.connect("clicked", lambda *_: self.close(ident, 2))
        header.add(dismiss)
        box.add(header)
        for text in (summary, body):
            if text:
                label = Gtk.Label(xalign=0, wrap=True, max_width_chars=36,
                                  lines=3, ellipsize=Pango.EllipsizeMode.END)
                if text == summary:
                    label.set_markup("<b>" + GLib.markup_escape_text(text[:160]) + "</b>")
                else:
                    label.set_text(text[:600])
                box.add(label)
        for key, caption in zip(actions[::2], actions[1::2]):
            button = Gtk.Button(label=caption[:32] or "Open")
            button.connect("clicked", lambda _, action=key: self.action(ident, action))
            box.add(button)
        timer = 0
        if timeout:
            timer = GLib.timeout_add(timeout if timeout > 0 else 5500, self.close, ident, 1)
        self.visible[ident] = (window, timer)
        window.show_all()
        self.position()
        return ident
