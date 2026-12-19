#include "coop.h"

extern void coop_switch(uint32_t **old_sp, uint32_t *next_sp);
extern void coop_start(void);

static _Alignas(16) uint32_t stacks[2][1024];
static struct task {
    uint32_t *sp;
    unsigned done;
} tasks[2];
static uint32_t *runner_sp;
static unsigned current;

static void yield(void)
{
    coop_switch(&tasks[current].sp, runner_sp);
}

static void workload(unsigned id)
{
    volatile unsigned value = id ? 10 : 1;
    unsigned rounds = id ? 3 : 2;
    for (unsigned i = 0; i < rounds; ++i) {
        uintptr_t sp;
        value = value * 2 + i;
        __asm__ volatile ("mov %%esp, %0" : "=r"(sp));
        coop_trace(id, "yield", sp, value);
        yield();
        __asm__ volatile ("mov %%esp, %0" : "=r"(sp));
        coop_trace(id, "resume", sp, value);
    }
}

_Noreturn void coop_entry(void)
{
    unsigned id = current;
    workload(id);
    tasks[id].done = 1;
    yield();
    __builtin_trap();
}

void coop_run(void)
{
    for (unsigned i = 0; i < 2; ++i) {
        // Match the four POPs and RET in coop_switch.
        uint32_t *sp = stacks[i] + 1024;
        *--sp = (uintptr_t)coop_start;
        for (unsigned reg = 0; reg < 4; ++reg)
            *--sp = 0;
        tasks[i].sp = sp;
    }

    while (!tasks[0].done || !tasks[1].done) {
        for (current = 0; current < 2; ++current) {
            struct task *task = &tasks[current];
            if (task->done)
                continue;
            coop_switch(&runner_sp, task->sp);
            if (task->done)
                coop_trace(current, "done", 0, 0);
        }
    }
}
