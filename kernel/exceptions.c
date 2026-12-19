#include "exceptions.h"
#include "serial.h"

static void panic_char(char ch)
{
    for (unsigned poll = 0; poll < 65536; ++poll)
        if (serial_try_char(ch))
            return;
    exception_halt();
}

static void panic_literal(const char *s)
{
    while (*s)
        panic_char(*s++);
}

static void panic_hex(uint32_t value, unsigned digits)
{
    static const char hex[] = "0123456789abcdef";
    while (digits) {
        --digits;
        panic_char(hex[(value >> (digits * 4)) & 15]);
    }
}

_Noreturn void exception_fatal(const struct exception_frame *frame)
{
    panic_literal("EXCEPTION vector=0x");
    panic_hex(frame->vector, 2);
    panic_literal(" error=0x");
    panic_hex(frame->error, 8);
    panic_literal(" eip=0x");
    panic_hex(frame->eip, 8);
    panic_literal(" cs=0x");
    panic_hex(frame->cs, 4);
    panic_literal("\r\n");
    exception_halt();
}
