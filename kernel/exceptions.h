#ifndef COLLEGE_OS_EXCEPTIONS_H
#define COLLEGE_OS_EXCEPTIONS_H

#include <stddef.h>
#include <stdint.h>

/* At exception_common's incoming ESP, before alignment for the cdecl call. */
struct exception_frame {
    uint32_t vector, error, eip, cs, eflags;
};
_Static_assert(offsetof(struct exception_frame, vector) == 0 &&
               offsetof(struct exception_frame, error) == 4 &&
               offsetof(struct exception_frame, eip) == 8 &&
               offsetof(struct exception_frame, cs) == 12 &&
               offsetof(struct exception_frame, eflags) == 16 &&
               sizeof(struct exception_frame) == 20, "same-CPL 32-bit exception frame");

void exceptions_install(void);
_Noreturn void exception_fatal(const struct exception_frame *frame);
_Noreturn void exception_halt(void);

#endif
