import io
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile

import applications
from automation import interpret
from board import position, reply
from media import export_movie
from tools import unpack


class AppTests(unittest.TestCase):
    def test_scripts(self):
        program = 'set noun to "Alice & Bob"\nlog "Hello " & noun\nreturn 2\nbeep'
        self.assertEqual(interpret(program), [("log", "Hello Alice & Bob"), ("return", "2")])
        with self.assertRaisesRegex(ValueError, "Line 2"):
            interpret("beep\nunknown command")

    def test_archives(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            with zipfile.ZipFile(base / "test.zip", "w") as archive:
                archive.writestr("folder/a", b"one")
            unpack(base / "test.zip", base / "out")
            self.assertEqual((base / "out/folder/a").read_bytes(), b"one")
            with self.assertRaises(FileExistsError):
                unpack(base / "test.zip", base / "out")
            with tarfile.open(base / "unsafe.tar", "w") as archive:
                archive.addfile(tarfile.TarInfo("../outside"), io.BytesIO())
            with self.assertRaises(ValueError):
                unpack(base / "unsafe.tar", base / "more")
            self.assertFalse((base / "outside").exists())

    @unittest.skipUnless(shutil.which("stockfish"), "Stockfish is optional")
    def test_chess(self):
        _, moves, check = position([])
        self.assertEqual(len(moves), 20)
        self.assertFalse(check)
        self.assertIn(reply([], 1), moves)
        _, moves, check = position(["f2f3", "e7e5", "g2g4", "d8h4"])
        self.assertTrue(check)
        self.assertFalse(moves)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_movie(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "input.mp4"
            result = Path(temp) / "edited.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                            "color=c=blue:s=160x120:d=1", "-pix_fmt", "yuv420p", source], check=True)
            export_movie([[str(source), .2, .6], [str(source), .6, .9]], result)
            length = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                              "format=duration", "-of", "csv=p=0", result])
            self.assertAlmostEqual(float(length), .7, delta=.15)
            soundtrack = Path(temp) / "sound.wav"
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi",
                            "-i", "sine=frequency=440:duration=2", soundtrack], check=True)
            export_movie([[str(source), 0, 1], [str(source), 0, 1]], result,
                         dict(transition="Dissolve", seconds=.3, title="100% PureX",
                              music=str(soundtrack), narration=str(soundtrack), narration_start=.5, size="Standard"))
            length = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                              "format=duration", "-of", "csv=p=0", result])
            self.assertAlmostEqual(float(length), 1.7, delta=.15)
            edits = dict(effect="Black and white", speed=.5, caption="Test 100%", level=.5,
                         insert=str(source), offset=1)
            export_movie([[str(source), 0, 1, edits],
                          [str(source), 0, 1, dict(transition="Wipe", effect="Sepia")]],
                         result, dict(size="Standard", seconds=.25))
            def pixel_at(second):
                return subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(second),
                                                "-i", result, "-frames:v", "1", "-vf", "scale=1:1",
                                                "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
            gray = pixel_at(.5)
            self.assertLess(max(gray) - min(gray), 5)
            self.assertGreater(pixel_at(1.4)[2], 180)
            photo = Path(temp) / "photo.png"
            from PIL import Image
            Image.new("RGB", (72, 72), "yellow").save(photo)
            export_movie([[str(photo), 0, .6, {"effect": "Ripple"}]], result, {"size": "Standard"})
            self.assertGreater(pixel_at(.4)[0], 130)
            for fmt, expected in [("PAL DV", "720,576"), ("NTSC DV", "720,480"), ("QuickTime", "640,480")]:
                target = Path(temp) / ("clip.mov" if fmt == "QuickTime" else "clip.dv")
                export_movie([[str(source), 0, .5]], target, {"size": "Standard"}, fmt)
                dimensions = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                                      "-show_entries", "stream=width,height", "-of",
                                                      "csv=p=0", target], text=True)
                self.assertEqual(dimensions.strip(), expected)
            with self.assertRaises(ValueError):
                export_movie([[str(source), 0, 1, dict(effect="invalid")]], result)
