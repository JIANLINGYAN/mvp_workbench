#ifndef AIUI_TYPES_H
#define AIUI_TYPES_H

#include "aiui/config.h"

#include <stdint.h>

#ifndef __cplusplus
#include <stdbool.h>
#endif

AIUI_EXTERN_C_BEGIN

/*
 * 三个定长结构体：整个框架的"词汇表"（中文阅读版）。
 *
 * v2 的重要变化：字符串不再按值内联 24 字节，而是**指针**。
 * 理由：
 *   - 大多数字符串是只读的（字面量/常量表），复制纯属浪费；
 *   - 只有极少数需要可写缓冲，那些由 V 侧（lv_subject 的 string 模式）
 *     或应用自己的 model 数组持有。
 * 代价：发布字符串时，指针必须活到被 V 消费为止。
 *   ✅ 字符串字面量、静态数组、model 里的 char 数组（地址稳定）
 *   ❌ 栈上的临时 snprintf 缓冲
 * 规则写在 aiui_pub_s 的注释里。
 *
 * 因此 aiui_state 从 32 B 降到 12 B（32 位目标），待消费环也跟着变小。
 */

typedef uint16_t aiui_id;

#define AIUI_ID_NONE ((aiui_id)0xFFFFu)

typedef enum {
    AIUI_VAL_INT  = 0,
    AIUI_VAL_BOOL = 1,
    AIUI_VAL_STR  = 2
} aiui_val_type;

/* M -> V：一个 subject 的当前值。 */
typedef struct {
    aiui_id       id;
    aiui_val_type type;
    union {
        int32_t     i;
        bool        b;
        const char *s;   /* 只借用，不拥有；调用方保证生命周期 */
    } v;
} aiui_state;

/* V -> M：用户意图。有序、不可丢。 */
typedef struct {
    aiui_id id;
    int32_t arg;
} aiui_cmd;

/* V -> M：需要业务判断的输入事实。有序。 */
typedef struct {
    aiui_id id;
    int32_t arg;
} aiui_event;

AIUI_EXTERN_C_END

#endif /* AIUI_TYPES_H */
