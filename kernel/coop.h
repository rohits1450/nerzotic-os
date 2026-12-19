#ifndef COOP_H
#define COOP_H
#include <stdint.h>

void coop_run(void);
void coop_trace(unsigned id, const char *event, uintptr_t sp, unsigned value);
#endif
