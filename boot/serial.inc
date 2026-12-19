; Assemble for the current mode. DS:(E)SI points at a NUL-terminated string.
%macro SERIAL_PUTS 1
%1:
    cld
.next:
    lodsb
    test al, al
    jz .done
    mov ah, al
    mov dx, 0x3fd
.wait:
    in al, dx
    test al, 0x20
    jz .wait
    mov dx, 0x3f8
    mov al, ah
    out dx, al
    jmp .next
.done:
    ret
%endmacro
