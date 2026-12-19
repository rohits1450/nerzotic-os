"""Pack the four extents of the College OS v1 raw BIOS image."""
import argparse
from pathlib import Path
import struct

SECTOR = 512
HEADER = struct.Struct("<4sHH5I")


def sectors(size):
    return (size + SECTOR - 1) // SECTOR


def padded(data):
    return data.ljust(sectors(len(data)) * SECTOR, b"\0")


def pack(stage1, stage2, kernel):
    if len(stage1) != SECTOR or stage1[-2:] != b"\x55\xaa":
        raise ValueError("stage 1 must be one signed BIOS sector")
    if not 0 < len(stage2) <= 0x4000:
        raise ValueError("stage 2 exceeds the loader reservation or is empty")
    if not 0 < len(kernel) <= 0x10000:
        raise ValueError("kernel exceeds the load reservation or is empty")
    kernel_lba = 2 + sectors(len(stage2))
    header = HEADER.pack(b"COS1", 1, HEADER.size, kernel_lba, len(kernel),
                         sectors(len(kernel)), 0x10000, sum(kernel))
    return stage1 + padded(stage2) + padded(header) + padded(kernel)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stage1", "stage2", "kernel", "image"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.image.write_bytes(pack(args.stage1.read_bytes(), args.stage2.read_bytes(),
                                args.kernel.read_bytes()))
