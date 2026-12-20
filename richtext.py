"""TextEdit's basic rich text interchange. Never overwrite the imported document silently."""
import gi
import formatted
from html.parser import HTMLParser
import subprocess

from gi.repository import Gtk, Pango


STYLES = {
    "strike": {"strikethrough": True},
    "strong": {"weight": Pango.Weight.BOLD},
    "em": {"style": Pango.Style.ITALIC},
    "u": {"underline": Pango.Underline.SINGLE},
}


def convert(data, source, destination):
    result = subprocess.run(["pandoc", "--wrap=none", "-f", source, "-t", destination],
                            input=data, capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace"))
    return result.stdout


class Spans(HTMLParser):
    def __init__(self, buffer):
        super().__init__()
        self.buffer = buffer
        self.tags = []
        self.end_block = False

    def handle_starttag(self, tag, attrs):
        if tag in STYLES:
            self.tags.append(tag)
        elif tag == "br":
            self.handle_data("\n")
        elif tag in ("p", "li", "div"):
            if self.end_block:
                self.handle_data("\n")
            self.end_block = False

    def handle_endtag(self, tag):
        if tag in self.tags:
            self.tags.remove(tag)
        elif tag in ("p", "li", "div"):
            self.end_block = True

    def handle_data(self, text):
        if not (self.end_block and text.isspace()):
            self.buffer.insert_with_tags_by_name(self.buffer.get_end_iter(), text, *self.tags)


def read_rtf(buffer, data):
    if formatted.read(buffer, data):
        return
    parser = Spans(buffer)
    parser.feed(convert(data, "rtf", "html").decode())
    parser.close()


def write_rtf(buffer):
    return formatted.write(buffer)


def spelling(parent, view, inline=False):
    from alerts import error
    try:
        gi.require_version("Gspell", "1")
        from gi.repository import Gspell
    except (ValueError, ImportError):
        return error(parent, "Install Gspell 1 and a dictionary for your language.")
    checker = Gspell.TextView.get_from_gtk_text_view(view)
    if not Gspell.TextBuffer.get_from_gtk_text_buffer(view.get_buffer()).get_spell_checker():
        checker.basic_setup()
        checker.set_inline_spell_checking(False)
    if inline:
        checker.set_inline_spell_checking(not checker.get_inline_spell_checking())
    else:
        dialog = Gspell.CheckerDialog.new(parent, Gspell.NavigatorTextView.new(view))
        dialog.run()
        dialog.destroy()


def chooser(parent, color=False):
    from alerts import error
    if not parent.buffer.get_has_selection():
        return error(parent, "Select the text to format.")
    if color:
        dialog = Gtk.ColorChooserDialog(title="Text Color", transient_for=parent, use_alpha=False)
    else:
        dialog = Gtk.FontChooserDialog(title="Font", transient_for=parent)
    if dialog.run() == Gtk.ResponseType.OK:
        parent.rich = True
        if color:
            rgba = dialog.get_rgba()
            channels = (rgba.red, rgba.green, rgba.blue)
            formatted.apply(parent.buffer, "color", "#" + bytes(round(c * 255) for c in channels).hex())
        else:
            desc = dialog.get_font_desc()
            size = max(1, min(2048, round(2 * desc.get_size() / Pango.SCALE)))
            formatted.apply(parent.buffer, "font", desc.get_family())
            formatted.apply(parent.buffer, "size", str(size))
            for name, enabled in [("strong", desc.get_weight() >= Pango.Weight.BOLD),
                                  ("em", desc.get_style() != Pango.Style.NORMAL)]:
                operation = parent.buffer.apply_tag_by_name if enabled else parent.buffer.remove_tag_by_name
                operation(name, *parent.buffer.get_selection_bounds())
    dialog.destroy()


def toggle(buffer, name):
    selection = buffer.get_selection_bounds()
    if not selection:
        return
    start, end = selection
    if start.has_tag(buffer.get_tag_table().lookup(name)):
        buffer.remove_tag_by_name(name, start, end)
    else:
        buffer.apply_tag_by_name(name, start, end)
    buffer.set_modified(True)


def print_text(view, export=None):
    from gi.repository import GtkSource
    compositor = GtkSource.PrintCompositor.new_from_view(view)
    job = Gtk.PrintOperation()

    def paginate(operation, context):
        if not compositor.paginate(context):
            return False
        operation.set_n_pages(compositor.get_n_pages())
        return True

    job.connect("paginate", paginate)
    job.connect("draw-page", lambda _, ctx, page: compositor.draw_page(ctx, page))
    mode = Gtk.PrintOperationAction.PRINT_DIALOG
    if export:
        job.set_export_filename(str(export))
        mode = Gtk.PrintOperationAction.EXPORT
    job.run(mode, view.get_toplevel())


def replace_all(buf, query, replacement, flags):
    if not query:
        return 0
    buf.begin_user_action()
    count = 0
    try:
        pos = buf.get_start_iter()
        while match := pos.forward_search(query, flags, None):
            start, end = match
            tags = start.get_tags()
            buf.delete(start, end)
            buf.insert_with_tags(start, replacement, *tags)
            pos = start
            count += 1
    finally:
        buf.end_user_action()
    return count


def find(view):
    dialog = Gtk.Dialog(title="Find and Replace", transient_for=view.get_toplevel())
    entry = Gtk.SearchEntry(margin=10, activates_default=True)
    dialog.get_content_area().add(entry)
    replacement = Gtk.Entry(margin=10, placeholder_text="Replace with")
    dialog.get_content_area().add(replacement)
    case = Gtk.CheckButton(label="Match case", margin=8)
    dialog.get_content_area().add(case)
    dialog.add_button("Close", Gtk.ResponseType.CANCEL)
    dialog.add_button("Replace All", Gtk.ResponseType.APPLY)
    dialog.add_button("Find Next", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    buf = view.get_buffer()
    while True:
        response = dialog.run()
        if response not in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY):
            break
        query = entry.get_text()
        if not query:
            continue
        pos = buf.get_iter_at_mark(buf.get_insert())
        flags = Gtk.TextSearchFlags.TEXT_ONLY if case.get_active() else Gtk.TextSearchFlags.CASE_INSENSITIVE
        if response == Gtk.ResponseType.APPLY:
            count = replace_all(buf, query, replacement.get_text(), flags)
            dialog.set_title(f"{count} replacements")
            continue
        match = pos.forward_search(query, flags, None) or buf.get_start_iter().forward_search(query, flags, None)
        if match:
            buf.select_range(match[1], match[0])
            view.scroll_mark_onscreen(buf.get_insert())
            dialog.set_title("Find")
        else:
            dialog.set_title("No match")
    dialog.destroy()
