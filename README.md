# Nerzotic OS · Unfinished readem (not final)

The periodic PIT slice of milestone 2 boots a 6,144-byte raw IDE disk image with an accompanying symbolic 32-bit kernel ELF. The kernel installs a 32-entry protected-mode IDT, reports the firmware map, allocates two 4 KiB physical pages, and prints their addresses and readbacks over COM1. After the allocator check it enables IRQ0 and prints four tick samples from foreground C. The verified target is a single QEMU i440FX CPU with SeaBIOS, 64 MiB of RAM and COM1. The project and image use no branding assets.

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

`make test` runs seven allocator test groups, three layout/ELF tests and eight QEMU boots. The native allocator tests cover exact exhaustion, low and unaligned ranges, unsorted duplicates and reservations, the 4 GiB boundary, maximal fragmentation, malformed inputs and repeated initialization. After each successful boot, QEMU checks both physical words independently of the guest serial output. The allocator API, reservation accounting and error behavior are in [the memory-layout documentation](docs/boot-abi.md#physical-page-allocator).

`tests/layout.py` checks the emitted sectors, BIOS signature, padding, header metadata, size limits and ELF. The kernel is ELF32/i386 EXEC, entry point 0x10000, with no interpreter, dynamic section, remaining relocations or undefined symbols. The linker receives only our assembly and C objects.

`tests/boot.py` requires the entire serial stream to match and queries QEMU over a private pipe for the CPU state. Within ten seconds per run, the CPU must reach HLT with IF=DF=0 and CS:EIP inside the expected stage. A reboot, unexpected exit, extra output or timeout fails the test. The harness terminates each emulator. The timer smoke check requires four increasing foreground samples, reads the tick counter, verifies PIC masks, vector bases and EOI state, and checks the final halt address against the ELF. The sample values may vary. Raw captures are under `build/<case>.serial.log`, `build/<case>.registers.log` and, for timer boots, `build/<case>.pic.log`. See [the PIT setup and test contract](docs/boot-abi.md#periodic-pit-interrupt).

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

The supplied workspace had the v5 PDF, its text instructions and two PNGs. Git reported no usable repository, so there is no commit ID. [The source manifest](docs/source.sha256) identifies the exact implementation and test inputs for this review. Its SHA-256 is `8fe9c39dae3aa52b92695e1829736767c63b1048d9a6443ae1de45b0156e5683`.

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

## Branding inventory for later review

| Supplied file | Role awaiting approval |
| --- | --- |
| cit_chennai_logo.png (447 × 447) | Welcome screen logo |
| college_building.png (641 × 477) | Sole candidate for the featured building photograph on Welcome or About |

Placeholder for the later text-only profile: **[College name pending approval]**. The files remain outside the build. Additional approved photographs belong in the offline gallery with captions and credits. The lab workspace stays focused on the exercise, with a text-only fallback. Asset use, credits, official wording and any distribution restrictions await owner confirmation.

This milestone 2 slice ends at the interrupt-disabled final halt after the PIT smoke check.
