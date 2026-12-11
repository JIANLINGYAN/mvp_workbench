#include "aiui/schema.h"

#include "aiui_util.h"

/*
 * 契约查询的实现。
 *
 * 这里所有函数都通过 aiui_schema() 拿到那张只读表——表由生成的
 * contract_gen.c 提供。中间件不知道任何具体项目，所以这些函数是通用的。
 *
 * 性能说明：都是线性扫描，n 通常几十。调用点主要在初始化、剧本回放、
 * 出错日志，不在每帧热路径；如果将来有高频按名字查找，可以在生成器里
 * 额外生成一张哈希表，接口不用变。
 */

/* 按名字找 subject id。找不到返回 AIUI_ID_NONE（0xFFFF）。 */
aiui_id aiui_subject_by_name(const char *name)
{
    const aiui_schema_t *s = aiui_schema();
    if (!name) return AIUI_ID_NONE;
    for (uint16_t i = 0; i < s->n_subjects; i++) {
        if (aiui_str_cmp(s->subjects[i].name, name) == 0) return (aiui_id)i;
    }
    return AIUI_ID_NONE;
}

/* 按名字找命令 id。 */
aiui_id aiui_cmd_by_name(const char *name)
{
    const aiui_schema_t *s = aiui_schema();
    if (!name) return AIUI_ID_NONE;
    for (uint16_t i = 0; i < s->n_cmds; i++) {
        if (aiui_str_cmp(s->cmd_names[i], name) == 0) return (aiui_id)i;
    }
    return AIUI_ID_NONE;
}

/* 按名字找事件 id。 */
aiui_id aiui_event_by_name(const char *name)
{
    const aiui_schema_t *s = aiui_schema();
    if (!name) return AIUI_ID_NONE;
    for (uint16_t i = 0; i < s->n_events; i++) {
        if (aiui_str_cmp(s->event_names[i], name) == 0) return (aiui_id)i;
    }
    return AIUI_ID_NONE;
}

/* 反查名字。越界不崩，返回 "?"，这样日志里直接打印也不会出事。 */
const char *aiui_subject_name(aiui_id id)
{
    const aiui_schema_t *s = aiui_schema();
    return (id < s->n_subjects) ? s->subjects[id].name : "?";
}

const char *aiui_cmd_name(aiui_id id)
{
    const aiui_schema_t *s = aiui_schema();
    return (id < s->n_cmds) ? s->cmd_names[id] : "?";
}

const char *aiui_event_name(aiui_id id)
{
    const aiui_schema_t *s = aiui_schema();
    return (id < s->n_events) ? s->event_names[id] : "?";
}

/* 契约版本号，握手时用来判断两端字段是否同一版。 */
uint16_t aiui_contract_version(void)
{
    return aiui_schema()->version;
}

/*
 * 按契约收敛整数。
 *
 * 为什么放在契约层：如果 M 和 V 各写一遍 clamp，两边阈值迟早会不一致。
 * 这里用 contract.json 里的 min/max 做唯一实现。
 *
 * 注意：只有"类型是 int 且 max > min"才做限制。max <= min 表示作者没有
 * 声明范围（生成器对没有 min/max 的字段填 0/0），此时原样返回。
 */
int32_t aiui_clamp_i(aiui_id id, int32_t v)
{
    const aiui_schema_t *s = aiui_schema();
    if (id >= s->n_subjects) return v;
    const aiui_subject_desc *d = &s->subjects[id];
    if (d->type != AIUI_VAL_INT || d->max_i <= d->min_i) return v;
    if (v < d->min_i) v = d->min_i;
    if (v > d->max_i) v = d->max_i;
    return v;
}
