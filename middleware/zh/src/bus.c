#include "aiui/bus.h"

#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui_util.h"

/*
 * 总线实现。
 *
 * 数据结构只有四组：
 *   g_state[]   每个 subject 的"当前值"（权威副本，不是历史）
 *   g_dirty[]   每个 subject 是否有"还没被 V 取走"的更新（0/1 标记）
 *   g_cmds[]    V -> M 命令环形队列
 *   g_evs[]     V -> M 事件环形队列
 *
 * 为什么状态用"当前值 + 脏标记"而不是队列：
 *   状态只需要最新值。如果用队列，高频写入会让 V 追赶历史值，既浪费 CPU
 *   又会让界面看起来"慢半拍"。用脏标记 + 单份当前值，天然实现 latest-wins。
 *
 * 全部是静态数组：RAM 在链接期就确定，运行期零分配。
 * 上限由 aiui/config.h 的 AIUI_MAX_SUBJECTS / AIUI_CMD_RING / AIUI_EV_RING 决定。
 */

/* ---- 静态存储 --------------------------------------------------------- */

/* 每个 subject 的当前值。索引就是 subject id。 */
static aiui_state g_state[AIUI_MAX_SUBJECTS];
/* 每个 subject 的脏标记：1 表示自上次 aiui_take_state 后有变化。 */
static uint8_t    g_dirty[AIUI_MAX_SUBJECTS];
/* 统计：总发布次数 / 因值未变被合并掉的次数。 */
static unsigned   g_writes;
static unsigned   g_coalesced;

/* 命令环形队列。head 指向下一个写入位置，tail 指向下一个读取位置。
 * 空队列：head == tail；满队列：head 的下一格 == tail（牺牲一格）。 */
static aiui_cmd   g_cmds[AIUI_CMD_RING];
static unsigned   g_cmd_head, g_cmd_tail, g_cmd_overflow;
/* 事件环形队列，规则同上。 */
static aiui_event g_evs[AIUI_EV_RING];
static unsigned   g_ev_head, g_ev_tail;

/* ---- 内部工具 --------------------------------------------------------- */

/* 比较两条状态消息的值是否相同。
 *
 * 这是"防回环"的核心：滑条被用户拖动 -> V 发 VALUE_CHANGED -> M 收敛后
 * 发布 volume -> V 把 volume 写回滑条 -> 滑条又触发 VALUE_CHANGED……
 * 因为 M 发布的值和总线上已有的值相同，这里会判定"没变"，直接丢弃，
 * 不会产生第二次唤醒。
 *
 * 注意类型不同也算"变了"：同一字段在契约里类型固定，出现类型不同
 * 通常意味着两端版本错位，保守地当成变化处理。 */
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

/* 写入一条状态。调用方必须已经持有 aiui_port_lock。
 *
 * 之所以把"加锁"和"写入"拆开：publish() 里需要先构造消息（可能比较长），
 * 只在真正改共享数据时才进临界区，临界区越短越好。 */
static void store_locked(const aiui_state *msg)
{
    if (msg->id >= AIUI_MAX_SUBJECTS) return;   /* 越界静默忽略，保护内存 */
    g_writes++;
    if (same_value(&g_state[msg->id], msg)) {
        /* 值没变：不叫醒 UI。这就是防止
         * widget -> event -> state -> widget 反馈环的那道闸。 */
        g_coalesced++;
        return;
    }
    g_state[msg->id] = *msg;
    g_dirty[msg->id] = 1;
}

/* ---- 对外接口 --------------------------------------------------------- */

/*
 * 初始化总线。
 *
 * 做两件事：
 *   1. 清空所有内部状态和统计；
 *   2. 按契约里的默认值把 g_state 填好。
 *
 * 第 2 点很重要：M 和 V 在"第一帧之前"就必须对状态有相同认知。
 * 如果默认值只写在 M 里，V 刚创建时会是 0，界面会闪一下再跳到正确值。
 */
void aiui_bus_init(void)
{
    const aiui_schema_t *s = aiui_schema();
    aiui_mem_zero(g_state, sizeof(g_state));
    aiui_mem_zero(g_dirty, sizeof(g_dirty));
    g_writes = g_coalesced = 0;
    g_cmd_head = g_cmd_tail = g_cmd_overflow = 0;
    g_ev_head = g_ev_tail = 0;

    for (uint16_t i = 0; i < s->n_subjects && i < AIUI_MAX_SUBJECTS; i++) {
        const aiui_subject_desc *d = &s->subjects[i];
        aiui_state m;
        aiui_mem_zero(&m, sizeof(m));
        m.id = i;
        m.type = d->type;
        switch (d->type) {
        case AIUI_VAL_INT:  m.v.i = d->init_i; break;
        case AIUI_VAL_BOOL: m.v.b = d->init_i != 0; break; /* bool 在契约里存 0/1 */
        case AIUI_VAL_STR:  aiui_str_copy(m.v.s, d->init_s, AIUI_STR_LEN); break;
        }
        g_state[i] = m;
    }
}

/* 三个 aiui_pub_* 的公共实现：先构造消息，再加锁写入。 */
static void publish(aiui_id id, aiui_val_type type, int32_t i, bool b, const char *s)
{
    aiui_state m;
    aiui_mem_zero(&m, sizeof(m));
    m.id = id;
    m.type = type;
    if (type == AIUI_VAL_INT) m.v.i = i;
    else if (type == AIUI_VAL_BOOL) m.v.b = b;
    else aiui_str_copy(m.v.s, s, AIUI_STR_LEN);

    aiui_port_lock();
    store_locked(&m);
    aiui_port_unlock();
}

/* 发布 int / bool / string。M 侧只调用这三个函数，
 * 完全不需要知道页面里有哪些控件。 */
void aiui_pub_i(aiui_id id, int32_t v) { publish(id, AIUI_VAL_INT, v, false, 0); }
void aiui_pub_b(aiui_id id, bool v)    { publish(id, AIUI_VAL_BOOL, 0, v, 0); }
void aiui_pub_s(aiui_id id, const char *v) { publish(id, AIUI_VAL_STR, 0, false, v); }

/*
 * 取走一个"脏"字段。
 *
 * 返回的是该字段的**最新值**（不是变化那一刻的值）。如果两次调用之间
 * 这个字段变了 5 次，这里只返回最后一次——这就是 latest-wins。
 *
 * 一次只返回一个，是为了让调用方（aiui_view_pump）能边取边处理，
 * 不需要额外分配数组。循环 while(aiui_take_state(&s)) 即可清空本轮更新。
 */
bool aiui_take_state(aiui_state *out)
{
    const aiui_schema_t *s = aiui_schema();
    bool found = false;
    if (!out) return false;

    aiui_port_lock();
    for (uint16_t i = 0; i < s->n_subjects && i < AIUI_MAX_SUBJECTS; i++) {
        if (g_dirty[i]) {
            g_dirty[i] = 0;
            *out = g_state[i];
            found = true;
            break;
        }
    }
    aiui_port_unlock();
    return found;
}

/* 只读最新值，不消费脏标记。给测试断言和调试用。 */
bool aiui_latest(aiui_id id, aiui_state *out)
{
    bool ok = false;
    if (!out || id >= AIUI_MAX_SUBJECTS) return false;
    aiui_port_lock();
    if (id < aiui_schema()->n_subjects) {
        *out = g_state[id];
        ok = true;
    }
    aiui_port_unlock();
    return ok;
}

/*
 * 命令入队。环形缓冲区，满时返回 false 并计数——绝不覆盖旧命令。
 *
 * 为什么满队列要牺牲一格：用 head/tail 相等表示空，如果允许写满，
 * 满和空就无法区分了。
 */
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

/* 命令出队。FIFO，保证顺序。 */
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

/* 事件入队/出队，语义与命令完全一致。 */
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

/* 统计读取。注意这几个没有加锁：它们是调试/报告用的近似值，
 * 在单线程 runner 里调用；多线程下允许有一拍的偏差。 */
unsigned aiui_stat_writes(void) { return g_writes; }
unsigned aiui_stat_coalesced(void) { return g_coalesced; }
unsigned aiui_stat_cmd_overflow(void) { return g_cmd_overflow; }
