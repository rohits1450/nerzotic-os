#include "pit.h"

enum {
    PIC1_COMMAND = 0x20, PIC1_DATA = 0x21,
    PIC2_COMMAND = 0xa0, PIC2_DATA = 0xa1,
    PIT_CHANNEL0 = 0x40, PIT_COMMAND = 0x43,
    PIT_DIVISOR = (1193182 + 50) / 100
};

extern void irq0_install(void);
extern volatile uint32_t pit_ticks;

static void out8(uint16_t port, uint8_t value)
{
    __asm__ volatile ("outb %0, %1" :: "a"(value), "Nd"(port) : "memory");
}

void pit_prepare(void)
{
    irq0_install();
    out8(PIC1_DATA, 0xff);
    out8(PIC2_DATA, 0xff);
    out8(PIC1_COMMAND, 0x11);  /* ICW1: edge triggered, cascaded, ICW4 follows */
    out8(PIC2_COMMAND, 0x11);
    out8(PIC1_DATA, 0x20);    /* ICW2: master and slave vector bases */
    out8(PIC2_DATA, 0x28);
    out8(PIC1_DATA, 1 << 2);  /* ICW3: slave connected to master IRQ2 */
    out8(PIC2_DATA, 2);
    out8(PIC1_DATA, 1);       /* ICW4: 8086 mode, explicit EOI */
    out8(PIC2_DATA, 1);
    out8(PIC1_DATA, 0xff);
    out8(PIC2_DATA, 0xff);

    out8(PIT_COMMAND, 0x34);  /* Channel 0, low/high bytes, mode 2, binary */
    out8(PIT_CHANNEL0, PIT_DIVISOR & 0xff);
    out8(PIT_CHANNEL0, PIT_DIVISOR >> 8);
    out8(PIC1_DATA, 0xfe);    /* Only IRQ0 */
}

uint32_t pit_wait_tick(void)
{
    __asm__ volatile ("cli" ::: "memory");
    uint32_t before = pit_ticks;
    do {
        /* The STI shadow closes the gap between enabling IRQ0 and sleeping. */
        __asm__ volatile ("sti\n\thlt\n\tcli" ::: "memory");
    } while (pit_ticks == before);
    uint32_t observed = pit_ticks;
    __asm__ volatile ("sti" ::: "memory");
    return observed;
}
