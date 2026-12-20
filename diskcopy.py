"""Single-segment UDIF images containing an HFS+/ISO hybrid filesystem.

Format notes and field layout
https://docs.rs/udif/latest/udif/format/
https://reverseengineering.wiki/index.php/Format:Apple_Disk_Image_(UDIF)
"""
import os
from pathlib import Path
import plistlib
from struct import pack
import subprocess
import tempfile
import uuid
import zlib


SECTOR = 512
BLOCK = 2048 * SECTOR


def checksum(crc):
    return pack(">III124x", 2, 32, crc)


def compress_image(source, destination):
    """Write independent sector runs so readers can seek without inflating the whole image."""
    runs = []
    sectors = 0
    image_crc = 0
    data_crc = 0
    with source.open("rb") as stream, destination.open("xb") as output:
        while block := stream.read(BLOCK):
            if len(block) % SECTOR:
                raise ValueError("Disk image does not end on a sector boundary.")
            count = len(block) // SECTOR
            compressed = zlib.compress(block)
            runs.append(pack(">IIQQQQ", 0x80000005, 0, sectors, count, output.tell(), len(compressed)))
            sectors += count
            image_crc = zlib.crc32(block, image_crc)
            data_crc = zlib.crc32(compressed, data_crc)
            output.write(compressed)
        length = output.tell()
        runs.append(pack(">IIQQQQ", 0xffffffff, 0, sectors, 0, length, 0))
        header = pack(">4sIQQQII24x", b"mish", 1, 0, sectors, 0, BLOCK // SECTOR, 0xfffffffe)
        mapping = header + checksum(image_crc) + pack(">I", len(runs)) + b"".join(runs)
        entry = {"Attributes": "0x0050", "Data": mapping, "ID": "-2", "Name": "Whole Disk"}
        plist = plistlib.dumps({"resource-fork": {"blkx": [entry]}})
        output.write(plist)
        trailer = pack(">4sIII5QII16s", b"koly", 4, 512, 1, 0, 0, length, 0, 0, 1, 1, uuid.uuid4().bytes)
        trailer += checksum(data_crc) + pack(">QQ120x", length, len(plist))
        trailer += checksum(zlib.crc32(pack(">I", image_crc)))
        trailer += pack(">IQ12x", 1, sectors)
        output.write(trailer)


def new_image(folder, destination):
    if destination.exists() or destination.resolve().is_relative_to(folder.resolve()):
        raise ValueError("Choose a new filename outside the source folder.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        raw = Path(temp) / "disc.iso"
        result = subprocess.run(["xorriso", "-as", "mkisofs", "-R", "-hfsplus", "-o", raw, folder],
                                capture_output=True, text=True)
        if result.returncode:
            raise ValueError(result.stderr)
        if destination.suffix.lower() == ".dmg":
            image = Path(temp) / "disc.dmg"
            compress_image(raw, image)
        else:
            image = raw
        os.link(image, destination)
    return "Created " + str(destination)


def convert_image(source, destination):
    if destination.exists():
        raise ValueError("Choose a new filename for the raw image.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        raw = Path(temp) / "disc.img"
        subprocess.run(["qemu-img", "convert", "-f", "dmg", "-O", "raw", source, raw], check=True)
        os.link(raw, destination)
    return "Converted to " + str(destination)
