bits 32

section .text
global exceptions_install, exception_halt, exception_after_hlt
global irq0_install, pit_ticks
extern exception_fatal

; cdecl, ring 0, IF already clear. Take the selector from the active GDT via CS.
exceptions_install:
    xor ecx, ecx
.fill:
    mov eax, [stub_table + ecx*4]
    call write_gate
    inc ecx
    cmp ecx, 32
    jb .fill
    lidt [idtr]
    ret

irq0_install:
    mov ecx, 32
    mov eax, irq0
    call write_gate
    lidt [timer_idtr]
    ret

; ECX = vector, EAX = stub. The active code selector is shared by all gates.
write_gate:
    mov [exception_idt + ecx*8], ax
    mov [exception_idt + ecx*8 + 2], cs
    mov word [exception_idt + ecx*8 + 4], 0x8e00  ; zero byte, present DPL0 interrupt gate
    shr eax, 16
    mov [exception_idt + ecx*8 + 6], ax
    ret

irq0:
%ifdef TEST_RR
    extern rr_interrupt, rr_worker
    global rr_start
    pushad
    cld
    inc dword [pit_ticks]
    mov eax, esp
    and esp, -16
    sub esp, 12
    push eax
    call rr_interrupt
    mov esp, eax
    mov al, 0x20
    out 0x20, al
    popad
    iretd

rr_start:
    call rr_worker
    ud2
%else
    push eax                    ; AL is the only general register we modify
    inc dword [pit_ticks]
    mov al, 0x20
    out 0x20, al                ; IRQ0 needs EOI only on the master
    pop eax
    iretd                       ; restores original EIP, CS and EFLAGS

%endif

%assign vector 0
%rep 32
isr_%+vector:
    ; #DF, #TS, #NP, #SS, #GP, #PF, #AC, and feature-specific #CP, #VC, #SX.
%if vector != 8 && !(vector >= 10 && vector <= 14) && vector != 17 && vector != 21 && vector != 29 && vector != 30
    push dword 0
%endif
    push dword vector
    jmp exception_common
%assign vector vector+1
%endrep

exception_common:
    ; ESP now points to struct exception_frame. Keep it across stack alignment.
    cld
    mov eax, esp
    and esp, -16
    sub esp, 12
    push eax
    call exception_fatal
exception_halt:
    cli
.stop:
    hlt
exception_after_hlt:
    jmp exception_halt.stop

section .rodata align=4
stub_table:
%assign vector 0
%rep 32
    dd isr_%+vector
%assign vector vector+1
%endrep
idtr:
    dw exception_idt_end - exception_idt - 1
    dd exception_idt

timer_idtr:
    dw timer_idt_end - exception_idt - 1
    dd exception_idt

section .bss align=8
exception_idt: resq 32
exception_idt_end:
    resq 1                      ; slot 32, outside the initial IDTR limit
timer_idt_end:
pit_ticks: resd 1

section .note.GNU-stack noalloc noexec nowrite progbits
