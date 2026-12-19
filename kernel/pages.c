#include "pages.h"

#define LOW_MEMORY_END (UINT64_C(1) << 20)
#define PHYSICAL_LIMIT (UINT64_C(1) << 32)

struct boundary {
    uint64_t address;
    int usable_delta, reserved_delta;
};

static void sort_boundaries(struct boundary *edges, unsigned count)
{
    for (unsigned i = 1; i < count; ++i) {
        struct boundary edge = edges[i];
        unsigned j = i;
        while (j && edges[j - 1].address > edge.address) {
            edges[j] = edges[j - 1];
            --j;
        }
        edges[j] = edge;
    }
}

bool pages_init(struct page_pool *pool, const struct e820_range *map, size_t count)
{
    if (pool->initialized || !map || count == 0 || count > E820_MAX)
        return false;

    struct boundary edges[2 * E820_MAX];
    unsigned used = 0;
    for (size_t i = 0; i < count; ++i) {
        uint64_t start = map[i].base;
        if (map[i].length > UINT64_MAX - start)
            return false;
        uint64_t end = start + map[i].length;
        if (start < LOW_MEMORY_END)
            start = LOW_MEMORY_END;
        if (end > PHYSICAL_LIMIT)
            end = PHYSICAL_LIMIT;
        if (start >= end)
            continue;

        int usable = map[i].type == 1;
        int reserved = !usable;
        edges[used++] = (struct boundary){start, usable, reserved};
        edges[used++] = (struct boundary){end, -usable, -reserved};
    }

    sort_boundaries(edges, used);
    int usable = 0, reserved = 0;
    uint64_t start = 0;
    for (unsigned i = 0; i < used;) {
        uint64_t at = edges[i].address;
        bool was_available = usable > 0 && reserved == 0;
        do {
            usable += edges[i].usable_delta;
            reserved += edges[i].reserved_delta;
            ++i;
        } while (i < used && edges[i].address == at);

        bool available = usable > 0 && reserved == 0;
        if (available && !was_available)
            start = at;
        if (was_available && !available) {
            /* Both byte bounds are <= 2^32. The exclusive page number fits u32. */
            uint32_t first = (start + PAGE_SIZE - 1) / PAGE_SIZE;
            uint32_t end = at / PAGE_SIZE;
            /* Each disjoint span consumes two distinct endpoints, at most count spans. */
            if (first < end)
                pool->spans[pool->count++] = (struct page_span){first, end};
        }
    }
    pool->initialized = true;
    return true;
}

uint32_t page_alloc(struct page_pool *pool)
{
    if (!pool->initialized || pool->current == pool->count)
        return NO_PHYS_PAGE;
    struct page_span *span = &pool->spans[pool->current];
    uint32_t address = span->next++ * PAGE_SIZE;
    if (span->next == span->end)
        ++pool->current;
    return address;
}
