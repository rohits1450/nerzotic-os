# BIOS to C handoff, version 1

## On disk

LBAs are counted from zero in units of 512 bytes. The verified image occupies twelve sectors.

| LBA | Contents | How the reader finds it |
| --- | --- | --- |
| 0 | Stage 1, 512 bytes, final bytes `55 aa` | BIOS boot sector |
| 1–2 | Stage 2, 691 bytes before padding | Stage 1 embeds the sector count derived from the assembled binary |
| 3 | Payload header, 28 bytes followed by zeros | Stage 2 computes its own rounded size at assembly time |
| 4–11 | Flat kernel, 4,073 bytes followed by zeros | Stage 2 requires the LBA immediately following the header |

The header starts with the four ASCII bytes `COS1`. Little-endian fields follow in this order.

| Byte offset | Width | Value |
| --- | --- | --- |
| 4 | 2 | Version 1 |
| 6 | 2 | Header size, 28 |
| 8 | 4 | First payload LBA |
| 12 | 4 | Unpadded byte length, 1 through 65,536 |
| 16 | 4 | Byte length rounded up to sectors |
| 20 | 4 | Physical load address, fixed at 0x10000 |
| 24 | 4 | Sum of the unpadded payload bytes |

The loader checks the first six fields before reading payload data. It reads one sector per BIOS call, advancing the destination segment by 32 paragraphs. It compares the byte sum before entering the kernel. This checksum detects simple accidental corruption. Stage 1 and stage 2 are trusted code.

## What runs

1. BIOS loads LBA 0 at physical 0x7c00 with the drive number in DL. Stage 1 normalizes CS, sets DS/ES/SS to zero, establishes the stack, clears DF and initializes COM1 at 115200 8N1. It checks INT 13h extensions and reads stage 2 with AH=42h in one transfer of at most 32 sectors. After a successful read it prints `BOOT1_OK` and passes DL to stage 2.
2. Stage 2 checks conventional memory with INT 12h, validates the header, reads and checks the kernel, then collects up to 32 E820 records with INT 15h. A continued map past capacity is an error. It tests A20 by comparing bytes at 0x500 and 0x100500, restoring them afterward. If the addresses alias, it enables the PC fast A20 gate and repeats the test.
3. With interrupts disabled, stage 2 loads a three-entry GDT, sets CR0.PE and far-jumps into its 32-bit code. It establishes flat segments, sets ESP to 0x24000, prints `BOOT2_OK` on COM1, places the physical boot-info pointer in EBX and jumps to the linked entry at 0x10000.
4. At entry, CS=0x08 and DS/ES/FS/GS/SS=0x10. Paging is off, IF=0 and DF=0. Other general registers are unspecified. The assembly stub zeros `[__bss_start, __bss_end)` and passes the pointer as the first i386 cdecl argument on a 16-byte-aligned call boundary. C first installs the exception IDT, then checks the boot-info pointer, magic, version and 20-byte record stride, then bounds the nonzero count by the 640-byte map reservation before reading any records. It checks the .bss probe, emits `IDT_READY` and `KERNEL_OK`, and reports the probe, version, count and each record in firmware order. It then initializes the physical page allocator. With two distinct aligned pages in hand, it writes different 32-bit words, reads both back, prints the observed results and emits `PAGE_ALLOC_OK` on a match. On success it prepares IRQ0, observes four advancing PIT counts from C, disables interrupts, prints `PIT_OK` and returns into the final halt loop. An allocator error returns directly to the halt loop.

Boot info at 0x5000 consists of four ASCII magic bytes `CBI1`, a u16 version (1), a u16 E820 record size (20), a u32 record count (1–32), the u8 BIOS drive and three reserved zero bytes. Records start at 0x5010. Each holds a u64 base, a u64 length and a u32 firmware type, all little-endian. The loader preserves firmware order. Only the counted records are valid.

## Reserved physical memory

Ranges below include the start and exclude the end. The allocator excludes the entire first MiB.

| Physical range | Use |
| --- | --- |
| 0x00000–0x00500 | BIOS interrupt vectors and BIOS data area |
| 0x00500 and 0x100500 | Two transient one-byte A20 probes, restored after each test |
| 0x05000–0x05290 | Boot info and room for 32 E820 records |
| 0x06000–0x06200 | Payload-header sector |
| 0x06200–0x07c00 | Downward-growing real-mode stack |
| 0x07c00–0x07e00 | Stage 1 and disk address packet |
| 0x08000–0x0c000 | Stage 2 reservation, including its GDT and disk address packet |
| 0x10000–0x20000 | Kernel load window including sector padding and .bss |
| 0x20000–0x24000 | Downward-growing protected-mode stack, initial ESP=0x24000 |

The linker's end-of-.bss assertion bounds the complete in-memory kernel at 0x20000. The packer independently bounds its on-disk bytes. In this ELF, the persistent allocator state occupies 268 bytes at [0x11140, 0x1124c) in .bss. The temporary boundary array occupies 1,024 bytes on the protected-mode stack during initialization. The NASM layout assertion checks the loader reservations against the low-memory exclusion. That exclusion also covers the EBDA and legacy display/ROM area. The A20 probe above 1 MiB is restored and its lifetime ends before kernel entry.

## Protected-mode exceptions

After .bss clearing, `exceptions_install` builds 32 eight-byte, present, DPL 0 interrupt gates in kernel .bss. Each gate uses the live CS selector (0x08), its vector's stub address, and type/attributes 0x8e. The six-byte LIDT operand holds limit 0xff followed by the 32-bit table base. In the normal ELF the table occupies [0x11000, 0x11100) before timer setup. Stage 2 clears IF before the protected-mode transition. Kernel setup through the page proof and both fatal test paths keep IF clear. The BIOS stages retain their existing real-mode services.

A processor-detected ring-0 exception enters the gate on the current kernel stack. The CPU saves EFLAGS, CS and EIP, then pushes an error code for exception types that supply one. Each stub supplies a zero only for a vector without a CPU error code, then pushes its vector. The pointer passed to C describes the following five 32-bit slots, with offsets measured from ESP at `exception_common`. [Intel system programming guide, interrupt and exception handling](https://www.intel.com/content/dam/www/public/us/en/documents/manuals/64-ia-32-architectures-software-developer-system-programming-manual-325384.pdf#page=199)

| Offset | Field | Source |
| --- | --- | --- |
| +0 | vector | Stub |
| +4 | error | CPU error code or the stub's zero |
| +8 | eip | CPU-saved instruction pointer |
| +12 | cs | CPU-saved code selector in the low 16 bits |
| +16 | eflags | CPU-saved flags before entry |

The same-privilege frame ends at byte 20. Old SS and ESP are additional slots on a privilege transition. This handler consumes only the five listed slots. On the baseline CPU, vectors 8, 10–14 and 17 use the CPU-error-code form. The stubs also reserve this form for feature-specific vectors 21, 29 and 30. Other stubs supply zero. These entry points handle processor delivery, which matters because software INT has different error-code semantics.

The common stub clears DF, captures the frame pointer before adjusting ESP, aligns the stack to 16 bytes before CALL and passes the pointer as the single i386 cdecl argument. C checks the frame layout at compile time. The fatal path can clobber general registers. It prints a fixed 65-byte COM1 line including CRLF. Each character gets at most 65,536 UART-ready polls. On completion or a UART timeout, execution enters the assembly CLI/HLT loop. The handler uses the existing kernel stack and performs no allocations.

### Delivery and halt tests

* `ud2.img` executes the labeled UD2 after `IDT_READY`. Vector 6 has a synthetic zero error slot. The saved EIP equals `test_ud2` in `ud2.elf`.
* `gp.img` executes INT 0x20 beyond the exception-only IDT limit. The CPU delivers vector 13, with error 0x102 identifying IDT index 32. The saved EIP equals `test_gp` in `gp.elf`.
* Both tests compare the complete serial stream, read IDTR through QEMU and require HLT=1, CS=0x08, IF=DF=0, and EIP equal to the corresponding ELF's `exception_after_hlt`. The normal ELF omits both fault sites.
* Runtime coverage includes these two deliveries on the single-core QEMU guest. Other vectors, nested faults, damaged stacks, UART timeout and privilege transitions were not exercised. Double-fault handling relies on the current kernel stack.

## Physical page allocator

`pages_init(pool, map, count)` takes a zero-initialized, exclusively owned pool and the validated ABI v1 array of 1–32 packed E820 records. The kernel uses one static pool for the lifetime of the boot. Keep the pool private and preserve its state across allocations. Initialization copies the resulting intervals, so allocation requires no pointer back to firmware data. A second initialization of a live pool fails and preserves its position. A well-formed map with no complete usable pages initializes an empty pool.

`page_alloc(pool)` returns one ascending, 4 KiB-aligned physical byte address as a u32. `NO_PHYS_PAGE` (zero) signals an uninitialized or exhausted pool. Repeated calls after exhaustion continue to return zero. Pages have unspecified initial contents. The allocator only advances its metadata and never reads or writes the returned frame. The allocator runs on one CPU with paging off, before IRQ0 is enabled. Allocation lasts until reboot.

1. Check each 64-bit base plus length for overflow before clipping. Overflow in any record rejects the whole map, including earlier usable records. Empty and out-of-window intervals contribute no endpoints. Clip every other interval to [1 MiB, 4 GiB).
2. Sort the start and end events. Apply all events at a given address together. A byte interval qualifies while at least one type-1 record covers it and zero records of other types cover it. This preserves contiguous coverage, tolerates duplicates and gives every reserved or unknown type precedence.
3. Round each surviving interval inward. Even a one-byte hole excludes its whole page. Up to 32 input records give at most 64 endpoint events and 32 disjoint available intervals. Store the result as half-open page-number ranges. The exclusive upper page number 0x100000 represents 4 GiB without wrapping a 32-bit byte address.
4. Advance one cursor through these disjoint spans. The last possible return value is 0xfffff000. The proof in C checks both results for success, alignment and distinctness before touching either page. A failed check reports an error and returns to the halt loop.

The host tests in `tests/pages.c` exercise the same allocator source using integers only, including the last addressable frame and a reserved record crossing 4 GiB. The successful QEMU tests check the COM1 readbacks and independently inspect both physical words through the monitor after the guest halts.

## Periodic PIT interrupt

The default kernel calls `pit_prepare` after the page proof, with IF clear. It writes a ring-0 interrupt gate for vector 0x20 using the live CS selector and loads a second IDTR pointing to the same table with limit 0x107 (33 gates). The #UD and #GP test builds fault earlier with the original 0xff limit.

The driver remaps the master/slave PICs to bases 0x20/0x28 in cascaded 8086 mode with explicit end-of-interrupt acknowledgement. It masks both controllers, selects PIT channel 0, binary rate-generator mode 2 (command 0x34), and writes divisor 11,932 low byte first. The nominal rate is approximately 100 Hz. The final master mask is 0xfe and the slave mask is 0xff, so IRQ0 is the only open line. [PC PIC programming](https://wiki.osdev.org/8259_PIC) · [PIT channel and mode reference](https://wiki.osdev.org/PIT)

IRQ0 pushes EAX, increments the aligned 32-bit `pit_ticks` in .bss, sends EOI 0x20 to the master command port, restores EAX and executes IRETD. The other general and segment registers are untouched. IRETD restores the interrupted instruction pointer, code selector and flags. The counter records delivered interrupts modulo 2^32.

Foreground C calls `pit_wait_tick` four times. Each wait samples the counter with IF clear, then uses adjacent STI/HLT instructions to enable delivery and sleep. After IRETD it rechecks the counter with IF clear. Once the counter advances, the wait returns a snapshot with IF set and the caller prints it over COM1. After the fourth sample C executes CLI, prints `PIT_OK` and returns to the assembly halt loop.

The smoke check runs in the normal, maximum-payload and seeded-.bss boots. Each must report four strictly increasing positive snapshots. The host reads the live counter and the PICs through QEMU, checking both vector bases, both masks and empty in-service registers. Within ten seconds the CPU must reach HLT=1 with IF=DF=0 and EIP at the ELF symbol `kernel_after_hlt`. Intermediate wait halts have a different EIP. The fault builds retain the separate `exception_after_hlt` check. Timing accuracy, jitter, counter wraparound and physical machines were not tested.

## Observed at kernel entry

A QEMU hardware breakpoint at `_start` showed EIP=0x10000, ESP=0x24000, EBX=0x5000, CS=8, DS=SS=0x10, EFLAGS=0x46 and CR0=0x11. Boot info reported drive 0x80 and six records. These are the actual ranges from the tested 64 MiB VM. Firmware type 1 denotes usable RAM before the reservations above are applied.

| Base | Length | Firmware type |
| --- | --- | --- |
| 0x00000000 | 0x0009fc00 | 1 |
| 0x0009fc00 | 0x00000400 | 2 |
| 0x000f0000 | 0x00010000 | 2 |
| 0x00100000 | 0x03ee0000 | 1 |
| 0x03fe0000 | 0x00020000 | 2 |
| 0xfffc0000 | 0x00040000 | 2 |
