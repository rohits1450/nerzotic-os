#ifndef RR_H
#define RR_H

enum { A, B, RUNNER, QUANTUM = 2 };
enum state { READY, RUNNING, DONE };
enum reason { START, CONTINUE, EXPIRE, SOLO, FINISH };

struct scheduler {
    enum state state[2];
    unsigned current, remaining;
};

// Called once per delivered IRQ0. The first tick dispatches A.
static inline enum reason rr_tick(struct scheduler *s, int finished)
{
    unsigned old = s->current;
    if (old == RUNNER) {
        s->current = A;
    } else {
        if (!finished && --s->remaining)
            return CONTINUE;
        s->state[old] = finished ? DONE : READY;
        unsigned other = old ^ 1;
        s->current = s->state[other] == READY ? other : finished ? RUNNER : old;
    }
    if (s->current != RUNNER) {
        s->state[s->current] = RUNNING;
        s->remaining = QUANTUM;
    } else {
        s->remaining = 0;
    }
    if (old == RUNNER)
        return START;
    if (finished)
        return FINISH;
    return old == s->current ? SOLO : EXPIRE;
}

#endif
