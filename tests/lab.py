"""Exercise the release runner through a keyboard terminal and two QEMU processes."""
import io
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lab import packet

image = Path(sys.argv[1])
runner = Path(__file__).resolve().parents[1] / "scripts/lab.py"


def session(directory, name, steps):
    master, slave = pty.openpty()
    with subprocess.Popen([sys.executable, runner, image, directory, *sys.argv[2:]],
                          stdin=slave, stdout=slave, start_new_session=True) as child:
        os.close(slave)
        transcript = bytearray()
        deadline = time.monotonic() + 15

        def read_until(marker):
            start = len(transcript)
            while len(transcript) == start or not transcript.endswith(marker):
                timeout = deadline - time.monotonic()
                if timeout <= 0 or not select.select([master], [], [], timeout)[0]:
                    raise TimeoutError(bytes(transcript[-600:]))
                transcript.extend(os.read(master, 4096))
            return bytes(transcript[start:]).decode().replace("\r", "")

        try:
            opening = read_until(b"> ")
            assert "Draft: (empty)" in opening

            def enter(text, expected):
                os.write(master, text.encode() + b"\n")
                response = read_until(b"> ")
                assert expected in response, response
                return response

            steps(enter)
            os.write(master, b"end\n")
            read_until(b"next session.\r\n")
            assert child.wait(timeout=2) == 0
        finally:
            os.close(master)
            if child.poll() is None:
                os.killpg(child.pid, 9)
            (image.parent / f"lab-{name}.txt").write_bytes(transcript.replace(b"\r", b"").replace(b"\033[?1049h\033[2J\033[H", b"").replace(b"\033[?1049l", b""))
    return transcript


def reject_frame(raw):
    stream = io.BytesIO(raw + b"@END\r\nnext\r\n")
    try:
        packet(stream)
    except ValueError:
        assert stream.readline() == b"next\r\n"
        return
    raise AssertionError("invalid export accepted")


def check():
    pair = (b"IRQ0 1 R->A start work=0 pc=0x0000000000000000\r\n"
            b"IRQ0 2 A->R finish work=1 pc=0x0000000000000000\r\n")
    reject_frame(b"ANSWER " + b"x"*121 + b"\r\n" + pair)
    reject_frame(b"ANSWER ok\r\n" + (b"x"*100 + b"\r\n")*45)
    reject_frame(b"ANSWER ok\r\ninvalid trace\r\n")
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp) / "submissions"
        private = "A_PRIVATE_UNEXPORTED"
        recorded = {}

        def first(enter):
            enter("ls", "Unknown command")
            enter("open", "Prediction")
            enter("ACAB", "Invalid prediction")
            enter("ABAB", "Type run")
            result = enter("run", "Observed first four slice owners: ABAB")
            trace = [r for r in result.splitlines() if r.startswith("IRQ0 ")]
            assert trace == [r for r in enter("trace", "IRQ0 1 ").splitlines() if r.startswith("IRQ0 ")]
            assert any("A->B expire" in r for r in trace) and any("B->A expire" in r for r in trace)
            assert "B->R finish" in trace[-1]
            tick = next(r.split()[1] for r in trace if "B->B solo" in r)
            answer = f"At tick {tick} B renews its slice because A has finished."
            enter("export", "Enter an answer first")
            enter("answer", "Short answer")
            enter("", "Invalid input")
            enter("x"*121, "Invalid input")
            enter(answer, "Draft updated")
            assert not directory.exists()
            directory.write_text("block directory creation")
            enter("export", "Export failed. Draft kept")
            enter("draft", answer)
            directory.unlink()
            enter("export", "Export saved")
            enter("export", "Already exported")
            enter("answer", "Short answer")
            enter(private, "Draft updated")
            enter("draft", private)
            recorded.update(answer=answer, trace=trace)

        session(directory, "A", first)
        [file] = directory.iterdir()
        original = file.read_bytes()
        assert json.loads(original) == recorded and private.encode() not in original

        def second(enter):
            enter("open " + file.name, "Unknown command")
            enter("open", "Prediction")
            enter("AAAA", "Type run")
            enter("run", "Your prediction: AAAA")
            enter("draft", "Draft: (empty)")
            enter("export", "Enter an answer first")
            enter("read " + file.name, "Unknown command")
            enter("draft", "Draft: (empty)")

        log = session(directory, "B", second)
        assert private.encode() not in log and recorded["answer"].encode() not in log
        assert list(directory.iterdir()) == [file] and file.read_bytes() == original
        # Synthetic review evidence only. The production runner does not copy files.
        (image.parent / "lab-sample.json").write_bytes(original)
        print("PASS keyboard-only A/B, invalid input, frame limits, failed save, retry, reset and export isolation")


if __name__ == "__main__":
    check()
