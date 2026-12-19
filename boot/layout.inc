; Physical addresses in identity-mapped low memory.
%define BOOT_INFO       0x5000
%define MAP_MAX         32
%define MAP_START       (BOOT_INFO + 16)
%define REAL_STACK_TOP  0x7c00
%define STAGE2_BASE     0x8000
%define STAGE2_LIMIT    0xc000
%define HEADER          0x6000
%define KERNEL_BASE     0x10000
%define KERNEL_LIMIT    0x20000
%define STACK_TOP       0x24000

; The kernel's low 1 MiB exclusion must cover every live loader reservation.
%if MAP_START + 20 * MAP_MAX > 0x100000 || HEADER + 512 > 0x100000 || \
    REAL_STACK_TOP + 512 > 0x100000 || STAGE2_LIMIT > 0x100000 || \
    KERNEL_LIMIT > 0x100000 || STACK_TOP > 0x100000
    %error "boot reservation exceeds the allocator's low-memory exclusion"
%endif
