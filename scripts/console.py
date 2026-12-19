"""Run one graphical seat using the local text lab's snapshot and export relay."""
from pathlib import Path
import sys
import lab


def options(pack):
    flags = ["-vga", "std"]
    if pack.is_file() and pack.stat().st_size == 50 + 2*(128*128 + 448*333):
        flags.extend(["-fw_cfg", f"name=opt/campus,file={pack.resolve()}"])
    return flags


if __name__ == "__main__":
    image, directory = map(Path, sys.argv[1:3])
    qemu = sys.argv[3:] or ["qemu-system-i386"]
    lab.main(image, directory, qemu + options(image.with_suffix(".art")), True)
