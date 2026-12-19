#include "scheduler.h"
#include "pit.h"

extern volatile uint32_t pit_ticks;
extern void rr_start(void);
static _Alignas(16) uint32_t stacks[2][1024];
static uint32_t *saved[3];
static struct scheduler sched = {.current = RUNNER};
static volatile unsigned charged[2], progress[2], completed[2];
struct event trace[64];
static unsigned used;

// Each entry runs on its own stack. No voluntary transfer, even on completion.
_Noreturn void rr_worker(void)
{
    unsigned id = sched.current;
    unsigned budget = id == A ? 5 : 10;
    unsigned count = 0;
    do {
        progress[id] = ++count;
    } while (charged[id] < budget || count < 1000);
    completed[id] = 1;
    for (;;)
        __asm__ volatile ("pause");
}

// PUSHAD frame followed by EIP, CS, EFLAGS. IF is clear throughout.
uint32_t *rr_interrupt(uint32_t *frame)
{
    unsigned old = sched.current;
    saved[old] = frame;
    if (old != RUNNER)
        ++charged[old];
    enum reason why = rr_tick(&sched, old != RUNNER && completed[old]);
    if (used < sizeof trace / sizeof trace[0])
        trace[used++] = (struct event){pit_ticks, old, sched.current, why,
                                      old == RUNNER ? 0 : progress[old], frame[8]};
    if (sched.current == RUNNER)
        saved[RUNNER][10] &= ~(1u << 9); // return to the runner with IF clear
    return saved[sched.current];
}

unsigned schedule_demo(void)
{
    for (unsigned i = 0; i < 2; ++i) {
        uint32_t *sp = stacks[i] + 1024;
        *--sp = 0x202;
        *--sp = 0x08;
        *--sp = (uintptr_t)rr_start;
        for (unsigned j = 0; j < 8; ++j)
            *--sp = 0;
        saved[i] = sp;
    }
    pit_prepare();
    __asm__ volatile ("sti; hlt; cli" ::: "memory");
    return used;
}
