"""Shared presentation for application alerts in the shell and bundled clients."""
from gi.repository import GLib, Gtk, Pango

from art import icon


def alert(parent, message, image, actions, default):
    dialog = Gtk.Dialog(title=GLib.get_application_name() or "PureX",
                        transient_for=parent, modal=True, resizable=False,
                        destroy_with_parent=True, use_header_bar=0)
    dialog.get_style_context().add_class("aqua-alert")
    dialog.set_position(Gtk.WindowPosition.CENTER_ON_PARENT if parent else Gtk.WindowPosition.CENTER)
    content = dialog.get_content_area()
    content.set_border_width(0)
    row = Gtk.Box(spacing=16, margin_top=20, margin_start=20, margin_end=24, margin_bottom=16)
    picture = Gtk.Image.new_from_pixbuf(icon(image, 60))
    picture.set_valign(Gtk.Align.START)
    row.add(picture)

    label = Gtk.Label(label=str(message), xalign=0, wrap=True,
                      wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=46,
                      selectable=True)
    label.get_style_context().add_class("alert-message")
    label.set_size_request(290, -1)
    # Keep long diagnostic output readable without pushing the actions off-screen.
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_overlay_scrolling(False)
    scroll.set_propagate_natural_height(True)
    scroll.set_max_content_height(200)
    scroll.add(label)
    row.pack_start(scroll, True, True, 0)
    content.add(row)

    for title, response in actions:
        dialog.add_button(title, response)
    dialog.set_default_response(default)
    dialog.show_all()
    dialog.get_widget_for_response(default).grab_focus()
    try:
        return dialog.run()
    finally:
        dialog.destroy()


def error(parent, message):
    alert(parent, message, "warning", [("Close", Gtk.ResponseType.CLOSE)], Gtk.ResponseType.CLOSE)
