#include "rr.h"
#include <assert.h>
#include <stdio.h>

int main(void)
{
    struct scheduler s = {.current = RUNNER};
    unsigned left[] = {4, 4};
    assert(rr_tick(&s, 0) == START);
    for (unsigned slice = 1; slice <= 8; ++slice) {
        unsigned id = s.current;
        assert(id == (slice - 1) % 2 && s.state[id] == RUNNING);
        printf("%c ", 'A' + id);
        assert(rr_tick(&s, 0) == CONTINUE && s.current == id);
        int done = --left[id] == 0;
        assert(done == (slice >= 7));
        assert(rr_tick(&s, done) == (done ? FINISH : EXPIRE));
        if (done)
            assert(s.state[id] == DONE);
    }
    assert(s.current == RUNNER);
    puts("fixture: A finished at slice 7, B at 8");
}
