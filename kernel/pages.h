#ifndef COLLEGE_OS_PAGES_H
#define COLLEGE_OS_PAGES_H

#include <stdbool.h>
#include "bootinfo.h"

enum { PAGE_SIZE = 4096, NO_PHYS_PAGE = 0 };

struct page_span {
    uint32_t next, end;          /* page numbers, end exclusive */
};

struct page_pool {
    struct page_span spans[E820_MAX];
    unsigned current, count;
    bool initialized;
};

/* Initialize a zeroed, exclusively owned pool once from a validated v1 map. */
bool pages_init(struct page_pool *pool, const struct e820_range *map, size_t count);
/* Returns an unzeroed physical page address, or NO_PHYS_PAGE on failure. */
uint32_t page_alloc(struct page_pool *pool);

#endif
