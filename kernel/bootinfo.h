#ifndef COLLEGE_OS_BOOTINFO_H
#define COLLEGE_OS_BOOTINFO_H

#include <stddef.h>
#include <stdint.h>

struct e820_range {
    uint64_t base, length;
    uint32_t type;
} __attribute__((packed));

struct boot_info {
    uint32_t magic;
    uint16_t version, entry_size;
    uint32_t count;
    uint8_t drive, reserved[3];
    struct e820_range map[];
};

enum { BOOT_INFO_BASE = 0x5000, MAP_LIMIT = 0x5290 };
enum { E820_MAX = (MAP_LIMIT - BOOT_INFO_BASE - offsetof(struct boot_info, map))
                  / sizeof(struct e820_range) };
_Static_assert(offsetof(struct boot_info, map) == 16, "boot ABI");
_Static_assert(sizeof(struct e820_range) == 20, "E820 stride");

#endif
