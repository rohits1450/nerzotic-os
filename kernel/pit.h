#ifndef COLLEGE_OS_PIT_H
#define COLLEGE_OS_PIT_H

#include <stdint.h>

/* Single CPU, IF clear on entry. The first wait enables hardware interrupts. */
void pit_prepare(void);
uint32_t pit_wait_tick(void);

#endif
