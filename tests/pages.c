/* Host tests exercise the guest allocator using physical address numbers only. */
#include <assert.h>
#include <stdio.h>
#include "pages.h"

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

static void expect_allocations(const struct e820_range *map, size_t count,
                               const uint32_t *expected, size_t pages)
{
    struct page_pool pool = {0};
    assert(pages_init(&pool, map, count));
    for (size_t i = 0; i < pages; ++i)
        assert(page_alloc(&pool) == expected[i]);
    assert(page_alloc(&pool) == NO_PHYS_PAGE);
    assert(page_alloc(&pool) == NO_PHYS_PAGE);
}

static void tiny_pool(void)
{
    const struct e820_range map[] = {{0x400000, 3 * PAGE_SIZE, 1}};
    const uint32_t pages[] = {0x400000, 0x401000, 0x402000};
    expect_allocations(map, COUNT(map), pages, COUNT(pages));
}

static void low_and_unaligned(void)
{
    const struct e820_range map[] = {
        {0, 0x101800, 1}, {0x300001, 0x2fff, 1}, {0x400000, 4095, 1},
        {0x500001, 4096, 1}, {0x600000, 0, 1}
    };
    const uint32_t pages[] = {0x100000, 0x301000, 0x302000};
    expect_allocations(map, COUNT(map), pages, COUNT(pages));
}

static void unsorted_overlaps(void)
{
    const struct e820_range map[] = {
        {0x203fff, 2, 99},       /* one byte in each of two adjacent pages */
        {0x201fff, 1, 2},
        {0x202800, 0x4800, 1},
        {0x200000, 0x2800, 1},   /* joins at an unaligned boundary */
        {0x204000, 0x2000, 1},   /* duplicated usable coverage */
        {0x206000, 0, 2}         /* an empty reservation excludes no bytes */
    };
    const uint32_t pages[] = {0x200000, 0x202000, 0x205000, 0x206000};
    expect_allocations(map, COUNT(map), pages, COUNT(pages));
}

static void physical_limit(void)
{
    const uint64_t limit = UINT64_C(1) << 32;
    struct e820_range map[] = {
        {limit + PAGE_SIZE, 0x3000, 1},
        {limit - 0x2800, 0x7000, 1}
    };
    const uint32_t last_two[] = {0xffffe000, 0xfffff000};
    expect_allocations(map, COUNT(map), last_two, COUNT(last_two));
    map[0] = (struct e820_range){limit - 1, 2, 2};
    expect_allocations(map, COUNT(map), last_two, 1);
    map[0] = (struct e820_range){limit - 0x2800, 0x7000, 2};
    expect_allocations(map, COUNT(map), NULL, 0);
}

static void maximal_fragmentation(void)
{
    struct e820_range map[E820_MAX];
    uint32_t expected[E820_MAX];
    const uint32_t base = 0x800000;
    map[0] = (struct e820_range){base, (2 * E820_MAX - 1) * PAGE_SIZE, 1};
    for (unsigned i = 0; i < E820_MAX; ++i) {
        expected[i] = base + 2 * i * PAGE_SIZE;
        if (i)
            map[i] = (struct e820_range){expected[i] - 1, 1, 2};
    }
    expect_allocations(map, COUNT(map), expected, COUNT(expected));
}

static void invalid_maps(void)
{
    struct page_pool pool = {0};
    struct e820_range map[] = {{0x200000, 4096, 1}, {0x100000, UINT64_MAX, 2}};
    assert(!pages_init(&pool, map, COUNT(map)));
    assert(page_alloc(&pool) == NO_PHYS_PAGE);
    map[1].type = 1;
    assert(!pages_init(&pool, map, COUNT(map)));
    assert(!pages_init(&pool, NULL, 1));
    assert(!pages_init(&pool, map, 0));
    assert(!pages_init(&pool, map, E820_MAX + 1));
    assert(page_alloc(&pool) == NO_PHYS_PAGE);
}

static void init_only_once(void)
{
    struct page_pool pool = {0};
    const struct e820_range map[] = {{0x300000, 8192, 1}};
    assert(pages_init(&pool, map, COUNT(map)));
    assert(page_alloc(&pool) == 0x300000);
    assert(!pages_init(&pool, map, COUNT(map)));
    assert(page_alloc(&pool) == 0x301000);
    assert(page_alloc(&pool) == NO_PHYS_PAGE);
}

int main(void)
{
    tiny_pool();
    low_and_unaligned();
    unsorted_overlaps();
    physical_limit();
    maximal_fragmentation();
    invalid_maps();
    init_only_once();
    puts("7 allocator test groups passed (synthetic addresses, no page accesses)");
    return 0;
}
