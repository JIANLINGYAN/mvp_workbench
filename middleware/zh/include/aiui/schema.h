#ifndef AIUI_SCHEMA_H
#define AIUI_SCHEMA_H

#include "aiui/types.h"

/*
 * 契约在运行时的样子（由 contract.json 生成，中文阅读版）。
 *
 * v2 新增 str_ram：
 *   字符串 subject 分两种存储策略
 *     str_ram = 0  "flash"：V 用 pointer subject，零拷贝零 RAM，
 *                  发布方给的字面量/静态缓冲地址必须稳定
 *     str_ram = 1  "ram"  ：V 给这个 subject 分配两块 AIUI_STR_LEN 缓冲，
 *                  发布时把内容拷进去，适合会原地被改写的字段
 *   数量受 AIUI_MAX_RAM_STRINGS 限制（默认 6）。
 */

typedef struct {
    const char   *name;
    aiui_val_type type;
    int32_t       init_i;
    int32_t       min_i;
    int32_t       max_i;
    const char   *init_s;
    uint8_t       str_ram;   /* 仅 type==AIUI_VAL_STR 有意义 */
} aiui_subject_desc;

typedef struct {
    uint16_t                  version;
    uint16_t                  n_subjects;
    const aiui_subject_desc  *subjects;
    uint16_t                  n_cmds;
    const char *const        *cmd_names;
    uint16_t                  n_events;
    const char *const        *event_names;
} aiui_schema_t;

const aiui_schema_t *aiui_schema(void);

aiui_id aiui_subject_by_name(const char *name);
aiui_id aiui_cmd_by_name(const char *name);
aiui_id aiui_event_by_name(const char *name);

const char *aiui_subject_name(aiui_id id);
const char *aiui_cmd_name(aiui_id id);
const char *aiui_event_name(aiui_id id);

int32_t aiui_clamp_i(aiui_id id, int32_t v);

uint16_t aiui_contract_version(void);

#endif /* AIUI_SCHEMA_H */
