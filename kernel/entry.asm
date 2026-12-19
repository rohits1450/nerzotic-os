bits 32
section .entry progbits alloc exec nowrite align=16
global _start
extern kernel_main, __bss_start, __bss_end
_start:
    cld
    mov edi, __bss_start
    mov ecx, __bss_end
    sub ecx, edi
    xor eax, eax
    rep stosb
    sub esp, 12
    push ebx                    ; cdecl, aligned to 16 before CALL
    call kernel_main
    cli
.halt:
    hlt
kernel_after_hlt:
    jmp _start.halt

section .note.GNU-stack noalloc noexec nowrite progbits
