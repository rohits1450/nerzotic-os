#include "pages.h"
#ifdef TEST_RR
#include "scheduler.h"
#endif
#include "pit.h"
#include "exceptions.h"
#include "serial.h"

static struct page_pool physical_pages;
static volatile uint32_t bss_probe;

static void serial_char(char ch)
{
    while (!serial_try_char(ch))
        continue;
}

#ifdef TEST_LAB
#include "lab.h"
#else
static
#endif
void serial_write(const char *s)
{
    while (*s)
        serial_char(*s++);
}

static void serial_decimal(uint32_t value)
{
    char digits[10];
    size_t used = 0;
    do {
        digits[used++] = '0' + value % 10;
        value /= 10;
    } while (value);
    while (used)
        serial_char(digits[--used]);
}

static void serial_hex64(uint64_t value)
{
    static const char digits[] = "0123456789abcdef";
    serial_write("0x");
    for (unsigned i = 0; i < 16; ++i) {
        serial_char(digits[value >> 60]);
        value <<= 4;
    }
}

#ifdef TEST_COOP
#include "coop.h"

void coop_trace(unsigned id, const char *event, uintptr_t sp, unsigned value)
{
    serial_char('A' + id);
    serial_char(' ');
    serial_write(event);
    if (sp) {
        serial_write(" esp=");
        serial_decimal(sp);
        serial_write(" value=");
        serial_decimal(value);
    }
    serial_write("\r\n");
}
#endif

static void report_page(uint32_t address, uint32_t value)
{
    serial_write("PAGE address=");
    serial_hex64(address);
    serial_write(" readback=");
    serial_hex64(value);
    serial_write("\r\n");
}

static bool check_physical_pages(const struct boot_info *info)
{
    if (!pages_init(&physical_pages, info->map, info->count)) {
        serial_write("PAGE_ERR_MAP\r\n");
        return false;
    }
    uint32_t first = page_alloc(&physical_pages);
    uint32_t second = page_alloc(&physical_pages);
    if (first == NO_PHYS_PAGE || second == NO_PHYS_PAGE) {
        serial_write("PAGE_ERR_EXHAUSTED\r\n");
        return false;
    }
    if (first == second || (first | second) % PAGE_SIZE != 0) {
        serial_write("PAGE_ERR_ADDRESS\r\n");
        return false;
    }

    volatile uint32_t *a = (volatile uint32_t *)(uintptr_t)first;
    volatile uint32_t *b = (volatile uint32_t *)(uintptr_t)second;
    *a = 0x13579bdf;
    *b = 0x2468ace0;
    uint32_t read_a = *a;
    uint32_t read_b = *b;
    report_page(first, read_a);
    report_page(second, read_b);
    if (read_a != 0x13579bdf || read_b != 0x2468ace0) {
        serial_write("PAGE_ERR_READBACK\r\n");
        return false;
    }
    serial_write("PAGE_ALLOC_OK\r\n");
    return true;
}

#ifdef TEST_RR
void print_trace(unsigned count)
{
    static const char *const reasons[] = {"start", "continue", "expire", "solo", "finish"};
    for (unsigned i = 0; i < count; ++i) {
        const struct event *e = &trace[i];
        serial_write("IRQ0 ");
        serial_decimal(e->tick);
        serial_char(' ');
        serial_char("ABR"[e->from]);
        serial_write("->");
        serial_char("ABR"[e->to]);
        serial_char(' ');
        serial_write(reasons[e->why]);
        serial_write(" work=");
        serial_decimal(e->work);
        serial_write(" pc=");
        serial_hex64(e->pc);
        serial_write("\r\n");
    }
}
#endif

void kernel_main(const struct boot_info *info)
{
    exceptions_install();
    if ((uintptr_t)info != BOOT_INFO_BASE || info->magic != 0x31494243 ||
        info->version != 1 || info->entry_size != sizeof(struct e820_range) ||
        info->count == 0 || info->count > E820_MAX) {
        serial_write("KERNEL_ERR_BOOTINFO\r\n");
        return;
    }
    if (bss_probe != 0) {
        serial_write("KERNEL_ERR_BSS\r\n");
        return;
    }
    serial_write("IDT_READY\r\n");
#ifdef TEST_UD2
    __asm__ volatile (".global test_ud2\ntest_ud2: ud2");
    __builtin_unreachable();
#elif defined(TEST_GP)
    /* Vector 32 is beyond the exception-only IDT limit, causing a real #GP. */
    __asm__ volatile (".global test_gp\ntest_gp: int $32");
    __builtin_unreachable();
#endif
    serial_write("KERNEL_OK\r\nBSS_PROBE=0\r\nBOOTINFO version=");
    serial_decimal(info->version);
    serial_write(" records=");
    serial_decimal(info->count);
    serial_write("\r\n");

    for (uint32_t i = 0; i < info->count; ++i) {
        const struct e820_range *range = &info->map[i];
        serial_write("E820[");
        serial_decimal(i);
        serial_write("] base=");
        serial_hex64(range->base);
        serial_write(" length=");
        serial_hex64(range->length);
        serial_write(" type=");
        serial_decimal(range->type);
        serial_write("\r\n");
    }
    if (!check_physical_pages(info))
        return;

#ifdef TEST_LAB
    lab_session();
#elif defined(TEST_RR)
    unsigned count = schedule_demo();
    print_trace(count);
    serial_write("RR_END\r\n");
#elif defined(TEST_COOP)
    coop_run();
    serial_write("RUNNER_OK\r\n");
#else
    pit_prepare();
    for (unsigned sample = 0; sample < 4; ++sample) {
        uint32_t tick = pit_wait_tick();
        serial_write("PIT tick=");
        serial_decimal(tick);
        serial_write("\r\n");
    }
    __asm__ volatile ("cli" ::: "memory");
    serial_write("PIT_OK\r\n");
#endif
}
