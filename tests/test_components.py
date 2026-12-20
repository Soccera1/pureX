from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib

import fileops
import system_controls as host


class Files(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.trash = self.home / "Trash/files"
        self.trash.mkdir(parents=True)
        (self.home / "Trash/info").mkdir()

    def test_folder_copy(self):
        folder = self.home / "Folder"
        folder.mkdir()
        (folder / "text").write_text("one")
        (folder / "link").symlink_to("text")
        fileops.copy(folder, self.trash)
        self.assertEqual((self.trash / "Folder/text").read_text(), "one")
        self.assertTrue((self.trash / "Folder/link").is_symlink())
        with self.assertRaises(FileExistsError):
            fileops.copy(folder, self.trash)
        with self.assertRaises(ValueError):
            fileops.copy(folder, folder)

    def test_comment(self):
        item = self.home / "document"
        item.touch()
        try:
            fileops.write_comment(item, "Café")
        except OSError as exc:
            self.skipTest(f"Extended attributes unavailable: {exc}")
        target = self.home / "moved"
        item.rename(target)
        self.assertEqual(fileops.comment(target), "Café")
        fileops.write_comment(target, "")
        self.assertEqual(fileops.comment(target), "")

    def test_restore(self):
        item = self.trash / "report"
        item.write_text("saved")
        target = self.home / "My report"
        fileops.metadata(item).write_text("[Trash Info]\nPath=" + target.as_uri()[7:] + "\n")
        target.write_text("new")
        with self.assertRaises(GLib.Error):
            fileops.restore(item)
        self.assertEqual(target.read_text(), "new")
        target.unlink()
        fileops.restore(item)
        self.assertEqual(target.read_text(), "saved")
        self.assertFalse(fileops.metadata(item).exists())

    def test_alias_and_duplicate(self):
        original = self.home / "document.txt"
        original.write_text("before")
        link = fileops.duplicate(original, True)
        copied = fileops.duplicate(original)
        original.write_text("after")
        self.assertEqual(link.read_text(), "after")
        self.assertEqual(copied.read_text(), "before")
        self.assertEqual(fileops.duplicate(original).name, "document copy 2.txt")

    def test_empty_uses_snapshot_and_preserves_link_target(self):
        (self.trash / "folder").mkdir()
        target = self.home / "safe"
        target.mkdir()
        link = self.trash / "link"
        link.symlink_to(target)
        items = list(self.trash.iterdir())
        other = self.trash / "other"
        other.touch()
        fileops.empty(items)
        self.assertTrue(other.exists())
        self.assertTrue(target.exists())
        self.assertFalse(link.is_symlink())


@patch.object(host, "PREVIEW", False)
@patch.object(host, "run")
class SystemControls(unittest.TestCase):
    def test_lock_and_power(self, run):
        run.return_value = "('no',)"
        with self.assertRaises(RuntimeError):
            host.check_power("Reboot")
        run.reset_mock()
        with patch.object(host.shutil, "which", return_value="/usr/bin/i3lock"):
            host.lock()
            run.assert_called_once_with("i3lock", "-c", "164b8e")
        for method in ("PowerOff", "Reboot", "Suspend"):
            host.power(method)
            self.assertEqual(run.call_args.args[-2:], ("org.freedesktop.login1.Manager." + method, "true"))
        with self.assertRaises(ValueError):
            host.power("Unknown")

    def test_preview(self, run):
        with patch.object(host, "PREVIEW", True):
            host.lock()
            host.power("Suspend")
            host.set_sound("50%")
            host.switch_network("id", False)
        run.assert_not_called()

    def test_audio(self, run):
        with patch.object(host.shutil, "which", return_value="pactl"):
            run.side_effect = ["Volume: front-left: 32768 /  50% / -18.05 dB", "Mute: yes"]
            self.assertEqual(host.volume(), (50, True))
            run.side_effect = None
            host.set_sound("toggle")
            run.assert_called_with("pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle")
        with patch.object(host.shutil, "which", return_value=None):
            run.return_value = "Volume: 0.75"
            self.assertEqual(host.volume(), (75, False))
            host.set_sound("60%")
            run.assert_called_with("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "60%")

    def test_profiles(self, run):
        run.side_effect = ["a:Office: wired\nb:Home", "b"]
        self.assertEqual(host.network(), [("Office: wired", "a", False), ("Home", "b", True)])
        run.side_effect = None
        host.switch_network("a", False)
        host.switch_network("b", True)
        self.assertEqual(run.call_args_list[-2:], [
            call("nmcli", "--wait", "10", "connection", "up", "uuid", "a"),
            call("nmcli", "--wait", "10", "connection", "down", "uuid", "b"),
        ])
