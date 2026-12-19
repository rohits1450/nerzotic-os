bits 32
section .text
global coop_switch, coop_start
extern coop_entry

; cdecl coop_switch(&old_sp, next_sp). Resume via the saved CALL return PC.
coop_switch:
    push ebp
    push ebx
    push esi
    push edi
    mov eax, [esp + 20]
    mov [eax], esp
    mov esp, [esp + 24]
    pop edi
    pop esi
    pop ebx
    pop ebp
    ret

; The synthetic RET leaves ESP at the aligned end of the new stack.
coop_start:
    call coop_entry
    ud2                         ; a finished task must never return here

section .note.GNU-stack noalloc noexec nowrite progbits
