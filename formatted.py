"""RTF font and color runs for TextEdit, using standard RTF 1 controls."""
import re
import struct

FLAGS = {"strong": "b", "em": "i", "u": "ul", "strike": "strike"}
HEADER = r"{\rtf1\ansi\deff0\uc1{\fonttbl"
GENERATOR = r"{\*\generator PureX;}"


def encode(text):
    parts = []
    for unit, in struct.iter_unpack("<h", text.encode("utf-16-le")):
        if unit == 10:
            parts.append(r"\line ")
        elif unit == 9:
            parts.append(r"\tab ")
        elif unit in (92, 123, 125):
            parts.append("\\" + chr(unit))
        elif 32 <= unit < 127:
            parts.append(chr(unit))
        else:
            parts.append(f"\\u{unit}?")
    return "".join(parts)


def decode(text):
    data = bytearray()
    for token in re.finditer(r"\\u(-?\d{1,5})\?|\\(line|tab) |\\([{}\\])|([^\\])", text):
        number, control, escaped, char = token.groups()
        if number:
            unit = int(number)
            if not -32768 <= unit <= 32767:
                raise ValueError("Invalid RTF character.")
            data.extend(struct.pack("<h", unit))
        elif control:
            data.extend(("\n" if control == "line" else "\t").encode("utf-16-le"))
        else:
            data.extend((escaped or char).encode("utf-16-le"))
    return data.decode("utf-16-le", "replace")


def attribute(buffer, key, value):
    name = f"{key}:{value}"
    table = buffer.get_tag_table()
    tag = table.lookup(name)
    if not tag:
        if key == "font":
            tag = buffer.create_tag(name, family=value)
        elif key == "size":
            tag = buffer.create_tag(name, size_points=int(value) / 2)
        elif key == "color":
            tag = buffer.create_tag(name, foreground=value)
        else:
            raise ValueError("Unknown text attribute.")
    return tag


def apply(buffer, key, value):
    bounds = buffer.get_selection_bounds()
    if not bounds:
        return
    def remove(tag):
        name = tag.get_property("name") or ""
        if name.startswith(key + ":"):
            buffer.remove_tag(tag, *bounds)
    buffer.get_tag_table().foreach(remove)
    buffer.apply_tag(attribute(buffer, key, value), *bounds)
    buffer.set_modified(True)


def write(buffer):
    fonts = {"Sans": 0}
    colors = {}
    runs = []
    start, end = buffer.get_bounds()
    while start.compare(end) < 0:
        limit = start.copy()
        limit.forward_to_tag_toggle(None)
        controls = []
        for tag in start.get_tags():
            name = tag.get_property("name") or ""
            key, _, value = name.partition(":")
            if key == "font":
                controls.append("f" + str(fonts.setdefault(value, len(fonts))))
            elif key == "size":
                controls.append("fs" + value)
            elif key == "color":
                controls.append("cf" + str(colors.setdefault(value, len(colors) + 1)))
            elif name in FLAGS:
                controls.append(FLAGS[name])
        prefix = "".join("\\" + word for word in controls)
        content = encode(buffer.get_text(start, limit, True))
        runs.append("{" + prefix + (" " if prefix else "") + content + "}")
        start = limit
    result = [HEADER]
    for font, index in fonts.items():
        result.append(f"{{\\f{index}\\fnil {encode(font.replace(';', ''))};}}")
    result.append(r"}{\colortbl;")
    for color in colors:
        r, g, b = bytes.fromhex(color[1:])
        result.append(f"\\red{r}\\green{g}\\blue{b};")
    result.extend(["}", GENERATOR, "\n", "\n".join(runs), "\n}"])
    return "".join(result).encode("ascii")


def read(buffer, data):
    if not data.startswith(HEADER.encode()) or GENERATOR.encode() not in data:
        return False
    tables, content = data.decode("ascii").split(GENERATOR, 1)
    fonts = {idx: decode(name) for idx, name in re.findall(r"\{\\f(\d+)\\fnil ([^;]*);\}", tables)}
    colors = {}
    for i, channels in enumerate(re.findall(r"\\red(\d+)\\green(\d+)\\blue(\d+);", tables), 1):
        colors[str(i)] = "#" + bytes(map(int, channels)).hex()
    if not content.rstrip().endswith("}"):
        return False
    runs = []
    flags = {word: key for key, word in FLAGS.items()}
    for line in content.strip()[:-1].splitlines():
        if not line:
            continue
        match = re.fullmatch(r"\{(?:((?:\\(?:fs\d+|cf\d+|f\d+|b|i|ul|strike))+) )?(.*)\}", line)
        if not match:
            return False
        names = []
        for word in (match[1] or "").split("\\")[1:]:
            if word in flags:
                names.append(flags[word])
            elif word.startswith("fs") and 1 <= int(word[2:]) <= 2048:
                names.append(attribute(buffer, "size", word[2:]).get_property("name"))
            elif word.startswith("cf") and word[2:] in colors:
                names.append(attribute(buffer, "color", colors[word[2:]]).get_property("name"))
            elif word.startswith("f") and word[1:] in fonts:
                names.append(attribute(buffer, "font", fonts[word[1:]]).get_property("name"))
            else:
                return False
        runs.append((decode(match[2]), names))
    for content, names in runs:
        buffer.insert_with_tags_by_name(buffer.get_end_iter(), content, *names)
    return True
