# CPU Scheduling • local serial lab

From the extracted release directory on Linux, use Python 3.11+ and
qemu-system-i386 with SeaBIOS and the pc-i440fx-9.2 machine available.
The tested emulator was QEMU 10.0.13 with TCG. No root access is needed.

```sh
python3 scripts/lab.py build/lab.img ./submissions
```

To build from source, install GCC with i386 code generation, binutils,
NASM and Make. Run `make lab EXPORT_DIR=./submissions`. Run `make test-lab`
for just the lab or `make test` for the complete suite. The release also
includes the source for offline rebuilds. Add QEMU firmware directories
after the executable if a locally extracted QEMU needs them.

## Keyboard walkthrough

1. Type `open` and press Enter. Read the task budgets and two-tick rule.
2. Predict four slice owners using four uppercase letters from A and B.
3. Type `run`. Compare your prediction with the first four observed owners.
   Read the IRQ0 rows. Tick numbers count interrupts. Work is the outgoing
   worker's counter. Look for the first finish and the next solo event.
4. Use `trace` to repeat the same captured trace. Type `answer`, press
   Enter and type your explanation with a tick number. Use `draft` to
   inspect it. Another answer replaces the draft.
5. Type `export`. Wait for confirmation. On failure the draft stays
   available. Have the operator fix the destination and retry before exit.
6. Type `end` at any prompt. It is a reserved word. Wait for the host
   closure message. Launch the same command again for the next student.

The guest contains the instructions, prompts and scheduler. The local
terminal supplies line editing and echo. Use a fresh terminal per student
where history matters. The runner requests an alternate screen, but cannot
erase external scrollback, recordings or host access. A fresh QEMU process
uses a fresh snapshot, one CPU, no NIC, no monitor and no shared host path.
The guest has no command to read or list submissions. This is a supervised
local demo. Use a trusted operator-owned destination. Do not give students
access to the host shell or other users' files.

## COM1 protocol version 1

115200 8N1. Guest lines end in CRLF. Host replies end in LF. All control
records occupy complete lines. The relay accepts printable console output.
Only a guest `@ASK` reads a keyboard line. The guest rejects blank lines,
control characters and input over 120 printable ASCII characters. The host
drains longer lines without forwarding their suffix. Input is never
interpreted as a host command. EOF sends end.

Following an explicit `export` the guest sends this frame using its existing
trace buffer. The answer is prefixed so it cannot create a control record.

```text
@EXPORT1
ANSWER <one printable line>
IRQ0 <tick> <from>-><to> <reason> work=<counter> pc=0x<16 lowercase hex digits>
... more IRQ0 rows ...
@END
```

The answer and trace payload including CRLF is limited to 4096 bytes.
There are 2–64 trace rows. Tick numbers start at 1. Each source must match
the preceding destination. The first row starts at R and the last finishes
at R. The relay checks framing, size and syntax. It acknowledges a complete
save with OK and a rejected frame or storage error with ERR. Malformed
transport outside the bounded envelope (missing line boundary in 255 bytes
or no terminator in 70 records) aborts the runner. A disconnected guest is
not recoverable. The trusted image emits complete frames.

The host creates a private temporary file in the chosen directory, writes
and syncs the JSON, then publishes it with a new host-generated cpu-*.json
hard link. Use a local filesystem supporting hard links. Exports contain
only answer and trace. No automatic export, submission browsing, network,
authentication or crash-recovery service is provided. A later edited
answer can be explicitly exported again. Each file remains independent.

Only tests capture transcripts, using synthetic input. See evidence/lab-A.txt,
evidence/lab-B.txt and evidence/lab-sample.json in the release. The tests
exercise two fresh terminals and guests against one temporary destination.
They block directory creation for the first export, retry with the same draft,
then leave a different draft unexported. Session B tries the exact filename.
The test compares A's original bytes again after B exits.
