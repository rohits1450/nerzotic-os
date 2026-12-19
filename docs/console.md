# Campus Lab Console

## Run locally

Extract the ZIP. Open a Linux terminal in its root. Use Python 3.11+ and
QEMU with GTK, SeaBIOS and pc-i440fx-9.2 support. The release was tested
with QEMU 10.0.13 TCG. No build tools are needed for the bundled images.

```sh
python3 scripts/console.py build/console.img ./submissions
```

Focus the QEMU window. If graphics are unavailable, run this text version
in the terminal instead. It uses the same exercise and JSON schema.

```sh
python3 scripts/lab.py build/lab.img ./submissions
```

## Student walkthrough

- Welcome starts with **Open a lab** focused. Gold outline, dark fill and
  a chevron mark the selected button. Use Tab or Shift+Tab, then Enter.
  Course packs describes the single offline exercise. My exports reports
  only the active guest's save count and draft status.
- Enter opens prediction. Type four letters, for example ABAB. Backspace
  corrects a letter. Press Enter to run the actual PIT scheduler.
- Compare the observed order with the prediction. Press S to jump to the
  next slice expiration. Up and Down inspect individual interrupts. A green
  bar marks the current row. R is the runner. The work column is cumulative
  for the outgoing worker. Tick values count guest interrupts.
- Enter opens Write answer. Use printable US keyboard characters, maximum
  120. Esc returns to the table with the draft intact. Enter reviews the
  answer and event count. Enter again confirms the save. A failed save
  retains the draft. The operator can fix the destination before retry.
- From My exports, Tab selects End session. Press Enter, then Tab and
  Enter to confirm. The default action continues working. With an unsaved
  answer there is also an Export option before Discard and end.
- Wait for QEMU to close. Repeat the launch command for a clean Welcome.
  There is no guest command for listing host files. Use an operator-owned
  destination and a supervised terminal. This prototype does not authenticate
  users or protect files against people with access to the host account.

## Build and verify

Use the text lab build prerequisites plus Pillow and Liberation Sans Regular.
On Debian the font path defaults to /usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf.
Override FONT if needed. The bundled font notice is campus/font-license.txt.

```sh
make console
make test test-console
sha256sum -c docs/source.sha256
```

The optional art pack is rebuilt by the artwork target. Missing PNGs or
profile select the text heading and neutral illustration. To run the
prebuilt console without artwork, copy console.img to another basename
without a matching .art file and pass that path to the same launcher.

## Local implementation

The guest uses QEMU standard VGA at PCI 00:02.0 with Bochs DISPI,
1024 by 768, 32-bit linear pixels. It verifies the adapter, mode and stride
before drawing. A failed probe continues into the serial workflow. The
polled i8042 keyboard uses translated set 1 with IRQ1 masked. The existing
timer interrupt path only records trace rows. The guest draws after return.
It uses the same export code as the serial lab. In graphical mode the
trusted guest sends @CONFIRM only on Confirm export, immediately before
the bounded @EXPORT1 packet. The host clears that permission after the
attempt. See docs/cpu-lab.md for limits, acknowledgements and reset.

The approved PNGs appear only on Welcome. The name follows the supplied
logo. The operator authorized local use and specified no additional credit
line. No institutional endorsement or broader distribution rights are
assumed. UI colors are functional choices. They are not official colors.

The optional opt/campus fw_cfg entry is a read-only fixed layout. It holds
ART1, a little-endian additive payload check, a 42-byte NUL-padded display
name and two RGB565 arrays (128 by 128 and 448 by 333). Its fixed size is
331186 bytes. It occupies low RAM starting at 0x30000, inside the 1 MiB
allocator exclusion for this machine. A missing entry, wrong length or
checksum failure selects neutral mode. The check detects accidental damage
only. Artwork never supplies executable code or user content.

The tests use a private QMP socket to inject keyboard events and capture
the framebuffer. The normal launcher exposes no monitor, NIC or shared
directory. Evidence includes synthetic answers, raw trace, focus states,
error recovery, new-session state and omitted or corrupt artwork. The
GTK smoke test used keyboard events in a virtual X display. A supervised
student trial and physical hardware testing are still outstanding.
