#ifndef AIUI_SCHEMA_H
#define AIUI_SCHEMA_H

#include "aiui/types.h"

/*
 * 契约在运行时的样子。
 *
 * 真正的"唯一真源"是项目里的 contract.json；构建时由
 * tools/gen_contract.py 生成 contract_gen.c，里面实现 aiui_schema()，
 * 返回下面这个只读表。
 *
 * 关键点：中间件本身不认识任何具体项目。它只看到"名字 + 数字"，
 * 所以同一个编译好的 libaiui.a 可以给所有项目用。
 *
 * 表里同时带了默认值、最小值、最大值：
 *   - 默认值：bus 初始化时填进状态数组，M/V 从第一帧起就一致；
 *   - 范围：aiui_clamp_i() 用它在契约层收敛一次，避免 M/V 各写一遍。
 */

typedef struct {
    const char   *name;    /* 字段名，同时用于按名字查找 */
    aiui_val_type type;    /* 类型：int / bool / string */
    int32_t       init_i;  /* int/bool 的初值（bool 用 0/1） */
    int32_t       min_i;   /* int 的下限；max<=min 表示不做范围限制 */
    int32_t       max_i;   /* int 的上限 */
    const char   *init_s;  /* string 的初值 */
} aiui_subject_desc;

typedef struct {
    uint16_t                  version;     /* contract.json 里的 version */
    uint16_t                  n_subjects;
    const aiui_subject_desc  *subjects;
    uint16_t                  n_cmds;
    const char *const        *cmd_names;
    uint16_t                  n_events;
    const char *const        *event_names;
} aiui_schema_t;

/* 由生成的 contract_gen.c 实现。返回的表必须是静态常量、终身有效。 */
const aiui_schema_t *aiui_schema(void);

/* 按名字查 id；找不到返回 AIUI_ID_NONE。
 * 复杂度 O(n)，n 通常只有几十，调用点在初始化或剧本回放，不在每帧热路径。 */

aiui_id aiui_subject_by_name(const char *name);
aiui_id aiui_cmd_by_name(const char *name);
aiui_id aiui_event_by_name(const char *name);

/* 按 id 反查名字；越界时返回 "?"，方便日志直接打印。 */
const char *aiui_subject_name(aiui_id id);
const char *aiui_cmd_name(aiui_id id);
const char *aiui_event_name(aiui_id id);

/* 按契约里的 min/max 收敛整数。只有 type==INT 且 max>min 时才生效。 */
int32_t aiui_clamp_i(aiui_id id, int32_t v);

/* contract.json 里的 version，握手时用来判断两端字段是否同一版。 */
uint16_t aiui_contract_version(void);

#endif /* AIUI_SCHEMA_H */
