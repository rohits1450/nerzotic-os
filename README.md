# Nerzotic OS · Unfinished readme (not final)

The periodic PIT slice of milestone 2 boots a 6,144-byte raw IDE disk image with an accompanying symbolic 32-bit kernel ELF. The kernel installs a 32-entry protected-mode IDT, reports the firmware map, allocates two 4 KiB physical pages, and prints their addresses and readbacks over COM1. After the allocator check it enables IRQ0 and prints four tick samples from foreground C. The verified target is a single QEMU i440FX CPU with SeaBIOS, 64 MiB of RAM and COM1. The default PIT image uses no branding assets.

## Private browser pilot

See the [single-host operating guide](pilot/README.md) for the two-seat CPU Scheduling pilot, synthetic sign-in, timetable, queue, reset and recovery. The service binds to loopback. The pinned image comes from the existing serial lab. Student devices need only a browser.

## Campus Lab Console

Use `make console` for the guest framebuffer or `make lab` for text. See the
[keyboard walkthrough and optional artwork](docs/console.md). Run
`make test-console` for graphical keyboard and reset checks.

## Offline CPU Scheduling lab

Run `make lab` in a terminal. Type `open` to start. The [keyboard guide and COM1 protocol](docs/cpu-lab.md) cover predictions, trace inspection, answers, export and clean session teardown. The default host destination is `build/exports/`. Run `make test-lab` for the two-session check.

## Reproduce the build and tests

Run from the directory containing this Makefile. The test harness requires Python 3.11 or later.

```sh
set -eu
make -B -j4
make test
bash tests/inspect-handoff.sh
rebuild_dir=$(mktemp -d)
make -j4 BUILD="$rebuild_dir"
cmp build/os.img "$rebuild_dir/os.img"
cmp build/kernel.elf "$rebuild_dir/kernel.elf"
sha256sum build/os.img "$rebuild_dir/os.img" build/kernel.elf "$rebuild_dir/kernel.elf"
sha256sum -c docs/source.sha256
```

Both comparisons passed with the tool versions below. The image SHA-256 was `4689858085b075e698656d19ed46822101fc5873811409bc4ed186b5a2a1a513`. The ELF SHA-256 was `759025352f7ca72804e70ac7a8e1b898cd6bfe8900f6057c2f07374d1dc21b2e`. The build uses fixed link/load addresses, deterministic zero padding, and no timestamps, UUIDs or linker build ID.

`make run` boots the image with COM1 on the terminal. This is the equivalent command from the workspace root.

```sh
TMPDIR="$PWD/build" qemu-system-i386 -machine pc-i440fx-9.2 -cpu qemu32 -accel tcg -m 64M -smp 1 \
  -bios bios-256k.bin -boot order=c,strict=on -nic none -display none -no-reboot \
  -drive file=build/os.img,format=raw,if=ide,index=0,snapshot=on -monitor none -serial stdio
```

The guest halts after printing. Use `make test` for an unattended run that also verifies the halt and exits QEMU. QEMU puts temporary disk writes in a snapshot under the build directory. All test images are disposable regular files.

## Recorded checks

`make test` runs seven allocator test groups, three layout/ELF tests, a round-robin fixture and twelve QEMU boots including two fresh lab sessions. The native allocator tests cover exact exhaustion, low and unaligned ranges, unsorted duplicates and reservations, the 4 GiB boundary, maximal fragmentation, malformed inputs and repeated initialization. After each successful boot, QEMU checks both physical words independently of the guest serial output. The allocator API, reservation accounting and error behavior are in [the memory-layout documentation](docs/boot-abi.md#physical-page-allocator).

`tests/layout.py` checks the emitted sectors, BIOS signature, padding, header metadata, size limits and ELF. The kernel is ELF32/i386 EXEC, entry point 0x10000, with no interpreter, dynamic section, remaining relocations or undefined symbols. The linker receives only our assembly and C objects.

`tests/boot.py` requires the entire serial stream to match and queries QEMU over a private pipe for the CPU state. Within ten seconds per run, the CPU must reach HLT with IF=DF=0 and CS:EIP inside the expected stage. A reboot, unexpected exit, extra output or timeout fails the test. The harness terminates each emulator. The timer smoke check requires four increasing foreground samples, compares all eight bytes of the live vector 0x20 gate with the expected selector, attributes and ELF `irq0` address, reads the tick counter, verifies PIC masks, vector bases and EOI state, and checks the final halt address against the ELF. The sample values may vary. Raw captures are under `build/<case>.serial.log`, `build/<case>.registers.log` and, for timer boots, `build/<case>.pic.log`. See [the PIT setup and test contract](docs/boot-abi.md#periodic-pit-interrupt).

| Case | Guest COM1 lines, in order | Halt location CS:EIP |
| --- | --- | --- |
| boot | BOOT1_OK → BOOT2_OK → IDT_READY → KERNEL_OK → probe and map → page readbacks → PAGE_ALLOC_OK → four ticks → PIT_OK | 0008:0001001c |
| max-kernel, extended to exactly 128 sectors | BOOT1_OK → BOOT2_OK → IDT_READY → KERNEL_OK → probe and map → page readbacks → PAGE_ALLOC_OK → four ticks → PIT_OK | 0008:0001001c |
| bad-header, replaced magic | BOOT1_OK → BOOT2_ERR_HEADER | 0000:000081bd |
| bad-length, declared 65,537 bytes | BOOT1_OK → BOOT2_ERR_HEADER | 0000:000081bd |
| bad-payload, changed one payload bit | BOOT1_OK → BOOT2_ERR_PAYLOAD | 0000:000081bd |
| seeded-bss, four nonzero probe bytes loaded from disk | BOOT1_OK → BOOT2_OK → IDT_READY → KERNEL_OK → probe and map → page readbacks → PAGE_ALLOC_OK → four ticks → PIT_OK | 0008:0001001c |
| ud2, invalid opcode | BOOT1_OK → BOOT2_OK → IDT_READY → EXCEPTION vector=0x06 | 0008:00010157 |
| gp, out-of-limit IDT index | BOOT1_OK → BOOT2_OK → IDT_READY → EXCEPTION vector=0x0d | 0008:00010157 |

The default image boots through the page and timer proofs. The two test-only images have separate symbolic ELFs and fault before the kernel success message. QEMU tests resolve each fault site and the panic loop's post-HLT address from the matching ELF. See [the exception frame and delivery tests](docs/boot-abi.md#protected-mode-exceptions).

The successful guest streams must include `BSS_PROBE=0`, the boot-info version, the count and all six reference records for the tested machine. The seeded image places `0xa5c39e71` at the address of the four-byte ELF .bss symbol. Stage 2 loads this word before the standard entry clears .bss. C performs a volatile read and rejects a nonzero value.

The supplemental GDB check (`bash tests/inspect-handoff.sh` after `make test`) observed the word at 0x11120 before clearing and at C entry. Separate debugger runs checked nonzero upper halves of both 64-bit fields and rejection of version 2, stride 24, and record counts 0 and 33. Those altered handoffs are synthetic. The normal COM1 capture in `build/boot.serial.log` contains the original firmware records.

For a paused VM use `make debug`, then open `gdb build/kernel.elf` and use `target remote 127.0.0.1:1234`, `hbreak *_start` and `continue`. The entry registers and E820 table were separately inspected over a local GDB pipe. The capture is in `build/handoff.log`. See [the boot ABI and memory map](docs/boot-abi.md).

## Source and environment

The supplied workspace had the v5 PDF, its text instructions and two PNGs. Git reported no usable repository, so there is no commit ID. [The source manifest](docs/source.sha256) identifies the exact implementation and test inputs for this review. Its SHA-256 is `9fa80958c6da7916c09886fb28c64b503424f8a8d0988eef75d816182f778382`.

| Supplied specification | SHA-256 |
| --- | --- |
| College_OS_Implementation_Guide_v5.pdf | 09d2c512058795ad385939a38e9a2fa1030701e71cbae7ab432d16d2dbf087d5 |
| College_OS_Astra_Sol_Instructions_v5.txt | e35d0805c9bb00c870a4b8c910ac3eaa480327e457a06c5ce9eb7ec1a2fc8751 |

Local host was x86_64 Arch Linux. Host GCC with `-m32 -march=i686 -ffreestanding` supplied the verified 32-bit target. NASM assembled both custom stages and the kernel entry. GNU ld used the supplied linker script. GNU objcopy produced the flat binary. Installed package revisions follow.

| Tool | Arch package version |
| --- | --- |
| NASM | 3.02-1 |
| GCC | 16.2.1+r23+gd564253eb6c8-1 |
| GNU binutils | 2.47-4 |
| GNU Make | 4.4.1-3 |
| Python | 3.14.10-1 |
| QEMU system x86 | 11.1.3-1 |
| SeaBIOS | 1.17.0-2 |

The selected firmware file `bios-256k.bin` had SHA-256 `b7dea28b1ab93d43f427232f5f6ab07c828fd97765d9b1daaf1b1712b39946e2`. These tools and firmware come from their respective upstream projects via Arch Linux. Installed component and license metadata can be inspected with `pacman -Qi nasm gcc binutils make python qemu-system-x86 seabios`. The user supplied the design brief. Codex authored the boot stages, entry stub, C kernel, build and tests for this workspace. Student contributions and project licensing await owner input.

Verification covers the recorded emulator, firmware and host toolchain. Physical machines, UEFI, other toolchain versions and initially disabled A20 remain unverified.

The separate [cooperative demo](docs/cooperative.md) runs two trusted kernel tasks with interrupts disabled. Build it with `make build/coop.img` or run the bounded demo alongside the timer checks with `make test`.

The [round-robin demo](docs/round-robin.md) uses IRQ0 to preempt two CPU-bound kernel tasks. Build it with `make build/rr.img`. The test suite checks the live trace against QEMU hardware interrupts and runs a separate deterministic policy fixture.
