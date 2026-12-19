"""Drive the guest's PS/2 keyboard through a private test-only QMP socket."""
from pathlib import Path
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import console
import lab

image = Path(sys.argv[1]).resolve()
out = image.parent / "screens"
out.mkdir(exist_ok=True)
def timeout(*_):
    raise TimeoutError("console test exceeded 55 seconds")


signal.signal(signal.SIGALRM, timeout)
signal.alarm(55)


def session(directory, art, scenario):
    client, device = socket.socketpair()
    with client, device:
        cmd = [*sys.argv[2:], "-machine", "pc-i440fx-9.2", "-cpu", "qemu32",
               "-accel", "tcg", "-m", "64M", "-smp", "1", "-bios", "bios-256k.bin",
               "-display", "none", "-nic", "none", "-no-reboot", "-monitor", "none",
               "-serial", "stdio", "-chardev", f"socket,id=test,fd={device.fileno()}",
               "-mon", "chardev=test,mode=control", *console.options(art),
               "-drive", f"file={image},format=raw,if=ide,snapshot=on"]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              pass_fds=[device.fileno()], env=dict(os.environ, TMPDIR=str(out))) as vm:
            device.close()
            stream = client.makefile("rwb", buffering=0)
            log = []

            def qmp(op, **args):
                stream.write(json.dumps(dict(execute=op, arguments=args)).encode()+b"\n")
                while True:
                    msg = json.loads(stream.readline())
                    if "event" not in msg:
                        assert "return" in msg, msg
                        return

            def shot(name):
                ppm = out / "screen.ppm"
                qmp("screendump", filename=str(ppm))
                with Image.open(ppm) as im:
                    assert im.size == (1024, 768)
                    im.save(out / (name+".png"))
                ppm.unlink()

            def press(keys, expected):
                for key in keys.split() if keys else [None]:
                    if key:
                        qmp("send-key", keys=[dict(type="qcode", data=k) for k in key.split("+")],
                            **{"hold-time": 5})
                    while True:
                        raw = vm.stdout.readline()
                        if not raw:
                            raise RuntimeError("guest exited")
                        line = raw.decode().strip()
                        log.append(line)
                        if line == "@CONFIRM":
                            assert vm.stdout.readline() == b"@EXPORT1\r\n"
                            data = lab.packet(vm.stdout)
                            assert data["trace"] == [r for r in log if r.startswith("IRQ0 ")]
                            try:
                                lab.save(directory, data)
                                vm.stdin.write(b"OK\n")
                            except OSError:
                                vm.stdin.write(b"ERR\n")
                            vm.stdin.flush()
                        if line.startswith("UI ") or line == "@CLOSE":
                            break
                    time.sleep(.012)
                assert line == expected, (keys, expected, log[-6:])

            try:
                assert "QMP" in json.loads(stream.readline())
                qmp("qmp_capabilities")
                press("", "UI WELCOME")
                shot(scenario)
                if scenario == "welcome":
                    press("tab ret", "UI PACK")
                    shot("course")
                    press("esc ret", "UI PREDICT")
                    press("x", "UI PREDICT")
                    shot("invalid")
                    press("a b a b", "UI PREDICT")
                    shot("predict")
                    press("ret s", "UI TRACE")
                    assert "SWITCH A->B" in log
                    rows = [r for r in log if r.startswith("IRQ0 ")]
                    assert "A->B expire" in rows[2]
                    shot("switch")
                    press("ret", "UI ANSWER")
                    tick = next(r.split()[1] for r in rows if "B->B solo" in r)
                    answer = f"b is alone at tick {tick} after a finishes"
                    press(" ".join("spc" if ch == " " else ch for ch in answer), "UI ANSWER")
                    shot("answer")
                    press("esc esc", "UI END")
                    shot("unsaved")
                    press("tab ret", "UI EXPORT")
                    shot("export")
                    directory.write_text("block save")
                    press("ret", "UI EXPORT")
                    shot("failure")
                    directory.unlink()
                    press("ret", "UI HISTORY")
                    [file] = directory.iterdir()
                    assert json.loads(file.read_bytes()) == dict(answer=answer, trace=rows)
                    shot("saved")
                    press("tab ret", "UI END")
                    shot("end")
                else:
                    assert not any("IRQ0 " in line for line in log)
                    press("shift+tab ret", "UI HISTORY")
                    shot(scenario+"-empty")
                    press("esc ret a b a b ret s", "UI TRACE")
                    press("esc", "UI END")
                press("tab ret", "@CLOSE")
            finally:
                vm.terminate()
                vm.wait(timeout=3)
                (out/(scenario+".log")).write_text("\n".join(log)+"\n")


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    dest = path/"exports"
    pack = image.with_suffix(".art")
    session(dest, pack, "welcome")
    [file] = dest.iterdir()
    original = file.read_bytes()
    session(dest, pack, "fresh")
    assert (out/"welcome.png").read_bytes() == (out/"fresh.png").read_bytes()
    session(dest, path/"absent", "neutral")
    if pack.stat().st_size:
        bad = path/"bad"
        data = bytearray(pack.read_bytes())
        data[-1] ^= 1
        bad.write_bytes(data)
        session(dest, bad, "corrupt")
        assert (out/"corrupt.png").read_bytes() == (out/"neutral.png").read_bytes()
    assert list(dest.iterdir()) == [file] and file.read_bytes() == original
    (out/"sample.json").write_bytes(original)
    print("PASS keyboard, trace, recovery, export, fresh sessions and optional artwork")
