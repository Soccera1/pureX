"""Read and write HTML bookmark files with nested folders."""
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit


class Bookmarks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.folders = []
        self.pending = ""
        self.capture = None
        self.entries = []

    def handle_starttag(self, tag, attrs):
        if tag in ("a", "h3"):
            self.capture = tag
            self.value = ""
            self.href = dict(attrs).get("href") or ""
        elif tag == "dl":
            self.folders.append(self.pending)
            self.pending = ""

    def handle_data(self, data):
        if self.capture:
            self.value += data

    def handle_endtag(self, tag):
        if tag == "dl" and self.folders:
            self.folders.pop()
        elif tag == self.capture:
            self.capture = None
            if tag == "h3":
                self.pending = self.value.strip()
            elif valid(self.href):
                folder = " / ".join(filter(None, self.folders))
                self.entries.append((self.value.strip() or self.href, self.href, folder))


def valid(url):
    try:
        uri = urlsplit(url)
        return bool(uri.scheme in ("http", "https") and uri.hostname and uri.password is None)
    except ValueError:
        return False


def read(path):
    parser = Bookmarks()
    parser.feed(path.read_text(encoding="utf-8-sig", errors="replace"))
    parser.close()
    return parser.entries


def write(path, rows):
    with path.open("w", encoding="utf-8") as file:
        print("<!DOCTYPE NETSCAPE-Bookmark-file-1>", file=file)
        print('<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">', file=file)
        print("<TITLE>Favorites</TITLE><H1>Favorites</H1><DL><p>", file=file)
        current = []
        for title, url, folder in rows:
            levels = folder.split(" / ") if folder else []
            while current != levels[:len(current)]:
                print("</DL><p>", file=file)
                current.pop()
            for name in levels[len(current):]:
                print(f"<DT><H3>{escape(name)}</H3><DL><p>", file=file)
            current = levels
            print(f'<DT><A HREF="{escape(url)}">{escape(title)}</A>', file=file)
        for _ in range(len(current) + 1):
            print("</DL><p>", file=file)
