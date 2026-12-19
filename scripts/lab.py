"""Local, one-boot COM1 relay. No guest paths, file reads or transcript logging."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

MAX_FRAME = 4096
ROW = re.compile(rb"IRQ0 (\d{1,2}) ([ABR])->([ABR]) (start|continue|expire|solo|finish) "
                 rb"work=\d{1,10} pc=0x[0-9a-f]{16}")


def packet(stream):
    """Drain one bounded frame. A missing terminator is a protocol failure."""
    size = 0
    rows = []
    for _ in range(70):
        raw = stream.readline(256)
        if not raw.endswith(b"\r\n"):
            raise RuntimeError("Broken export framing")
        if raw == b"@END\r\n":
            break
        size += len(raw)
        rows.append(raw[:-2])
    else:
        raise RuntimeError("Unterminated export")
    if size > MAX_FRAME or not 3 <= len(rows) <= 65:
        raise ValueError("Invalid export size")
    answer = re.fullmatch(rb"ANSWER ([ -~]{1,120})", rows.pop(0))
    if not answer or not answer[1].strip():
        raise ValueError("Invalid answer")
    previous = b"R"
    for tick, row in enumerate(rows, 1):
        match = ROW.fullmatch(row)
        if (not match or int(match[1]) != tick or match[2] != previous
                or (match[4] == b"start") != (tick == 1)
                or (match[3] == b"R") != (tick == len(rows))):
            raise ValueError("Invalid trace")
        previous = match[3]
    if b" finish " not in rows[-1]:
        raise ValueError("Incomplete trace")
    return {"answer": answer[1].decode(), "trace": [row.decode() for row in rows]}


def save(directory, data):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Publish a complete file once. Never replace an existing submission.
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".pending-") as out:
        out.write(json.dumps(data, indent=2).encode() + b"\n")
        out.flush()
        os.fsync(out.fileno())
        target = directory / ("cpu-" + Path(out.name).name.removeprefix(".pending-") + ".json")
        os.link(out.name, target)


def keyboard():
    print("> ", end="", flush=True)
    raw = sys.stdin.buffer.readline(122)
    if not raw:
        return b"end"
    if not raw.endswith(b"\n"):
        while raw and not raw.endswith(b"\n"):
            raw = sys.stdin.buffer.readline(122)
        return b""  # guest displays the validation error
    return raw[:-1]


def relay(vm, directory, graphics=False):
    requested = False
    while True:
        raw = vm.stdout.readline(256)
        if not raw.endswith(b"\r\n"):
            raise RuntimeError("Unexpected guest exit or invalid serial line")
        line = raw[:-2]
        if line == b"@CLOSE":
            return
        if graphics and line == b"@CONFIRM":
            requested = True
            continue
        if line == b"@ASK":
            reply = keyboard()
            requested = reply == b"export"
        elif line == b"@EXPORT1":
            try:
                data = packet(vm.stdout)
                if not requested:
                    raise ValueError("Unrequested export")
                save(directory, data)
                reply = b"OK"
            except (ValueError, OSError):
                reply = b"ERR"
            requested = False
        else:
            if not re.fullmatch(rb"[ -~]*", line):
                raise RuntimeError("Unexpected console characters")
            print(line.decode())
            continue
        vm.stdin.write(reply + b"\n")
        vm.stdin.flush()


def main(image, directory, qemu, graphics=False):
    with tempfile.TemporaryDirectory() as scratch:
        cmd = [*qemu, "-machine", "pc-i440fx-9.2", "-cpu", "qemu32", "-accel", "tcg",
               "-m", "64M", "-smp", "1", "-bios", "bios-256k.bin", "-boot", "order=c,strict=on",
               "-nic", "none", "-display", "gtk" if graphics else "none", "-monitor", "none", "-no-reboot",
               "-drive", f"file={image.resolve()},format=raw,if=ide,index=0,snapshot=on",
               "-serial", "stdio"]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              env=dict(os.environ, TMPDIR=scratch)) as vm:
            try:
                relay(vm, directory, graphics)
            finally:
                vm.terminate()
                try:
                    vm.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    vm.kill()
                    vm.wait()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("Usage: lab.py IMAGE EXPORT_DIRECTORY [qemu-system-i386 ...]")
    terminal = sys.stdout.isatty()
    if terminal:
        print("\033[?1049h\033[2J\033[H", end="", flush=True)
    try:
        main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:] or ["qemu-system-i386"])
    except KeyboardInterrupt:
        pass
    finally:
        if terminal:
            print("\033[?1049l", end="", flush=True)
    print("Workspace closed. Start a new guest for the next session.")
