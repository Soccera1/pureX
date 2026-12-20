"""Address Book interchange with vCard 3 text files."""
import re


def decode(value):
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] in ("n", "N") else m[1], value)


def parts(value):
    fields = re.split(r"(?<!\\);", value)
    return [decode(field) for field in fields if field]


def cards(data):
    contact = None
    for line in re.sub(r"\r?\n[ \t]", "", data).splitlines():
        header, _, value = line.partition(":")
        key = header.split(";")[0].split(".")[-1].upper()
        if key == "BEGIN" and value.upper() == "VCARD":
            contact = {}
        elif contact is None:
            continue
        elif key == "END" and value.upper() == "VCARD":
            name = contact.get("FN") or contact.get("N") or contact.get("EMAIL")
            if name:
                yield [name] + [contact.get(k, "") for k in ("EMAIL", "TEL", "ADR", "NOTE")]
            contact = None
        elif key == "ADR":
            contact.setdefault(key, ", ".join(parts(value)))
        elif key == "N":
            contact.setdefault(key, " ".join(reversed(parts(value))))
        elif key in ("FN", "NOTE", "TEL", "EMAIL"):
            contact.setdefault(key, decode(value))


def escape(value):
    return (value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r", "").replace("\n", "\\n"))


def fold(line):
    length = 0
    result = []
    for char in line:
        size = len(char.encode())
        if length + size > 75:
            result.append("\r\n ")
            length = 1
        result.append(char)
        length += size
    return "".join(result)


def encode(rows):
    lines = []
    for row in rows:
        name, email, phone, address, note = map(escape, row)
        lines.extend(["BEGIN:VCARD", "VERSION:3.0", "FN:" + name, "N:" + name + ";;;;",
                      "EMAIL:" + email, "TEL:" + phone, "ADR:;;" + address + ";;;;",
                      "NOTE:" + note, "END:VCARD"])
    return "".join(fold(line) + "\r\n" for line in lines)
