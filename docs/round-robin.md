# Single-core round robin

Run `make test` for the host fixture and bounded QEMU tests. The scheduler
image is `build/rr.img`. The normal PIT and cooperative images retain their
own paths. Look at `rr.serial.log`, `rr.int.log`, `rr.pic.log` and
`rr.registers.log` in the build directory.

## Policy and ownership

Only IRQ0 changes scheduler state after initialization. On this single CPU
the runner sets up stacks, the gate, PIC and PIT with IF clear. The interrupt
gate clears IF on entry. No handler enables interrupts or takes locks. The
handler saves the old stack, accounts one tick to the interrupted worker,
chooses the next frame, appends one fixed-size record if space remains,
and issues one master EOI before IRETD. This bounds the work independently
of the task counters. No serial output, allocation or waiting occurs there.
The runner drains the 64-record buffer with IF clear after both tasks finish.
Overflow fails the host check against the hardware log and live tick count.

R is the runner. At tick one R starts A. Both tasks begin READY. A dispatch
sets RUNNING and resets remaining to two delivered ticks. A continue event
keeps the unexpired slice. At expiration the task becomes READY and its
ready peer runs (expire). Without a ready peer it renews its own slice
(solo). Completion takes priority on the next IRQ, marks the task DONE
and selects the peer or R (finish). DONE is terminal.

Workers increment private counters without yielding. A needs five charged
ticks and B ten, each with at least 1000 increments. These are logical
service budgets. Each worker publishes completion then spins until the next
IRQ. Aligned volatile 32-bit cells have one writer each. Workers publish
progress and completion, IRQ0 publishes charged ticks. This relies on one
i386 CPU with coherent memory. No other code edits the policy or saved ESPs.
No host-time rate, exact live workload count or exact live sequence is assumed.

## Stack contract

Like the cooperative demo, the scheduler switches by saving ESP and loading
a different stack. Asynchronous entry needs all integer registers. Same-ring
hardware entry pushes EFLAGS, CS and EIP. PUSHAD produces this frame in
ascending dword order from saved ESP:

    EDI ESI EBP ignored-ESP EBX EDX ECX EAX EIP CS EFLAGS

The stub clears DF for C, aligns the temporary call stack to 16 bytes
before CALL and passes the frame pointer. C returns the selected saved ESP
in EAX. POPAD skips the saved ESP slot. IRETD restores EIP, CS and flags
and leaves ESP at its interrupted value. SS and DS/ES/FS/GS retain the
same flat selectors, paging stays off and the build excludes FPU/SIMD use.
Only the runner's final IF bit is deliberately cleared before resumption.

Each worker starts on a separate 4096-byte aligned-at-16 BSS stack with
a synthetic frame, CS 8 and flags 0x202. IRETD lands at rr_start, which
calls rr_worker from the aligned top. A return traps. The runner resumes
after its initial HLT, prints events and returns to the kernel halt loop.

## Evidence and scope

The native fixture drives the shared rr_tick policy with four full slices
per worker. Only this fixture asserts A B A B A B A B and exits at slices
7 and 8. In QEMU each row records the delivered tick, old and selected
context, decision, outgoing progress and saved PC. The test matches each
PC to QEMU TCG's hardware INT 0x20 log and checks the interrupted ESP against
the outgoing stack. It checks post-preemption progress, solo renewal,
terminal states, live counters, PIC, gate and final runner halt. A timeout
fails. The QEMU interrupt log parser depends on the tested x86 TCG format.

There is no SMP synchronization, stack guard, user mode, blocking, dynamic
task creation or extended-state switching. Only trusted kernel code runs.
