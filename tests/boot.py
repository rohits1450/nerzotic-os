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


async def check_rr(proc, tail, symbols):
    # QEMU records the interrupted PC and pre-interrupt ESP independently.
    hardware = re.findall(
        r"Servicing hardware INT=0x20\n\s*\d+: v=20 .*?i=0 cpl=0 IP=0008:([0-9a-f]+)"
        r" .*?SP=0010:([0-9a-f]+)", (build / "rr.int.log").read_text())
    lines = tail.decode("ascii").split("\r\n")
    if lines[-2:] != ["RR_END", ""] or not 1 <= len(hardware) == len(lines)-2 <= 64:
        raise RuntimeError("rr: missing, extra or truncated IRQ trace")
    current, remaining = "R", 0
    live = set("AB")
    work = dict.fromkeys(live, 0)
    preempted = set()
    resumed = set()
    solo = False
    for tick, (line, (pc, sp)) in enumerate(zip(lines, hardware), 1):
        match = re.fullmatch(r"IRQ0 (\d+) (.)->(.) (\w+) work=(\d+) pc=0x([0-9a-f]+)", line)
        if (not match or int(match[1]) != tick or match[2] != current
                or int(match[6], 16) != int(pc, 16)):
            raise RuntimeError(f"rr: wrong IRQ source or sequence: {line}")
        count = int(match[5])
        if tick == 1:
            target, reason = "A", "start"
            if count or not 0x20000 <= int(sp, 16) < 0x24000:
                raise RuntimeError("rr: invalid runner")
        else:
            if current not in live:
                raise RuntimeError(f"rr: ran finished task: {line}")
            base = symbols["stacks"] + "AB".index(current) * 4096
            if not base <= int(sp, 16) < base + 4096 or count < work[current]:
                raise RuntimeError(f"rr: wrong stack or regressed work: {line}")
            if current in preempted and count > work[current]:
                resumed.add(current)
            work[current] = count
            other = "B" if current == "A" else "A"
            remaining -= 1
            if match[4] == "finish":
                if count < 1000:
                    raise RuntimeError(f"rr: insufficient work: {line}")
                live.remove(current)
                target, reason = (other if live else "R"), "finish"
            elif remaining:
                target, reason = current, "continue"
            elif other in live:
                target, reason = other, "expire"
                if count:
                    preempted.add(current)
            else:
                target, reason = current, "solo"
                solo = True
        if (match[3], match[4]) != (target, reason):
            raise RuntimeError(f"rr: invalid scheduling decision: {line}")
        current = target
        if reason != "continue":
            remaining = 2
    if live or current != "R" or resumed != set("AB") or not solo:
        raise RuntimeError("rr: incomplete preemption, solo or completion proof")
    for symbol, values in [("completed", (1, 1)), ("progress", (work["A"], work["B"]))]:
        for i, value in enumerate(values):
            addr = symbols[symbol] + 4*i
            dump = await qmp(proc, "human-monitor-command",
                             **{"command-line": f"xp /1wx {addr:#x}"})
            if not re.fullmatch(rf"\s*0*{addr:x}:\s+0x{value:08x}\s*", dump):
                raise RuntimeError(f"rr: unexpected {symbol}[{i}]: {dump!r}")
    return len(hardware)


async def check_pit(proc, serial_tail, symbols, name):
    if name == "rr":
        previous = await check_rr(proc, serial_tail, symbols)
    else:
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
    if not word or int(word[1], 16) < previous or (name == "rr" and int(word[1], 16) != previous):
        raise RuntimeError(f"{name}: in-memory IRQ count disagrees with serial: {dump!r}")

    # IDTR base and limit were checked against the ELF. Paging is off.
    slot = symbols["exception_idt"] + 0x20 * 8
    handler = symbols["irq0"]
    gate = struct.pack("<HHBBH", handler & 0xffff, 0x08, 0, 0x8e, handler >> 16)
    raw = await qmp(proc, "human-monitor-command",
                    **{"command-line": f"xp /1gx {slot:#x}"})
    expected = int.from_bytes(gate, "little")
    if not re.fullmatch(rf"\s*0*{slot:x}:\s+0x{expected:016x}\s*", raw):
        raise RuntimeError(f"{name}: expected IRQ0 gate {expected:016x}, got {raw!r}")
    print(f"{name}: IDT[0x20] at {raw.strip()} -> irq0={handler:#x}")

    pic = await qmp(proc, "human-monitor-command", **{"command-line": "info pic"})
    for chip, base, mask in [(0, "20", "fe"), (1, "28", "ff")]:
        state = re.search(rf"^pic{chip}: (.*)$", pic, re.MULTILINE)
        if not state or not {f"irq_base={base}", f"imr={mask}", "isr=00"} <= set(state[1].split()):
            raise RuntimeError(f"{name}: wrong PIC routing, mask or outstanding EOI: {pic}")
    (build / (name + ".pic.log")).write_text(pic)


def check_coop(tail, symbols):
    records = tail.decode("ascii").split("\r\n")
    saved = {}

    def expect(line):
        if not records or records.pop(0) != line:
            raise RuntimeError(f"coop: expected {line!r} in {tail!r}")

    # Model each dispatch independently, including the last B-only round.
    for turn in range(4):
        for index, (task, rounds) in enumerate([("A", 2), ("B", 3)]):
            if turn > rounds:
                continue
            if turn:
                sp, value = saved[task]
                expect(f"{task} resume esp={sp} value={value}")
            else:
                value = (1, 10)[index]
            if turn == rounds:
                expect(f"{task} done")
                continue
            match = re.fullmatch(r"[AB] yield esp=(\d+) value=\d+", records[0])
            if not match:
                raise RuntimeError(f"coop: missing yield in {tail!r}")
            sp = int(match[1])
            base = symbols["stacks"] + index * 4096
            if not base <= sp < base + 4096:
                raise RuntimeError(f"coop: {task} ESP outside its stack: {sp:#x}")
            value = value * 2 + turn
            expect(f"{task} yield esp={sp} value={value}")
            saved[task] = sp, value
    if records != ["RUNNER_OK", ""]:
        raise RuntimeError(f"coop: unexpected runner exit: {records!r}")


async def run_guest(name, disk, lines, cs, ip_range, symbols=None):
    serial = build / (name + ".serial.log")
    serial.write_bytes(b"")
    expected = b"".join(s.encode() + b"\r\n" for s in lines)
    coop = name == "coop"
    timer_boot = lines == boot_lines and not coop
    marker = b"RUNNER_OK\r\n" if coop else b"PIT_OK\r\n" if timer_boot else None
    debug = []
    if name == "rr":
        marker = b"RR_END\r\n"
        debug = ["-d", "int", "-D", str(build / "rr.int.log")]
    proc = await asyncio.create_subprocess_exec(
        *vm, *debug, "-drive", f"file={disk},format=raw,if=ide,index=0,snapshot=on",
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
                prefix_ok = expected.startswith(received) or (marker and received.startswith(expected))
                if proc.returncode is not None or not prefix_ok:
                    raise RuntimeError(f"{name}: QEMU exit={proc.returncode}, serial={received!r}")
                complete = received.endswith(marker) if marker else received == expected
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
                limit = (33 if timer_boot else 32) * 8 - 1
                if not idtr or int(idtr[1], 16) != symbols["exception_idt"] or int(idtr[2], 16) != limit:
                    raise RuntimeError(f"{name}: incorrect IDT base or limit\n{regs}")
            if coop:
                ticks = await qmp(proc, "human-monitor-command",
                                  **{"command-line": f"xp /1wx {symbols['pit_ticks']:#x}"})
                if not re.fullmatch(r"\s*[0-9a-f]+:\s+0x00000000\s*", ticks):
                    raise RuntimeError(f"coop: unexpected timer activity: {ticks!r}")
                check_coop(received[len(expected):], symbols)
                if register("ESP") != 0x23ff0:
                    raise RuntimeError(f"coop: wrong runner stack\n{regs}")
            if name == "rr" and register("ESP") != 0x23ff0:
                raise RuntimeError("rr: runner stack was not restored")
            if timer_boot:
                await check_pit(proc, received[len(expected):], symbols, name)
            if timer_boot or coop:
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
    demo = elf_symbols("coop")
    await run_guest("coop", build / "coop.img", boot_lines,
                    8, {demo["kernel_after_hlt"]}, demo)
    rr = elf_symbols("rr")
    await run_guest("rr", build / "rr.img", boot_lines, 8, {rr["kernel_after_hlt"]}, rr)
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
