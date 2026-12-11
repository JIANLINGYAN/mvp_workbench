#include "aiui/bus.h"

#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui_util.h"

/* All storage is static: the RAM cost is known at link time and there is no
 * malloc anywhere in the bus. */
static aiui_state g_state[AIUI_MAX_SUBJECTS];
static uint8_t    g_dirty[AIUI_MAX_SUBJECTS];
static unsigned   g_writes;
static unsigned   g_coalesced;

static aiui_cmd   g_cmds[AIUI_CMD_RING];
static unsigned   g_cmd_head, g_cmd_tail, g_cmd_overflow;
static aiui_event g_evs[AIUI_EV_RING];
static unsigned   g_ev_head, g_ev_tail;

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

static void store_locked(const aiui_state *msg)
{
    if (msg->id >= AIUI_MAX_SUBJECTS) return;
    g_writes++;
    if (same_value(&g_state[msg->id], msg)) {
        /* Same value: do not wake the UI. This is what stops the
         * widget -> event -> state -> widget feedback loop. */
        g_coalesced++;
        return;
    }
    g_state[msg->id] = *msg;
    g_dirty[msg->id] = 1;
}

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
        case AIUI_VAL_BOOL: m.v.b = d->init_i != 0; break;
        case AIUI_VAL_STR:  aiui_str_copy(m.v.s, d->init_s, AIUI_STR_LEN); break;
        }
        g_state[i] = m;
    }
}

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

void aiui_pub_i(aiui_id id, int32_t v) { publish(id, AIUI_VAL_INT, v, false, 0); }
void aiui_pub_b(aiui_id id, bool v)    { publish(id, AIUI_VAL_BOOL, 0, v, 0); }
void aiui_pub_s(aiui_id id, const char *v) { publish(id, AIUI_VAL_STR, 0, false, v); }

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
