"""Check guest COM1 output and inspect the halted CPU via a private QMP pipe."""
import asyncio
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mkimage import pack

build = Path(sys.argv[1])
vm = sys.argv[2:]


# Reference E820 capture for the configured i440FX/SeaBIOS machine at 64 MiB.
firmware_map = [
    (0,          0x9fc00,   1),
    (0x9fc00,    0x400,     2),
    (0xf0000,    0x10000,   2),
    (0x100000,   0x3ee0000, 1),
    (0x3fe0000,  0x20000,   2),
    (0xfffc0000, 0x40000,   2),
]
boot_lines = ["BOOT1_OK", "BOOT2_OK", "IDT_READY", "KERNEL_OK", "BSS_PROBE=0",
              f"BOOTINFO version=1 records={len(firmware_map)}"]
boot_lines.extend(
    f"E820[{i}] base=0x{base:016x} length=0x{length:016x} type={kind}"
    for i, (base, length, kind) in enumerate(firmware_map)
)


def eligible_pages():
    """Enumerate whole pages independently in the machine's disjoint reference map."""
    for addr in range(1 << 20, 1 << 32, 4096):
        covered = any(t == 1 and base <= addr and addr + 4096 <= base + size
                      for base, size, t in firmware_map)
        blocked = any(t != 1 and base < addr + 4096 and addr < base + size
                      for base, size, t in firmware_map)
        if covered and not blocked:
            yield addr


candidates = eligible_pages()
proof_words = [(next(candidates), value) for value in (0x13579bdf, 0x2468ace0)]
boot_lines.extend(f"PAGE address=0x{addr:016x} readback=0x{value:016x}"
                  for addr, value in proof_words)
boot_lines.append("PAGE_ALLOC_OK")


def seeded_bss_image():
    symbols = subprocess.check_output(["nm", "-S", build / "kernel.elf"], text=True)
    probe = re.search(r"^([0-9a-f]+) 0*4 [bB] bss_probe$", symbols, re.MULTILINE)
    if not probe:
        raise RuntimeError("expected a four-byte probe in .bss")
    address = int(probe[1], 16)
    offset = address - 0x10000
    kernel = (build / "kernel.bin").read_bytes()
    if offset < len(kernel) or offset + 4 > 65536:
        raise RuntimeError("probe outside the zero-fill portion of the load window")

    # Stage 2 loads and checksums these bytes before jumping to the ordinary _start.
    seed = 0xa5c39e71
    payload = kernel.ljust(offset, b"\0") + struct.pack("<I", seed)
    disk = build / "seeded-bss.img"
    disk.write_bytes(pack((build / "stage1.bin").read_bytes(),
                          (build / "stage2.bin").read_bytes(), payload))
    print(f"seeded-bss: load 0x{seed:08x} at 0x{address:08x} before _start")
    return disk


def elf_symbols(name):
    output = subprocess.check_output(["nm", "--defined-only", build / f"{name}.elf"], text=True)
    return {symbol: int(address, 16) for address, _, symbol in
            (line.split() for line in output.splitlines())}


async def qmp(proc, command, **arguments):
    proc.stdin.write(json.dumps({"execute": command, "arguments": arguments}).encode() + b"\n")
    await proc.stdin.drain()
    while line := await proc.stdout.readline():
        response = json.loads(line)
        if "return" in response:
            return response["return"]
        if "error" in response:
            raise RuntimeError(response["error"])
    raise RuntimeError("QEMU exited before answering " + command)


async def check_pit(proc, serial_tail, symbols, name):
    records = serial_tail.split(b"\r\n")
    if len(records) != 6 or records[-2:] != [b"PIT_OK", b""]:
        raise RuntimeError(f"{name}: incomplete PIT proof: {serial_tail!r}")
    previous = 0
    for line in records[:4]:
        match = re.fullmatch(rb"PIT tick=([0-9]+)", line)
        if not match or int(match[1]) <= previous:
            raise RuntimeError(f"{name}: expected advancing PIT samples: {serial_tail!r}")
        previous = int(match[1])

    dump = await qmp(proc, "human-monitor-command",
                     **{"command-line": f"xp /1wx {symbols['pit_ticks']:#x}"})
    word = re.fullmatch(r"\s*[0-9a-f]+:\s+0x([0-9a-f]{8})\s*", dump)
    if not word or int(word[1], 16) < previous:
        raise RuntimeError(f"{name}: in-memory IRQ count disagrees with serial: {dump!r}")

    pic = await qmp(proc, "human-monitor-command", **{"command-line": "info pic"})
    for chip, base, mask in [(0, "20", "fe"), (1, "28", "ff")]:
        state = re.search(rf"^pic{chip}: (.*)$", pic, re.MULTILINE)
        if not state or not {f"irq_base={base}", f"imr={mask}", "isr=00"} <= set(state[1].split()):
            raise RuntimeError(f"{name}: wrong PIC routing, mask or outstanding EOI: {pic}")
    (build / (name + ".pic.log")).write_text(pic)


async def run_guest(name, disk, lines, cs, ip_range, symbols=None):
    serial = build / (name + ".serial.log")
    serial.write_bytes(b"")
    expected = b"".join(s.encode() + b"\r\n" for s in lines)
    timer_boot = lines == boot_lines
    proc = await asyncio.create_subprocess_exec(
        *vm, "-drive", f"file={disk},format=raw,if=ide,index=0,snapshot=on",
        "-serial", f"file:{serial}", "-qmp", "stdio",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(10):
            greeting = await proc.stdout.readline()
            if not greeting or "QMP" not in json.loads(greeting):
                raise RuntimeError("QEMU did not start")
            await qmp(proc, "qmp_capabilities")
            while True:
                received = serial.read_bytes()
                prefix_ok = expected.startswith(received) or (timer_boot and received.startswith(expected))
                if proc.returncode is not None or not prefix_ok:
                    raise RuntimeError(f"{name}: QEMU exit={proc.returncode}, serial={received!r}")
                complete = received.endswith(b"PIT_OK\r\n") if timer_boot else received == expected
                if complete:
                    regs = await qmp(proc, "human-monitor-command", **{"command-line": "info registers"})
                    if "HLT=1" in regs:
                        break
                await asyncio.sleep(0.02)

            def register(key):
                return int(re.search(rf"\b{key}\s*=\s*([0-9A-Fa-f]+)", regs)[1], 16)

            if register("CS") != cs or register("EIP") not in ip_range or register("EFL") & 0x600:
                raise RuntimeError(f"{name}: unexpected halt state\n{regs}")
            if symbols is not None:
                idtr = re.search(r"^IDT=\s*([\da-fA-F]+)\s+([\da-fA-F]+)", regs, re.MULTILINE)
                limit = 263 if timer_boot else 255
                if not idtr or int(idtr[1], 16) != symbols["exception_idt"] or int(idtr[2], 16) != limit:
                    raise RuntimeError(f"{name}: incorrect IDT base or limit\n{regs}")
            if timer_boot:
                await check_pit(proc, received[len(expected):], symbols, name)
                for addr, value in proof_words:
                    dump = await qmp(proc, "human-monitor-command",
                                     **{"command-line": f"xp /1wx {addr:#x}"})
                    if not re.fullmatch(rf"\s*0*{addr:x}:\s+0x{value:08x}\s*", dump):
                        raise RuntimeError(f"{name}: unexpected physical memory: {dump!r}")
            (build / (name + ".registers.log")).write_text(regs)
            await qmp(proc, "quit")
            if await proc.wait() or serial.read_bytes() != received:
                raise RuntimeError(f"{name}: unexpected exit or extra serial output")
            print(f"{name}: halted, CS={cs:04x} EIP={register('EIP'):08x} IF=0 DF=0")
            print(serial.read_text(), end="")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def main():
    normal = elf_symbols("kernel")
    if "test_ud2" in normal or "test_gp" in normal:
        raise RuntimeError("fault injection linked into the default image")
    disk = build / "os.img"
    await run_guest("boot", disk, boot_lines,
                    8, {normal["kernel_after_hlt"]}, normal)
    original = disk.read_bytes()
    header = (1 + ((build / "stage2.bin").stat().st_size + 511) // 512) * 512
    # Exercise a full 128 reads and a checksum loop ending at the segment boundary.
    wide = build / "max-kernel.img"
    wide.write_bytes(pack((build / "stage1.bin").read_bytes(),
                          (build / "stage2.bin").read_bytes(),
                          (build / "kernel.bin").read_bytes().ljust(65536, b"Z")))
    await run_guest("max-kernel", wide, boot_lines,
                    8, {normal["kernel_after_hlt"]}, normal)
    for name, offset, replacement, error in [
        ("bad-header", header, b"FAIL", "HEADER"),
        ("bad-length", header + 12, struct.pack("<I", 65537), "HEADER"),
        ("bad-payload", header + 512, bytes([original[header + 512] ^ 1]), "PAYLOAD"),
    ]:
        image = bytearray(original)
        image[offset:offset+len(replacement)] = replacement
        malformed = build / (name + ".img")
        malformed.write_bytes(image)
        await run_guest(name, malformed, ["BOOT1_OK", "BOOT2_ERR_" + error],
                        0, range(0x8000, 0xc000))

    await run_guest("seeded-bss", seeded_bss_image(), boot_lines, 8, {normal["kernel_after_hlt"]}, normal)

    for name, vector, error in [("ud2", 6, 0), ("gp", 13, (32 << 3) | 2)]:
        symbols = elf_symbols(name)
        site = symbols[f"test_{name}"]
        lines = ["BOOT1_OK", "BOOT2_OK", "IDT_READY",
                 f"EXCEPTION vector=0x{vector:02x} error=0x{error:08x} eip=0x{site:08x} cs=0x0008"]
        # HLT advances EIP to the byte immediately after the instruction.
        await run_guest(name, build / f"{name}.img", lines, 8,
                        {symbols["exception_after_hlt"]}, symbols)


if __name__ == "__main__":
    asyncio.run(main())
