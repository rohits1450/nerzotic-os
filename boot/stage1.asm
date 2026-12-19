bits 16
org 0x7c00
%include "boot/layout.inc"

jmp 0:start
start:
    cli
    xor ax, ax
    mov ss, ax
    mov sp, REAL_STACK_TOP
    mov ds, ax
    mov es, ax
    cld
    mov [drive], dl
    call serial_init
    sti
    mov dl, [drive]
    mov bx, 0x55aa
    mov ah, 0x41
    int 0x13
    jc error
    cmp bx, 0xaa55
    jne error
    test cx, 1
    jz error

    ; One transfer, <=32 sectors, wholly inside the first 64 KiB.
    mov si, packet
    mov dl, [drive]
    mov ah, 0x42
    int 0x13
    jc error
    mov si, ok
    call serial_puts
    mov dl, [drive]
    jmp 0:STAGE2_BASE
error:
    mov si, failed
    call serial_puts
    cli
.halt:
    hlt
    jmp .halt

serial_init:
    mov dx, 0x3fb
    mov al, 3                  ; select data and interrupt registers
    out dx, al
    mov dx, 0x3f9
    xor al, al
    out dx, al                 ; UART interrupts off
    mov dx, 0x3fb
    mov al, 0x80
    out dx, al
    mov dx, 0x3f8
    mov al, 1
    out dx, al
    inc dx
    xor al, al
    out dx, al
    mov dx, 0x3fb
    mov al, 3
    out dx, al
    ret

%include "boot/serial.inc"
SERIAL_PUTS serial_puts
drive: db 0
ok: db 'BOOT1_OK', 13, 10, 0
failed: db 'BOOT1_ERR_DISK', 13, 10, 0
align 4, db 0
packet:
    db 16, 0
    dw STAGE2_SECTORS, STAGE2_BASE, 0
    dq 1
%if STAGE2_SECTORS < 1 || STAGE2_BASE + STAGE2_SECTORS * 512 > STAGE2_LIMIT
    %error "stage 2 exceeds its real-mode reservation"
%endif
times 510-($-$$) db 0
dw 0xaa55
