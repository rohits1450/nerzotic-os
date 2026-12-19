bits 16
%include "boot/layout.inc"
org STAGE2_BASE

start:
    cli
    xor ax, ax
    mov ss, ax
    mov sp, REAL_STACK_TOP
    mov ds, ax
    mov es, ax
    cld
    mov [drive], dl
    sti
    int 0x12                    ; contiguous conventional KiB available
    cmp ax, STACK_TOP / 1024
    jb memory_error

    mov dword [packet_lba], HEADER_LBA
    mov word [packet_segment], HEADER >> 4
    call read_sector
    cmp dword [HEADER], 'COS1'
    jne header_error
    cmp word [HEADER+4], 1
    jne header_error
    cmp word [HEADER+6], 28
    jne header_error
    cmp dword [HEADER+8], HEADER_LBA + 1
    jne header_error
    cmp dword [HEADER+20], KERNEL_BASE
    jne header_error
    mov eax, [HEADER+12]        ; byte count before padding
    test eax, eax
    jz header_error
    cmp eax, KERNEL_LIMIT - KERNEL_BASE
    ja header_error
    add eax, 511
    shr eax, 9
    cmp eax, [HEADER+16]
    jne header_error
    mov [remaining], ax
    mov word [packet_segment], KERNEL_BASE >> 4
.load:
    inc dword [packet_lba]
    call read_sector
    add word [packet_segment], 512 >> 4
    dec word [remaining]
    jnz .load

    mov ecx, [HEADER+12]
    mov ax, KERNEL_BASE >> 4
    mov es, ax
    xor si, si
    xor edx, edx
.sum:
    movzx eax, byte [es:si]
    add edx, eax
    inc si
    dec ecx
    jnz .sum
    xor ax, ax
    mov es, ax
    cmp edx, [HEADER+24]
    jne payload_error

    ; Boot-info v1. BIOS returns the standard 20-byte E820 records.
    mov di, BOOT_INFO
    mov cx, 8
    cld
    rep stosw
    mov dword [BOOT_INFO], 'CBI1'
    mov word [BOOT_INFO+4], 1
    mov word [BOOT_INFO+6], 20
    mov al, [drive]
    mov [BOOT_INFO+12], al
    xor ebx, ebx
.map:
    mov eax, 0xe820
    mov edx, 0x534d4150         ; SMAP
    mov ecx, 20
    push di
    int 0x15
    pop di
    jc memory_error
    cmp eax, 0x534d4150
    jne memory_error
    cmp ecx, 20
    jne memory_error
    inc dword [BOOT_INFO+8]
    add di, 20
    test ebx, ebx
    jz .map_done
    cmp dword [BOOT_INFO+8], MAP_MAX
    jb .map
    jmp memory_error
.map_done:
    cli
    call check_a20
    jnz .a20_ready
    in al, 0x92                 ; QEMU PC fast A20 gate
    and al, 0xfe                ; leave fast reset deasserted
    or al, 2
    out 0x92, al
    call check_a20
    jz a20_error
.a20_ready:
    cld
    lgdt [gdtr]
    mov eax, cr0
    or eax, 1
    mov cr0, eax
    jmp dword 0x08:protected_entry

; Each read is one sector into a paragraph-aligned offset-zero buffer.
read_sector:
    mov word [packet+2], 1
    mov si, packet
    mov dl, [drive]
    mov ah, 0x42
    int 0x13
    jc disk_error
    ret

; Compare 0000:0500 and ffff:0510, preserving both original bytes.
; ZF clear means the two addresses are distinct.
check_a20:
    mov ax, 0xffff
    mov es, ax
    mov al, [0x500]
    mov ah, [es:0x510]
    mov byte [0x500], 0
    mov byte [es:0x510], 1
    cmp byte [0x500], 1
    mov [es:0x510], ah
    mov [0x500], al
    push ds
    pop es
    ret

header_error:
    mov si, bad_header
    jmp fail
disk_error:
    mov si, bad_disk
    jmp fail
payload_error:
    mov si, bad_payload
    jmp fail
memory_error:
    mov si, bad_map
    jmp fail
a20_error:
    mov si, bad_a20
fail:
    cli
    call serial_puts
.halt:
    hlt
    jmp .halt

%include "boot/serial.inc"
SERIAL_PUTS serial_puts
bad_header: db 'BOOT2_ERR_HEADER', 13, 10, 0
bad_disk: db 'BOOT2_ERR_DISK', 13, 10, 0
bad_payload: db 'BOOT2_ERR_PAYLOAD', 13, 10, 0
bad_map: db 'BOOT2_ERR_MEMORY', 13, 10, 0
bad_a20: db 'BOOT2_ERR_A20', 13, 10, 0
drive: db 0
remaining: dw 0
align 4, db 0
packet:
    db 16, 0
    dw 1, 0
packet_segment: dw 0
packet_lba: dq 0

align 8, db 0
gdt:
    dq 0, 0x00cf9a000000ffff, 0x00cf92000000ffff
gdtr:
    dw gdtr - gdt - 1
    dd gdt

bits 32
protected_entry:
    mov ax, 0x10
    mov ds, ax
    mov es, ax
    mov fs, ax
    mov gs, ax
    mov ss, ax
    mov esp, STACK_TOP
    mov esi, ok
    call serial_puts_pm
    mov ebx, BOOT_INFO
    jmp KERNEL_BASE

SERIAL_PUTS serial_puts_pm
ok: db 'BOOT2_OK', 13, 10, 0
HEADER_LBA equ 1 + ($-$$+511)/512
