#ifndef SCHEDULER_H
#define SCHEDULER_H
#include <stdint.h>
#include "rr.h"

struct event {
    unsigned tick, from, to;
    enum reason why;
    unsigned work, pc;
};
extern struct event trace[64];
unsigned schedule_demo(void);
#endif
