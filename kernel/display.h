#ifndef DISPLAY_H
#define DISPLAY_H
#include <stdint.h>
#include <stdbool.h>

enum { UP = 128, DOWN, LEFT, RIGHT, BACKTAB };
bool display_init(void);
const char *campus_name(void);
void artwork(int x, int y, bool photo);
void box(int x, int y, int w, int h, unsigned color);
int label(int x, int y, const char *s, unsigned ink, int scale);
int key(void);
#endif
