from email.message import EmailMessage
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

import applications
import diskcopy
import mailservice
import vcard
from music import audio_tracks, copy_playlist
from profiles import display_profile
from scripting import interpret
from volumes import Volume, check_image, make_image


from gi.repository import Gio, GLib
import photos
import shares
import optical


class Workflows(unittest.TestCase):
    def test_display_selection(self):
        import system_controls
        output = """HDMI-1 connected primary 1920x1080+0+0
   1920x1080    60.00*+
   1280x720     60.00
DP-1 disconnected
DP-2 connected
   800x600      60.00+
"""
        self.assertEqual(system_controls.display_modes(output),
                         {"HDMI-1": {"1920x1080": True, "1280x720": False}})
        with patch.object(system_controls, "PREVIEW", True), patch.object(system_controls, "run") as run:
            with self.assertRaises(RuntimeError):
                system_controls.set_mode("HDMI-1", "1280x720")
            run.assert_not_called()

    def test_places(self):
        import places
        import sqlite3
        with patch.object(places, "database", return_value=sqlite3.connect(":memory:")):
            recent = places.Places(None)
        for i in range(12):
            recent.add("file", Path("/tmp") / str(i))
        recent.add("file", "/tmp/5")
        recent.add("favorite", "/tmp/3")
        self.assertEqual(len(recent.items("file")), 10)
        self.assertEqual(recent.items("file")[0], "/tmp/5")
        recent.clear()
        self.assertFalse(recent.items("file"))
        self.assertEqual(recent.items("favorite"), ["/tmp/3"])
        recent.remove("/tmp/3")
        self.assertFalse(recent.items("favorite"))
        recent.db.close()

    def test_camera_import(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            card = root / "DCIM"
            card.mkdir()
            dest = root / "Pictures"
            original = card / "A.png"
            Image.new("RGB", (8, 8), "red").save(original)
            (card / "link.png").symlink_to(original)
            files = [row[-1] for row in photos.scan(photos.camera_folder(root))]
            self.assertEqual(files, [original])
            photos.import_files(files, dest, True)
            self.assertTrue((dest / "A.png enhanced.png").exists())
            self.assertIn("1 already present", photos.import_files(files, dest))
            Image.new("RGB", (8, 8), "blue").save(original)
            photos.import_files(files, dest)
            self.assertEqual((dest / "A 2.png").read_bytes(), original.read_bytes())

    def test_share_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "A"
            destination = folder / "B"
            source.mkdir()
            (source / "nested").mkdir()
            (source / "nested/data").write_bytes(b"sample")
            src = Gio.File.new_for_path(str(source))
            dst = Gio.File.new_for_path(str(destination))
            cancel = Gio.Cancellable()
            shares.copy_tree(src, dst, cancel)
            self.assertEqual((destination / "nested/data").read_bytes(), b"sample")
            with self.assertRaises(GLib.Error):
                shares.copy_tree(src, dst, cancel)
            with self.assertRaises(ValueError):
                shares.copy_tree(src, src.get_child("loop"), cancel)
            cancel.cancel()
            with self.assertRaises(GLib.Error):
                shares.copy_tree(src, dst.get_child("cancelled"), cancel)

    def test_share(self):
        self.assertEqual(shares.server_uri("//host/files"), "smb://host/files")
        with self.assertRaises(ValueError):
            shares.server_uri("ftp://user:pass@host")
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "Z").mkdir()
            (Path(temp) / "A").touch()
            rows = shares.list_files(Gio.File.new_for_path(temp))
            self.assertEqual([row[0] for row in rows], ["Z", "A"])

    @unittest.skipUnless(shutil.which("xorriso") and shutil.which("ffmpeg"), "disc tools")
    def test_disc_images(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            song = root / "A=1.wav"
            with wave.open(str(song), "wb") as stream:
                stream.setparams((1, 2, 44100, 0, "NONE", ""))
                stream.writeframes(bytes(88200))
            folder = root / "Files"
            folder.mkdir()
            (folder / "item").touch()
            def listing(name):
                return subprocess.check_output(["xorriso", "-indev", root / name, "-find", "/"],
                                               stderr=subprocess.DEVNULL, text=True)
            optical.build([song, folder], "Data", root / "data.iso")
            self.assertIn("/Files/item", listing("data.iso"))
            self.assertIn("/A=1.wav", listing("data.iso"))
            optical.mp3_disc([song], root / "songs.iso")
            self.assertIn("/001 A=1.mp3", listing("songs.iso"))
            with patch.dict("os.environ", PUREX_PREVIEW="1"):
                with self.assertRaises(ValueError):
                    optical.build([song], "Preview")

    @unittest.skipUnless(shutil.which("xorriso") and shutil.which("qemu-img"), "Disk image tools unavailable")
    def test_dmg_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            content = bytes(range(256)) * 9000
            (source / "sample.bin").write_bytes(content)
            image = root / "saved.dmg"
            raw = root / "reopened.img"
            diskcopy.new_image(source, image)
            diskcopy.convert_image(image, raw)
            extracted = root / "sample.bin"
            subprocess.run(["xorriso", "-osirrox", "on", "-indev", raw, "-extract",
                            "/sample.bin", extracted], capture_output=True, check=True)
            self.assertEqual(extracted.read_bytes(), content)
    def test_contact(self):
        row = ["Test, Person", "contact@example.invalid", "0123", "Street; city", "Note " * 35]
        self.assertEqual(list(vcard.cards(vcard.encode([row]))), [row])

    @unittest.skipUnless(shutil.which("e2fsck") and shutil.which("mkfs.ext4"), "Requires e2fsprogs")
    def test_image(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "test.img"
            repaired = Path(directory) / "copy.img"
            make_image(original, 16)
            check_image(original)
            check_image(original, repaired)
            check_image(repaired)
            with self.assertRaises(FileExistsError):
                check_image(original, repaired)

    def test_volume_confirmation_conditions(self):
        volume = Volume("example", "example", "fixture", 1234, "/media/test", "ext4", False)
        with patch.dict("os.environ", PUREX_PREVIEW="1"):
            with self.assertRaises(ValueError):
                volume.check_action("Unmount")
        with patch.dict("os.environ", PUREX_PREVIEW="0"):
            with self.assertRaises(ValueError):
                volume.check_action("Erase")

    def test_script_handlers(self):
        source = """
set n to 0
repeat until n = 3
    set n to add(n, "1" as integer)
end repeat
repeat while n > 1
    log n
    set n to n - 1
end repeat
repeat
    exit repeat
end repeat
return first word of "hello world" & last item of {"?", "!"}
on add(n, increment)
    return n + increment
end add
"""
        self.assertEqual(interpret(source), [("log", "3"), ("log", "2"), ("return", "hello!")])
        with self.assertRaisesRegex(ValueError, "nested"):
            interpret("on again()\nreturn again()\nend again\nagain()")
        with self.assertRaisesRegex(ValueError, "outside"):
            interpret("exit repeat")
        with self.assertRaisesRegex(ValueError, "step limit"):
            interpret("repeat while true\nend repeat")

    def test_control_flow(self):
        source = '''
        set total to 0
        repeat with i from 1 to 5
            set total to total + i
        end repeat
        if total = 15 then
            tell application "Calculator"
                activate
            end tell
        else
            beep
        end if
        repeat with x in {"one","two"}
            log "hello--" & x -- comment
        end repeat
        return total
        '''
        self.assertEqual(interpret(source), [("activate", "Calculator"), ("log", "hello--one"),
                                             ("log", "hello--two"), ("return", "15")])
        with self.assertRaisesRegex(ValueError, "limit"):
            interpret("repeat 999999 times\nend repeat")
        source = 'display dialog "Name" default answer "Guest"\nreturn text returned of result'
        actions = interpret(source, lambda *_: {"text returned": "Sample"})
        self.assertEqual(actions[-1], ("return", "Sample"))
        script = '''tell application "Finder" to open home
        tell application "TextEdit" to make new document with properties {text:"Hello"}'''
        self.assertEqual(interpret(script), [("folder", "home"), ("document", "Hello")])

    def test_html(self):
        msg = EmailMessage()
        msg.set_content("<head>Hidden</head><p>Hi &amp; bye</p><script>hidden()</script>", subtype="html")
        self.assertEqual(mailservice.readable(msg), "Hi & bye")

    @patch("mailservice.imaplib.IMAP4_SSL")
    def test_imap(self, connect):
        server = connect.return_value.__enter__.return_value
        server.select.return_value = ("OK", [b"103"])
        server.response.return_value = ("UIDVALIDITY", [b"123"])
        def uid(command, *args):
            if command == "search":
                return "OK", [b" ".join(str(i).encode() for i in range(103))]
            return "OK", [(b"BODY", b"message")]
        server.uid.side_effect = uid
        account = dict(incoming="example.invalid", user="test", folder="INBOX", protocol="IMAP")
        messages = list(mailservice.download(account, "fixture", {"b'123':0"}))
        self.assertEqual(len(messages), 102)
        server.select.assert_called_once_with('"INBOX"', readonly=True)

    @patch("mailservice.poplib.POP3_SSL")
    def test_pop(self, connect):
        server = connect.return_value.__enter__.return_value
        server.uidl.return_value = (b"+OK", [b"1 old", b"2 new"], 0)
        server.retr.return_value = (b"+OK", [b"Hello"], 0)
        account = dict(incoming="example.invalid", user="test", protocol="POP3")
        self.assertEqual(list(mailservice.download(account, "fixture", {"old"})), [("new", b"Hello\r\n")])
        server.dele.assert_not_called()

    @unittest.skipUnless(shutil.which("transicc"), "Little CMS unavailable")
    def test_profile(self):
        with tempfile.NamedTemporaryFile(suffix=".icc") as f:
            f.write(display_profile([1, .95, 1.1]))
            f.flush()
            output = subprocess.check_output(["transicc", "-n", "-i"+f.name, "-o*Lab"],
                                             input=b"40 160 220\n", stderr=subprocess.PIPE)
            self.assertEqual(len(output.split()), 3)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Requires FFmpeg")
    def test_playlist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            song = root / "test.wav"
            with wave.open(str(song), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", ""))
                w.writeframes(bytes(16000))
            dest = copy_playlist([song], root / "copy")
            self.assertEqual((dest / "01 - test.wav").read_bytes(), song.read_bytes())
            with self.assertRaises(FileExistsError):
                copy_playlist([song], dest)
            track, = audio_tracks([song], root)
            with wave.open(str(track)) as w:
                self.assertEqual((w.getnchannels(), w.getframerate(), w.getsampwidth()), (2, 44100, 2))
