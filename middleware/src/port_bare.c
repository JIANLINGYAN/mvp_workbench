/* Bare-metal port: no OS, no libc heap.
 *
 *   - lock/unlock are no-ops (single-threaded or interrupt-free usage)
 *   - log is a no-op
 *   - alloc/free use a static pool, address-ordered with coalescing
 *
 * If your target has an RTOS, do not use this file: write a 30-line port with
 * your own mutex and heap (see PORTING.md).
 */
#include "aiui/port.h"

#ifndef AIUI_BARE_POOL_SIZE
#define AIUI_BARE_POOL_SIZE 4096
#endif

#ifndef AIUI_BARE_ALIGN
#define AIUI_BARE_ALIGN 8
#endif

typedef struct block {
    size_t size;          /* payload bytes, header excluded */
    struct block *next;   /* next free block, NULL for the last one */
} block;

static unsigned char g_pool[AIUI_BARE_POOL_SIZE];
static block *g_free;
static int g_ready;

static size_t align_up(size_t n)
{
    return (n + (AIUI_BARE_ALIGN - 1)) & ~(size_t)(AIUI_BARE_ALIGN - 1);
}

static void pool_init(void)
{
    g_free = (block *)g_pool;
    g_free->size = AIUI_BARE_POOL_SIZE - sizeof(block);
    g_free->next = 0;
    g_ready = 1;
}

AIUI_WEAK void *aiui_port_alloc(size_t n)
{
    block *prev = 0;
    block *cur;
    size_t need;

    if (!g_ready) pool_init();
    if (n == 0) return 0;
    need = align_up(n);

    for (cur = g_free; cur; prev = cur, cur = cur->next) {
        if (cur->size < need) continue;
        if (cur->size >= need + sizeof(block) + AIUI_BARE_ALIGN) {
            block *rest = (block *)((unsigned char *)cur + sizeof(block) + need);
            rest->size = cur->size - need - sizeof(block);
            rest->next = cur->next;
            cur->size = need;
            cur->next = rest;
        }
        if (prev) prev->next = cur->next;
        else g_free = cur->next;
        return (void *)((unsigned char *)cur + sizeof(block));
    }
    return 0;
}

AIUI_WEAK void aiui_port_free(void *p)
{
    block *b;
    block *prev = 0;
    block *cur;

    if (!p) return;
    b = (block *)((unsigned char *)p - sizeof(block));

    /* address-ordered insert */
    for (cur = g_free; cur && cur < b; prev = cur, cur = cur->next) {}
    b->next = cur;
    if (prev) prev->next = b;
    else g_free = b;

    /* coalesce with the next block */
    if (b->next && (unsigned char *)b + sizeof(block) + b->size == (unsigned char *)b->next) {
        b->size += sizeof(block) + b->next->size;
        b->next = b->next->next;
    }
    /* coalesce with the previous block */
    if (prev && (unsigned char *)prev + sizeof(block) + prev->size == (unsigned char *)b) {
        prev->size += sizeof(block) + b->size;
        prev->next = b->next;
    }
}

AIUI_WEAK void aiui_port_lock(void) {}
AIUI_WEAK void aiui_port_unlock(void) {}
AIUI_WEAK void aiui_port_log(const char *text) { (void)text; }

AIUI_WEAK uint32_t aiui_port_tick_ms(void)
{
    /* No clock on bare metal: the integrator supplies one if the demo
     * helpers need it. The core bus never calls this. */
    return 0;
}
