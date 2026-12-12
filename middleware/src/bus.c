#include "aiui/bus.h"

#include "aiui/port.h"
#include "aiui_util.h"

/*
 * 总线 v2：不再保存"每个字段的当前值"，只保存"还没被 V 取走的变更"。
 *
 * 为什么这样改（RAM 角度）：
 *   v1 用 g_state[N] + g_dirty[N]，RAM 正比于 subject 总数。项目有 272 个
 *   字段时就是 272*32 + 272 ≈ 9 KB，而且大多数字段根本不显示。
 *   v2 用一个固定深度的小环，RAM 恒定（AIUI_PENDING_DEPTH * 12 B），
 *   真正的"当前值"存在 V 侧（LVGL 的 lv_subject 里），只有被绑定的字段才
 *   有 lv_subject——于是 RAM 正比于"当前屏实际用到的绑定数"。
 *
 * 语义：
 *   - 同一个 subject 在环里最多一条（再发布就原地更新），所以深度只需
 *     >= 单帧最大变化字段数；
 *   - 环满时丢**最旧**的一条：状态是 latest-wins，旧值被覆盖是安全的；
 *   - 命令/事件仍然是有序、不可丢（队列满时 post 返回 false 并计数）。
 */

/* 待消费状态环。每条 12 B（id + type + union）。 */
static aiui_state g_pending[AIUI_PENDING_DEPTH];
static unsigned   g_head;   /* 下一个写入位置 */
static unsigned   g_tail;   /* 下一个读取位置 */
static unsigned   g_count;

/* 统计：writes=发布次数；coalesced=被合并掉的次数（同值跳过 / 同 id 更新）。 */
static unsigned   g_writes;
static unsigned   g_coalesced;

#if AIUI_STATE_CACHE
/* Host/simulator only: latest value per subject, including values V already
 * consumed.  Strings are borrowed pointers with the same lifetime rules. */
static aiui_state g_cache[AIUI_MAX_SUBJECTS];
static bool       g_cache_valid[AIUI_MAX_SUBJECTS];
#endif

static aiui_cmd   g_cmds[AIUI_CMD_RING];
static unsigned   g_cmd_head, g_cmd_tail, g_cmd_overflow;
static aiui_event g_evs[AIUI_EV_RING];
static unsigned   g_ev_head, g_ev_tail;

/* 值是否相同。字符串用内容比较：同一个 model 数组被原地改写后再次发布，
 * 内容没变就不要再叫醒 UI。 */
static bool same_value(const aiui_state *a, const aiui_state *b)
{
    if (a->type != b->type) return false;
    switch (a->type) {
    case AIUI_VAL_INT:  return a->v.i == b->v.i;
    case AIUI_VAL_BOOL: return a->v.b == b->v.b;
    case AIUI_VAL_STR:  return aiui_str_cmp(a->v.s, b->v.s) == 0;
    default:            return false;
    }
}

/* 写入一条状态。调用方必须持有锁。
 *
 * 三种情况：
 *   1. 环里已有同 id 且值相同 -> 直接丢弃（统计 coalesced）
 *   2. 环里已有同 id 但值变了 -> 原地更新（这样同一字段永远只占一格）
 *   3. 没有 -> 追加；环满则先丢最旧的一条
 */
static void store_locked(const aiui_state *msg)
{
    if (msg->id >= AIUI_MAX_SUBJECTS) return;
    g_writes++;
#if AIUI_STATE_CACHE
    g_cache[msg->id] = *msg;
    g_cache_valid[msg->id] = true;
#endif

    for (unsigned i = 0; i < g_count; i++) {
        unsigned idx = (g_tail + i) % AIUI_PENDING_DEPTH;
        if (g_pending[idx].id != msg->id) continue;
        if (same_value(&g_pending[idx], msg)) {
            g_coalesced++;
            return;
        }
        g_pending[idx] = *msg;
        g_coalesced++;   /* 中间值被合并，只保留最新 */
        return;
    }

    if (g_count == AIUI_PENDING_DEPTH) {
        /* 满了：丢最旧的。状态可以丢中间值，不能丢命令。 */
        g_tail = (g_tail + 1u) % AIUI_PENDING_DEPTH;
        g_count--;
        g_coalesced++;
    }
    g_pending[g_head] = *msg;
    g_head = (g_head + 1u) % AIUI_PENDING_DEPTH;
    g_count++;
}

/* 初始化：清空环和统计。
 * 注意不再填充默认值——默认值由契约生成物给出，
 * V 侧建 lv_subject 时用，M 侧 model init 时用。 */
void aiui_bus_init(void)
{
    aiui_mem_zero(g_pending, sizeof(g_pending));
    g_head = g_tail = g_count = 0;
    g_writes = g_coalesced = 0;
#if AIUI_STATE_CACHE
    aiui_mem_zero(g_cache, sizeof(g_cache));
    aiui_mem_zero(g_cache_valid, sizeof(g_cache_valid));
#endif
    g_cmd_head = g_cmd_tail = g_cmd_overflow = 0;
    g_ev_head = g_ev_tail = 0;
}

static void publish(aiui_id id, aiui_val_type type, int32_t i, bool b, const char *s)
{
    aiui_state m;
    aiui_mem_zero(&m, sizeof(m));
    m.id = id;
    m.type = type;
    if (type == AIUI_VAL_INT) m.v.i = i;
    else if (type == AIUI_VAL_BOOL) m.v.b = b;
    else m.v.s = s;   /* 只借用指针，不复制 */

    aiui_port_lock();
    store_locked(&m);
    aiui_port_unlock();
}

/*
 * 发布 int / bool / string。
 *
 * 字符串的指针必须活到被 V 消费为止：
 *   ✅ 字面量 "PLAYING"
 *   ✅ 静态数组 / 全局常量表
 *   ✅ 应用 model 里的 char 数组成员（地址稳定）
 *   ❌ 函数栈上的临时 char buf[24]（出了作用域就悬空）
 */
void aiui_pub_i(aiui_id id, int32_t v) { publish(id, AIUI_VAL_INT, v, false, 0); }
void aiui_pub_b(aiui_id id, bool v)    { publish(id, AIUI_VAL_BOOL, 0, v, 0); }
void aiui_pub_s(aiui_id id, const char *v) { publish(id, AIUI_VAL_STR, 0, false, v); }

/* V 侧：取走最旧的一条变更。返回 false 表示这一帧没有更多更新。 */
bool aiui_take_state(aiui_state *out)
{
    if (!out || g_count == 0) return false;
    aiui_port_lock();
    if (g_count == 0) {
        aiui_port_unlock();
        return false;
    }
    *out = g_pending[g_tail];
    g_tail = (g_tail + 1u) % AIUI_PENDING_DEPTH;
    g_count--;
    aiui_port_unlock();
    return true;
}

/*
 * 读取"环里最新的一条该 subject"。
 *
 * 注意语义变化：v2 不再保存全量当前值，所以这个函数只在
 * "该变更还没被 V 取走"时才有结果。它用于测试断言/调试，
 * 不是状态数据库——真正的当前值在 V 侧的 lv_subject 里。
 */
bool aiui_latest(aiui_id id, aiui_state *out)
{
    bool found = false;
    if (!out || id >= AIUI_MAX_SUBJECTS) return false;
    aiui_port_lock();
#if AIUI_STATE_CACHE
    if (g_cache_valid[id]) {
        *out = g_cache[id];
        aiui_port_unlock();
        return true;
    }
#endif
    for (unsigned i = g_count; i > 0; i--) {
        unsigned idx = (g_tail + (i - 1u)) % AIUI_PENDING_DEPTH;
        if (g_pending[idx].id == id) {
            *out = g_pending[idx];
            found = true;
            break;
        }
    }
    aiui_port_unlock();
    return found;
}

bool aiui_post_cmd(aiui_id id, int32_t arg)
{
    bool ok = false;
    aiui_port_lock();
    unsigned next = (g_cmd_head + 1u) % AIUI_CMD_RING;
    if (next != g_cmd_tail) {
        g_cmds[g_cmd_head].id = id;
        g_cmds[g_cmd_head].arg = arg;
        g_cmd_head = next;
        ok = true;
    } else {
        g_cmd_overflow++;
    }
    aiui_port_unlock();
    return ok;
}

bool aiui_pop_cmd(aiui_cmd *out)
{
    bool ok = false;
    aiui_port_lock();
    if (g_cmd_tail != g_cmd_head) {
        *out = g_cmds[g_cmd_tail];
        g_cmd_tail = (g_cmd_tail + 1u) % AIUI_CMD_RING;
        ok = true;
    }
    aiui_port_unlock();
    return ok;
}

bool aiui_post_event(aiui_id id, int32_t arg)
{
    bool ok = false;
    aiui_port_lock();
    unsigned next = (g_ev_head + 1u) % AIUI_EV_RING;
    if (next != g_ev_tail) {
        g_evs[g_ev_head].id = id;
        g_evs[g_ev_head].arg = arg;
        g_ev_head = next;
        ok = true;
    }
    aiui_port_unlock();
    return ok;
}

bool aiui_pop_event(aiui_event *out)
{
    bool ok = false;
    aiui_port_lock();
    if (g_ev_tail != g_ev_head) {
        *out = g_evs[g_ev_tail];
        g_ev_tail = (g_ev_tail + 1u) % AIUI_EV_RING;
        ok = true;
    }
    aiui_port_unlock();
    return ok;
}

unsigned aiui_stat_writes(void) { return g_writes; }
unsigned aiui_stat_coalesced(void) { return g_coalesced; }
unsigned aiui_stat_cmd_overflow(void) { return g_cmd_overflow; }
