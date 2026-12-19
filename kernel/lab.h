#ifndef LAB_H
#define LAB_H
#include <stdbool.h>
bool lab_export(const char *answer, unsigned count);
void console(void);
void serial_write(const char *s);
void print_trace(unsigned count);
void lab_session(void);
#endif
