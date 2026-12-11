/*
 * 裸机端口：没有 OS，也没有 C 库堆。
 *
 *   - 锁：空实现（假设单线程，或者调用方自己在中断里做保护）
 *   - 日志：空实现
 *   - 时钟：返回 0（核心总线不依赖它）
 *   - 分配：一块静态内存池，按地址顺序维护空闲链表，释放时合并相邻块
 *
 * 池大小由 AIUI_BARE_POOL_SIZE 决定，默认 4KB。
 * 只有 LVGL 适配层和 stdio 剧本加载会用到分配；总线与协议层完全不用堆。
 *
 * 如果你的板子有 RTOS，请不要用这个文件，另写一个 30 行的端口
 * （互斥锁 + 自己的堆），见 PORTING.md。
 */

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

/* 把大小向上对齐到 AIUI_BARE_ALIGN（默认 8 字节），
 * 保证返回给调用方的指针是对齐的。 */
static size_t align_up(size_t n)
{
    return (n + (AIUI_BARE_ALIGN - 1)) & ~(size_t)(AIUI_BARE_ALIGN - 1);
}

/* 首次分配时把整块静态内存变成一个大的空闲块。 */
static void pool_init(void)
{
    g_free = (block *)g_pool;
    g_free->size = AIUI_BARE_POOL_SIZE - sizeof(block);
    g_free->next = 0;
    g_ready = 1;
}

/* 首次适配（first fit）：
 *   1. 遍历空闲链表找第一个够大的块；
 *   2. 如果剩余空间还够放一个块头 + 最小对齐，就把它拆成两块；
 *   3. 从链表摘掉，返回"块头之后"的地址。
 * 找不到返回 0（调用方负责处理失败）。 */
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

/* 按地址顺序插回空闲链表，然后：
 *   1. 和后面的块合并（如果地址相邻）；
 *   2. 和前一个块合并。
 * 这样反复申请/释放不会把池子切碎到不可用。 */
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

/* 单线程/无 OS：空实现。
 * 如果命令来自中断，请改成保存/恢复 PRIMASK 的关中断写法。 */
AIUI_WEAK void aiui_port_lock(void) {}
/* 与 lock 成对，空实现。 */
AIUI_WEAK void aiui_port_unlock(void) {}
/* 无输出设备：丢弃。 */
AIUI_WEAK void aiui_port_log(const char *text) { (void)text; }

/* 没有时钟：返回 0。
 * 只有演示辅助会用到，核心总线不调用。 */
AIUI_WEAK uint32_t aiui_port_tick_ms(void)
{
    /* No clock on bare metal: the integrator supplies one if the demo
     * helpers need it. The core bus never calls this. */
    return 0;
}
