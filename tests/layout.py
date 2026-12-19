"""Check the actual image, linked kernel and packer's boundary cases."""
from pathlib import Path
import re
import struct
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mkimage import pack

build = Path(sys.argv.pop(1))


class Layout(unittest.TestCase):
    def test_disk_extents(self):
        stage1, stage2, kernel, image = (
            (build / name).read_bytes()
            for name in ("stage1.bin", "stage2.bin", "kernel.bin", "os.img")
        )
        self.assertEqual(len(stage1), 512)
        self.assertEqual(stage1[-2:], b"\x55\xaa")
        self.assertEqual(image[:512], stage1)
        header_lba = 1 + (len(stage2) + 511) // 512
        header = header_lba * 512
        self.assertLessEqual(header_lba - 1, 32)
        self.assertEqual(image[512:header], stage2.ljust(header - 512, b"\0"))
        fields = struct.unpack_from("<4sHHIIIII", image, header)
        count = (len(kernel) + 511) // 512
        self.assertEqual(fields, (b"COS1", 1, 28, header_lba + 1, len(kernel),
                                  count, 0x10000, sum(kernel)))
        self.assertEqual(image[header+28:header+512], bytes(512-28))
        self.assertLessEqual(count, 128)
        self.assertEqual(image[header+512:], kernel.ljust(count * 512, b"\0"))

    def test_packing_limits(self):
        boot = bytes(510) + b"\x55\xaa"
        for args in [(boot[:-1], b"s", b"k"), (bytes(512), b"s", b"k"),
                     (boot, b"", b"k"), (boot, bytes(16385), b"k"),
                     (boot, b"s", b""), (boot, b"s", bytes(65537))]:
            with self.subTest(sizes=list(map(len, args))), self.assertRaises(ValueError):
                pack(*args)
        self.assertEqual(len(pack(boot, bytes(16384), bytes(65536))), 162 * 512)
        self.assertEqual(len(pack(boot, bytes(513), bytes(513))), 6 * 512)

    def test_freestanding_elf(self):
        elf = build / "kernel.elf"
        details = subprocess.check_output(["readelf", "-Whlr", elf], text=True)
        self.assertRegex(details, r"Class:\s+ELF32")
        self.assertRegex(details, r"Type:\s+EXEC")
        self.assertRegex(details, r"Machine:\s+Intel 80386")
        self.assertRegex(details, r"Entry point address:\s+0x10000\b")
        self.assertIsNone(re.search(r"\b(INTERP|DYNAMIC)\b", details))
        self.assertIn("There are no relocations", details)
        self.assertEqual(subprocess.check_output(["nm", "-u", elf]), b"")


if __name__ == "__main__":
    unittest.main(verbosity=2)
