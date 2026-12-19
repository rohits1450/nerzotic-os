# Cooperative kernel demo

Build with `make build/coop.img`. Run `make test` for a bounded QEMU boot
and inspect `build/coop.serial.log` and `build/coop.registers.log`.
Only the TEST_COOP kernel takes this path after the page checks. IF stays
clear, the IDT retains its 32 exception entries, and PIT setup is skipped.
The default image still exercises IRQ0 independently.

## Stack and register contract

Two trusted tasks use adjacent, disjoint 4096-byte rows of the 16-byte
aligned BSS array `stacks`. They grow downward. The linker bounds BSS
below the runner's reserved stack at [0x20000, 0x24000). There are no guard
pages or privilege boundaries.

The i386 cdecl call `coop_switch(&old_sp, next_sp)` pushes the continuation
PC via CALL. Assembly pushes EBP, EBX, ESI and EDI. From saved ESP upward,
the words are EDI, ESI, EBX, EBP, return PC, then the two caller arguments
at +20 and +24 on an ordinary call. Assembly stores ESP through argument
one, loads ESP from argument two, pops the four registers and executes RET.
Each resumed caller cleans up its own arguments. EAX, ECX, EDX and condition
codes are caller-clobbered. DF and IF stay clear. All contexts share flat
segments and address space. The kernel build disables floating-point and
SIMD use. No extended state is saved.

A new stack contains four zero register slots and a synthetic return PC
pointing to coop_start. RET leaves ESP at the 16-byte aligned stack top.
The trampoline calls coop_entry with normal C entry alignment (ESP modulo
16 equals 12). The task reads its ID from the runner's current index.
Each yield switches to the suspended runner, which visits the next
unfinished task. A workload return marks that task done and switches back
one last time. The runner skips done tasks. An accidental return from
the final yield traps. After both finish the runner returns to kernel_main,
which prints RUNNER_OK and returns to the entry stub's CLI/HLT loop.

## Evidence

A starts at 1 and runs two rounds. B starts at 10 and runs three. Each
updates a volatile stack local with twice its value plus the zero-based
round, prints live ESP and value, yields, then samples both again. The
runner reports completion after regaining control. The host checks each
dispatch, the recurrence, matching resumed values and ESP, stack bounds
from the ELF, and the final B-only round. It rejects extra events, timer
ticks, the wrong IDTR, or a missing runner halt within ten seconds.
At the halt ESP is 0x23ff0 because the entry stub still owns 12 padding
bytes and the four-byte boot-info argument. This is a single-run demo on
one CPU. A task that fails to yield could monopolize it.
