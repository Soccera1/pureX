"""Generate a private Marco theme and settings for this X session."""
import math
import os
from pathlib import Path
import subprocess
import cairo

COLORS = {
    "close": (0.96, 0.18, 0.10),
    "minimize": (1, 0.69, 0),
    "maximize": (0.24, 0.77, 0.08),
    "inactive": (0.75, 0.75, 0.75),
}


def light(path, name, hover):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 16, 16)
    c = cairo.Context(surface)
    c.arc(8, 8, 7, 0, math.tau)
    gradient = cairo.RadialGradient(8, 13, 0, 8, 10, 9)
    rgb = COLORS[name]
    for offset, factor in [(0, 0.75), (0.58, 0), (1, -0.45)]:
        gradient.add_color_stop_rgb(offset, *(v + factor * (1-v if factor > 0 else v) for v in rgb))
    c.set_source(gradient)
    c.fill_preserve()
    c.set_source_rgba(0, 0, 0, 0.5)
    c.set_line_width(1)
    c.stroke()
    c.save()
    c.translate(8, 4.8)
    c.scale(1, 0.45)
    c.arc(0, 0, 4.8, 0, math.tau)
    c.set_source_rgba(1, 1, 1, 0.8)
    c.fill()
    c.restore()
    if hover:
        c.translate(8, 8)
        if name == "close":
            c.rotate(math.pi / 4)
        c.move_to(-4, 0)
        c.line_to(4, 0)
        if name != "minimize":
            c.move_to(0, -4)
            c.line_to(0, 4)
        c.set_line_width(1.5)
        c.stroke()
    surface.write_to_png(str(path))


def write_theme(directory):
    directory.mkdir(parents=True, exist_ok=True)
    xml = ['''<metacity_theme>
    <info><name>PureX</name><author>PureX</author><copyright>PureX</copyright>
    <date>2026</date><description>Aqua</description></info>
    <frame_geometry name="frame" rounded_top_left="true" rounded_top_right="true">
      <distance name="left_width" value="3"/>
      <distance name="right_width" value="3"/>
      <distance name="bottom_height" value="4"/>
      <distance name="left_titlebar_edge" value="5"/>
      <distance name="right_titlebar_edge" value="5"/>
      <distance name="button_width" value="16"/>
      <distance name="button_height" value="16"/>
      <distance name="title_vertical_pad" value="2"/>
      <border name="title_border" left="5" right="5" top="3" bottom="3"/>
      <border name="button_border" left="2" right="2" top="4" bottom="4"/>
    </frame_geometry>
    <draw_ops name="edge">
      <rectangle color="#e6e6e6" filled="true" x="0" y="0" width="width" height="height"/>
      <rectangle color="#828282" filled="false" x="0" y="0" width="width-1" height="height-1"/>
    </draw_ops>
    <draw_ops name="bar">
      <gradient type="vertical" x="0" y="0" width="width" height="height">
        <color value="#ffffff"/><color value="#eeeeee"/><color value="#cccccc"/>
      </gradient>''']
    for y in range(3, 24, 4):
        xml.append(f'<line color="#ffffff" x1="0" y1="{y}" x2="width" y2="{y}"/>')
    xml.append('''<line color="#999999" x1="0" y1="height-1" x2="width" y2="height-1"/>
    </draw_ops>
    <draw_ops name="caption">
      <title color="#222222" x="0 `max` ((width-title_width-58)/2)" y="(height-title_height)/2"/>
    </draw_ops>''')
    for name in COLORS:
        for hover in (False, True):
            key = name + ("_over" if hover else "")
            light(directory / (key + ".png"), name, hover)
            xml.append(f'<draw_ops name="{key}"><image filename="{key}.png" x="0" y="0" width="16" height="16"/></draw_ops>')
    for focus in ("yes", "no"):
        xml.append(f'''<frame_style name="{focus}" geometry="frame">
          <piece position="entire_background" draw_ops="edge"/>
          <piece position="titlebar" draw_ops="bar"/>
          <piece position="title" draw_ops="caption"/>''')
        for button in ("close", "minimize", "maximize", "menu"):
            for state in ("normal", "pressed", "prelight"):
                op = button if focus == "yes" and button != "menu" else "inactive"
                if state != "normal" and op != "inactive":
                    op += "_over"
                xml.append(f'<button function="{button}" state="{state}" draw_ops="{op}"/>')
        xml.append('</frame_style>')
    xml.append('<frame_style_set name="all">')
    for focus in ("yes", "no"):
        for state in ("normal", "maximized", "shaded", "maximized_and_shaded"):
            resize = ' resize="both"' if state == "normal" else ""
            xml.append(f'<frame focus="{focus}" state="{state}"{resize} style="{focus}"/>')
    xml.append('</frame_style_set>')
    for kind in ("normal", "dialog", "modal_dialog", "menu", "utility", "border"):
        xml.append(f'<window type="{kind}" style_set="all"/>')
    xml.append('</metacity_theme>')
    (directory / "metacity-theme-1.xml").write_text("\n".join(xml))


def start_manager(home):
    write_theme(home / ".themes/PureX/metacity-1")
    # The window manager launches external dialog helpers. Keep their styles
    # in its temporary profile, including GTK 4 helpers such as Zenity.
    for version, stylesheet in (("3.0", "style.css"), ("4.0", "manager-alerts.css")):
        folder = home / ".config" / f"gtk-{version}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "gtk.css").write_bytes(Path(__file__).with_name(stylesheet).read_bytes())
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               XDG_DATA_HOME=str(home / ".local/share"), GSETTINGS_BACKEND="keyfile")
    env.setdefault("XAUTHORITY", os.path.expanduser("~/.Xauthority"))
    settings = {
        "theme": "PureX",
        "button-layout": "close,minimize,maximize:",
        "titlebar-uses-system-font": "false",
        "titlebar-font": "Sans Bold 10",
        "num-workspaces": "1",
        "center-new-windows": "true",
    }
    for key, value in settings.items():
        subprocess.run(["gsettings", "set", "org.mate.Marco.general", key, value],
                       env=env, check=True)
    return subprocess.Popen(["marco", "--sm-disable", "--composite"], env=env)
