/*
 * 剧本 runner：把一份 JSONL 剧本分别喂给 M 侧和 V 侧。
 *
 * 这个文件是整个测试策略的核心：
 *   - M 侧 runner：只跑业务（cmd/event 进，expect_state 断言出），
 *     不需要链接 LVGL，毫秒级跑完；
 *   - V 侧 runner：只跑页面（m2v 状态进，expect_widget/expect_cmd 断言出），
 *     不需要业务代码，喂一段录制流就能回归。
 *
 * 两侧读同一个文件，各自跳过不属于自己的行——所以"同一份剧本、两个进程"
 * 成立，出问题时能立刻二分定位是 M 还是 V。
 *
 * 为了能在裸机上跑，这里刻意不使用 stdio / string.h / malloc：
 *   - 解析在内存 buffer 上做；
 *   - 数字转字符串自己实现（put_i32）；
 *   - 报告通过 aiui_report 回调输出。
 */

#include "aiui/scenario.h"

#include "aiui/bus.h"
#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui_util.h"

/* 不使用 stdio / string.h / malloc：这个文件要能在只有几个 libc 函数的
 * 目标上编译。所有解析都在调用方给的内存 buffer 上完成。 */

typedef enum {
    LK_NONE = 0,
    LK_CMD,
    LK_EVENT,
    LK_SUBJ,
    LK_WIDGET
} line_kind;

typedef struct {
    char      dir[16];
    line_kind kind;
    char      name[40];
    int32_t   ival;
    bool      has_ival;
    char      sval[64];
    bool      has_sval;
} line;

static const aiui_report *g_rep;

/* 把一段文本交给报告输出口；没有报告口就静默丢弃。 */
static void emit(const aiui_report *rep, const char *text)
{
    if (rep && rep->out) rep->out(rep->ctx, text);
}

/* 输出一条失败/诊断信息：优先走 report（跟 JSON 报告同一个出口），
 * 没有 report 时退回 aiui_port_log。 */
static void log_line(const char *text)
{
    if (g_rep && g_rep->out) g_rep->out(g_rep->ctx, text);
    else aiui_port_log(text);
}

/* 把字符串追加到缓冲区，返回新的写入位置。
 * 自己实现是为了不依赖 strcat/sprintf。 */
static char *put_str(char *p, const char *s)
{
    if (!s) s = "";
    while (*s) *p++ = *s++;
    return p;
}

/* 把 int32 转成十进制并追加。
 * 注意 INT32_MIN 的处理：先取 -(v+1) 再 +1，避免 -INT32_MIN 溢出。 */
static char *put_i32(char *p, int32_t v)
{
    char tmp[12];
    int n = 0;
    uint32_t u;
    if (v < 0) { *p++ = '-'; u = (uint32_t)(-(v + 1)) + 1u; }
    else u = (uint32_t)v;
    do {
        tmp[n++] = (char)('0' + (u % 10u));
        u /= 10u;
    } while (u);
    while (n) *p++ = tmp[--n];
    return p;
}

/* --- tiny JSONL scanning ------------------------------------------------ */

/* 在 [s, s+n) 里找子串 pat，返回首次出现的位置；找不到返回 0。
 * 朴素实现，剧本行很短，够用。 */
static const char *find_sub(const char *s, size_t n, const char *pat)
{
    size_t m = aiui_str_len(pat);
    if (m == 0 || n < m) return 0;
    for (size_t i = 0; i + m <= n; i++) {
        if (aiui_mem_cmp(s + i, pat, m) == 0) return s + i;
    }
    return 0;
}

/* 找到 "key" 之后第一个冒号，跳过空白，返回值的起始位置。
 * 只适用于本剧本的扁平 JSON（不处理嵌套/转义）。 */
static const char *after_colon(const char *s, size_t n, const char *pat)
{
    const char *p = find_sub(s, n, pat);
    if (!p) return 0;
    const char *limit = s + n;
    p += aiui_str_len(pat);
    while (p < limit && *p != ':') p++;
    if (p >= limit) return 0;
    p++;
    while (p < limit && (*p == ' ' || *p == '\t')) p++;
    return p;
}

/* 读取一个字符串字段：要求值以双引号开头，拷贝到 out（有界）。
 * 找不到或格式不对返回 false。 */
static bool key_str(const char *s, size_t n, const char *key, char *out, size_t outn)
{
    char pat[32];
    char *q = pat;
    q = put_str(q, "\"");
    q = put_str(q, key);
    q = put_str(q, "\"");
    *q = '\0';

    const char *p = after_colon(s, n, pat);
    if (!p || p >= s + n || *p != '"') return false;
    p++;
    size_t i = 0;
    while (p < s + n && *p != '"' && i + 1 < outn) out[i++] = *p++;
    out[i] = '\0';
    return true;
}

/* 读取一个数字字段。遇到引号/对象/数组开头直接判定不是数字。
 * 支持负号；不支持小数/科学计数法（剧本里不需要）。 */
static bool key_num(const char *s, size_t n, const char *key, int32_t *out)
{
    char pat[32];
    char *q = pat;
    q = put_str(q, "\"");
    q = put_str(q, key);
    q = put_str(q, "\"");
    *q = '\0';

    const char *p = after_colon(s, n, pat);
    if (!p || p >= s + n) return false;
    if (*p == '"' || *p == '{' || *p == '[') return false;

    bool neg = false;
    if (*p == '-') { neg = true; p++; }
    if (p >= s + n || *p < '0' || *p > '9') return false;
    int32_t v = 0;
    while (p < s + n && *p >= '0' && *p <= '9') {
        v = v * 10 + (*p - '0');
        p++;
    }
    *out = neg ? -v : v;
    return true;
}

/* 读取 true/false 字段，转成 1/0 存进 out。 */
static bool key_bool(const char *s, size_t n, const char *key, int32_t *out)
{
    char pat[32];
    char *q = pat;
    q = put_str(q, "\"");
    q = put_str(q, key);
    q = put_str(q, "\"");
    *q = '\0';

    const char *p = after_colon(s, n, pat);
    if (!p) return false;
    if (p + 4 <= s + n && aiui_mem_cmp(p, "true", 4) == 0) { *out = 1; return true; }
    if (p + 5 <= s + n && aiui_mem_cmp(p, "false", 5) == 0) { *out = 0; return true; }
    return false;
}

/* 把一行 JSONL 解析成 line 结构。
 * 先取 dir，再按 cmd/event/subj/widget 之一取 name，
 * 最后取 arg/v/value（数字或布尔）和 v/text（字符串）。 */
static bool parse_line(const char *s, size_t n, line *t)
{
    aiui_mem_zero(t, sizeof(*t));
    if (!key_str(s, n, "dir", t->dir, sizeof(t->dir))) return false;

    static const char *const KEYS[] = { "cmd", "event", "subj", "widget" };
    static const line_kind KINDS[] = { LK_CMD, LK_EVENT, LK_SUBJ, LK_WIDGET };
    for (int i = 0; i < 4; i++) {
        if (key_str(s, n, KEYS[i], t->name, sizeof(t->name))) {
            t->kind = KINDS[i];
            break;
        }
    }
    if (key_num(s, n, "arg", &t->ival) || key_num(s, n, "v", &t->ival) ||
        key_num(s, n, "value", &t->ival) || key_bool(s, n, "v", &t->ival)) {
        t->has_ival = true;
    }
    if (key_str(s, n, "v", t->sval, sizeof(t->sval)) ||
        key_str(s, n, "text", t->sval, sizeof(t->sval))) {
        t->has_sval = true;
    }
    return true;
}

/* --- M side ------------------------------------------------------------- */

/* 断言一条 expect_state：
 *   按名字找 subject -> 读总线最新值 -> 按类型比较。
 * 失败时把"期望/实际"写进日志，方便定位。 */
static int m_check(const line *t)
{
    aiui_id id = aiui_subject_by_name(t->name);
    aiui_state actual;
    if (id == AIUI_ID_NONE || !aiui_latest(id, &actual)) {
        char buf[96];
        char *p = put_str(buf, "  FAIL unknown subject '");
        p = put_str(p, t->name);
        p = put_str(p, "'\n");
        *p = '\0';
        log_line(buf);
        return 1;
    }
    char buf[128];
    char *p;
    bool ok = true;
    switch (actual.type) {
    case AIUI_VAL_INT:
        ok = t->has_ival && actual.v.i == t->ival;
        if (!ok) {
            p = put_str(buf, "  FAIL ");
            p = put_str(p, t->name);
            p = put_str(p, ": expected ");
            p = put_i32(p, t->ival);
            p = put_str(p, ", got ");
            p = put_i32(p, actual.v.i);
            p = put_str(p, "\n");
            *p = '\0';
        }
        break;
    case AIUI_VAL_BOOL:
        ok = t->has_ival && actual.v.b == (t->ival != 0);
        if (!ok) {
            p = put_str(buf, "  FAIL ");
            p = put_str(p, t->name);
            p = put_str(p, ": expected ");
            p = put_i32(p, t->ival);
            p = put_str(p, ", got ");
            p = put_i32(p, actual.v.b ? 1 : 0);
            p = put_str(p, "\n");
            *p = '\0';
        }
        break;
    case AIUI_VAL_STR:
        ok = t->has_sval && aiui_str_cmp(actual.v.s, t->sval) == 0;
        if (!ok) {
            p = put_str(buf, "  FAIL ");
            p = put_str(p, t->name);
            p = put_str(p, ": expected '");
            p = put_str(p, t->has_sval ? t->sval : "?");
            p = put_str(p, "', got '");
            p = put_str(p, actual.v.s);
            p = put_str(p, "'\n");
            *p = '\0';
        }
        break;
    }
    if (!ok) log_line(buf);
    return ok ? 0 : 1;
}

/* 输出 M 侧报告：检查数、失败数、是否通过、以及总线统计。
 * 格式是一行 JSON，方便机器解析。 */
static void report_m(int checks, int failures, const aiui_report *rep)
{
    char buf[192];
    char *p = put_str(buf, "{\"runner\":\"m\",\"checks\":");
    p = put_i32(p, checks);
    p = put_str(p, ",\"failures\":");
    p = put_i32(p, failures);
    p = put_str(p, ",\"pass\":");
    p = put_str(p, failures == 0 ? "true" : "false");
    p = put_str(p, ",\"state_writes\":");
    p = put_i32(p, (int32_t)aiui_stat_writes());
    p = put_str(p, ",\"state_coalesced\":");
    p = put_i32(p, (int32_t)aiui_stat_coalesced());
    p = put_str(p, "}\n");
    *p = '\0';
    emit(rep, buf);
}

/* M 侧主循环。
 * 遍历每一行：cmd/event 入队后立刻 tick 一次（模拟设备每帧抽干队列），
 * expect_state 行做断言，其余行跳过。
 * 返回失败条数。 */
int aiui_run_m_buffer(const char *jsonl, size_t len,
                      const aiui_app_hooks *hooks, const aiui_report *rep)
{
    int failures = 0;
    int checks = 0;
    const char *p = jsonl;
    const char *end = jsonl + len;

    g_rep = rep;
    aiui_bus_init();
    if (hooks && hooks->init) hooks->init();

    while (p < end) {
        const char *nl = p;
        while (nl < end && *nl != '\n') nl++;
        size_t n = (size_t)(nl - p);
        if (n && p[n - 1] == '\r') n--;

        if (n && p[0] != '#') {
            line t;
            if (parse_line(p, n, &t)) {
                if (aiui_str_cmp(t.dir, "cmd") == 0 && t.kind == LK_CMD) {
                    aiui_id id = aiui_cmd_by_name(t.name);
                    if (id == AIUI_ID_NONE) {
                        failures++;
                        log_line("  FAIL unknown cmd\n");
                    } else {
                        aiui_post_cmd(id, t.has_ival ? t.ival : 0);
                        if (hooks && hooks->tick) hooks->tick();
                    }
                } else if (aiui_str_cmp(t.dir, "event") == 0 && t.kind == LK_EVENT) {
                    aiui_id id = aiui_event_by_name(t.name);
                    if (id == AIUI_ID_NONE) {
                        failures++;
                        log_line("  FAIL unknown event\n");
                    } else {
                        aiui_post_event(id, t.has_ival ? t.ival : 0);
                        if (hooks && hooks->tick) hooks->tick();
                    }
                } else if (aiui_str_cmp(t.dir, "tick") == 0) {
                    if (hooks && hooks->tick) hooks->tick();
                } else if (aiui_str_cmp(t.dir, "expect_state") == 0 && t.kind == LK_SUBJ) {
                    checks++;
                    failures += m_check(&t);
                }
            }
        }
        p = nl + 1;
    }

    report_m(checks, failures, rep);
    g_rep = 0;
    return failures;
}

/* --- V side ------------------------------------------------------------- */

/* 把一条 m2v 行注入总线。
 * 按 schema 里该 subject 的类型选择 pub_i/pub_b/pub_s。 */
static void v_apply(const line *t, int *failures)
{
    aiui_id id = aiui_subject_by_name(t->name);
    if (id == AIUI_ID_NONE) {
        (*failures)++;
        log_line("  FAIL unknown subject\n");
        return;
    }
    switch (aiui_schema()->subjects[id].type) {
    case AIUI_VAL_INT:  aiui_pub_i(id, t->has_ival ? t->ival : 0); break;
    case AIUI_VAL_BOOL: aiui_pub_b(id, t->has_ival ? (t->ival != 0) : false); break;
    case AIUI_VAL_STR:  aiui_pub_s(id, t->has_sval ? t->sval : ""); break;
    }
}

/* V 侧失败信息：文本类断言（期望 "abc"，实际 "abd"）。 */
static void fail_text(const char *name, const char *exp, const char *got)
{
    char buf[200];
    char *p = put_str(buf, "  FAIL ");
    p = put_str(p, name);
    p = put_str(p, ": expected '");
    p = put_str(p, exp);
    p = put_str(p, "', got '");
    p = put_str(p, got);
    p = put_str(p, "'\n");
    *p = '\0';
    log_line(buf);
}

/* V 侧失败信息：数值类断言。 */
static void fail_number(const char *name, int32_t exp, int32_t got)
{
    char buf[160];
    char *p = put_str(buf, "  FAIL ");
    p = put_str(p, name);
    p = put_str(p, ": expected ");
    p = put_i32(p, exp);
    p = put_str(p, ", got ");
    p = put_i32(p, got);
    p = put_str(p, "\n");
    *p = '\0';
    log_line(buf);
}

/* V 侧失败信息：期望某个命令/事件，实际收到另一个。 */
static void fail_name(const char *what, const char *exp, const char *got)
{
    char buf[160];
    char *p = put_str(buf, "  FAIL expected ");
    p = put_str(p, what);
    p = put_str(p, " '");
    p = put_str(p, exp);
    p = put_str(p, "', got '");
    p = put_str(p, got);
    p = put_str(p, "'\n");
    *p = '\0';
    log_line(buf);
}

/* 输出 V 侧报告（一行 JSON），带上 backend 名字。 */
static void report_v(const aiui_backend *be, int checks, int failures, const aiui_report *rep)
{
    char buf[192];
    char *p = put_str(buf, "{\"runner\":\"v\",\"backend\":\"");
    p = put_str(p, be->name ? be->name : "?");
    p = put_str(p, "\",\"checks\":");
    p = put_i32(p, checks);
    p = put_str(p, ",\"failures\":");
    p = put_i32(p, failures);
    p = put_str(p, ",\"pass\":");
    p = put_str(p, failures == 0 ? "true" : "false");
    p = put_str(p, ",\"state_coalesced\":");
    p = put_i32(p, (int32_t)aiui_stat_coalesced());
    p = put_str(p, "}\n");
    *p = '\0';
    emit(rep, buf);
}

/* V 侧主循环。
 * 遍历每一行：m2v 注入状态并泵一帧，tap/set 模拟交互，
 * expect_widget/expect_cmd/expect_event 做断言，其余行跳过。
 * 返回失败条数。 */
int aiui_run_v_buffer(const char *jsonl, size_t len,
                      const aiui_backend *be, const aiui_report *rep)
{
    int failures = 0;
    int checks = 0;
    const char *p = jsonl;
    const char *end = jsonl + len;

    g_rep = rep;
    aiui_bus_init();
    be->init();

    while (p < end) {
        const char *nl = p;
        while (nl < end && *nl != '\n') nl++;
        size_t n = (size_t)(nl - p);
        if (n && p[n - 1] == '\r') n--;

        if (n && p[0] != '#') {
            line t;
            if (parse_line(p, n, &t)) {
                if (aiui_str_cmp(t.dir, "m2v") == 0 && t.kind == LK_SUBJ) {
                    v_apply(&t, &failures);
                    be->pump();
                } else if (aiui_str_cmp(t.dir, "pump") == 0) {
                    be->pump();
                } else if (aiui_str_cmp(t.dir, "tap") == 0 && t.kind == LK_WIDGET) {
                    be->tap(t.name);
                    be->pump();
                } else if (aiui_str_cmp(t.dir, "set") == 0 && t.kind == LK_WIDGET) {
                    be->set_value(t.name, t.has_ival ? t.ival : 0);
                    be->pump();
                } else if (aiui_str_cmp(t.dir, "expect_widget") == 0 && t.kind == LK_WIDGET) {
                    checks++;
                    if (t.has_sval) {
                        const char *got = be->text(t.name);
                        if (aiui_str_cmp(got, t.sval) != 0) {
                            failures++;
                            fail_text(t.name, t.sval, got);
                        }
                    } else {
                        int32_t got = be->value(t.name);
                        if (got != t.ival) {
                            failures++;
                            fail_number(t.name, t.ival, got);
                        }
                    }
                } else if (aiui_str_cmp(t.dir, "expect_event") == 0 && t.kind == LK_EVENT) {
                    checks++;
                    aiui_event e;
                    if (!aiui_pop_event(&e)) {
                        failures++;
                        log_line("  FAIL expected event, none emitted\n");
                    } else if (aiui_str_cmp(aiui_event_name(e.id), t.name) != 0) {
                        failures++;
                        fail_name("event", t.name, aiui_event_name(e.id));
                    }
                } else if (aiui_str_cmp(t.dir, "expect_cmd") == 0 && t.kind == LK_CMD) {
                    checks++;
                    aiui_cmd c;
                    if (!aiui_pop_cmd(&c)) {
                        failures++;
                        log_line("  FAIL expected cmd, none emitted\n");
                    } else if (aiui_str_cmp(aiui_cmd_name(c.id), t.name) != 0) {
                        failures++;
                        fail_name("cmd", t.name, aiui_cmd_name(c.id));
                    }
                }
            }
        }
        p = nl + 1;
    }

    report_v(be, checks, failures, rep);
    g_rep = 0;
    return failures;
}
