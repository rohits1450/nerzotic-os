#ifndef COLLEGE_OS_SERIAL_H
#define COLLEGE_OS_SERIAL_H

#include <stdbool.h>
#include <stdint.h>

/* One COM1 transmit attempt. The caller chooses its polling budget. */
static inline bool serial_try_char(char ch)
{
    uint8_t status;
    __asm__ volatile ("inb %1, %0" : "=a"(status) : "Nd"((uint16_t)0x3fd));
    if (!(status & 0x20))
        return false;
    __asm__ volatile ("outb %0, %1" :: "a"(ch), "Nd"((uint16_t)0x3f8));
    return true;
}

#endif
