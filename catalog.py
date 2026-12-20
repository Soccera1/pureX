"""Launch names, menu titles, and freedesktop associations for the bundled clients."""
from dataclasses import dataclass


@dataclass(frozen=True)
class App:
    title: str
    icon: str
    module: str
    types: tuple = ()


APPS = {
    "Explorer": App("Internet Explorer", "web", "browser",
                    ("x-scheme-handler/http", "x-scheme-handler/https", "text/html", "application/xhtml+xml")),
    "AddressBook": App("Address Book", "book", "organizer", ("text/vcard", "text/x-vcard")),
    "Calculator": App("Calculator", "calculator", "organizer"),
    "Clock": App("Clock", "clock", "organizer"),
    "Stickies": App("Stickies", "note", "organizer"),
    "Mail": App("Mail", "mail", "organizer", ("message/rfc822", "x-scheme-handler/mailto")),
    "Chess": App("Chess", "chess", "board"),
    "Reader": App("Acrobat Reader", "pdf", "media", ("application/pdf",)),
    "QuickTime": App("QuickTime Player", "quicktime", "media",
                     ("video/mp4", "video/quicktime", "video/x-matroska", "video/webm", "video/x-msvideo")),
    "iTunes": App("iTunes", "music", "media",
                  ("audio/mpeg", "audio/flac", "audio/x-wav", "audio/ogg", "audio/mp4")),
    "DVDPlayer": App("DVD Player", "disc", "media"),
    "iMovie": App("iMovie", "movie", "media"),
    "ImageCapture": App("Image Capture", "camera", "media"),
    "ScriptEditor": App("Script Editor", "edit", "tools"),
    "ScriptRunner": App("Script Runner", "terminal", "tools"),
    "InternetConnect": App("Internet Connect", "network", "tools"),
    "AirPortAdmin": App("AirPort Admin Utility", "network", "tools"),
    "AirPortSetup": App("AirPort Setup Assistant", "network", "tools"),
    "SystemProfiler": App("Apple System Profiler", "desktop", "tools"),
    "ColorSync": App("ColorSync Utility", "color", "tools"),
    "Console": App("Console", "terminal", "tools"),
    "CPUMonitor": App("CPU Monitor", "monitor", "tools"),
    "DigitalColorMeter": App("DigitalColor Meter", "color", "tools"),
    "DirectorySetup": App("Directory Setup", "home", "tools"),
    "DiskCopy": App("Disk Copy", "disc", "tools", ("application/x-cd-image", "application/x-apple-diskimage")),
    "DiskUtility": App("Disk Utility", "disk", "tools"),
    "DisplayCalibrator": App("Display Calibrator", "desktop", "tools"),
    "Grab": App("Grab", "desktop", "tools"),
    "Installer": App("Installer", "apps", "tools"),
    "JavaWebStart": App("Java Web Start", "web", "tools", ("application/x-java-jnlp-file",)),
    "KeyCaps": App("Key Caps", "keys", "tools"),
    "KeychainAccess": App("Keychain Access", "keys", "tools"),
    "NetInfo": App("NetInfo Manager", "home", "tools"),
    "NetworkUtility": App("Network Utility", "network", "tools"),
    "PrintCenter": App("Print Center", "printer", "tools"),
    "ProcessViewer": App("Process Viewer", "monitor", "tools"),
    "Expander": App("StuffIt Expander", "folder", "tools",
                    ("application/zip", "application/x-tar", "application/x-compressed-tar",
                     "application/x-bzip-compressed-tar", "application/x-xz-compressed-tar",
                     "application/x-stuffit", "application/x-stuffitx")),
    "TextEdit": App("TextEdit", "edit", "", ("text/plain", "application/rtf", "text/rtf")),
    "Preview": App("Preview", "desktop", "", ("image/png", "image/jpeg", "image/gif", "image/bmp", "image/tiff")),
    "Terminal": App("Terminal", "terminal", ""),
}
HANDLERS = {kind: key for key, app in APPS.items() for kind in app.types}
