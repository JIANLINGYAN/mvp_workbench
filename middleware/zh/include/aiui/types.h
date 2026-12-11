#ifndef AIUI_TYPES_H
#define AIUI_TYPES_H

#include "aiui/config.h"

#include <stdint.h>

#ifndef __cplusplus
#include <stdbool.h>
#endif

AIUI_EXTERN_C_BEGIN

/*
 * 三个定长结构体：整个框架的"词汇表"。
 *
 * 设计约束（很重要）：
 *   1. 不含指针 —— 可以直接 memcpy、可以过串口、可以放进环形队列；
 *   2. 不含 LVGL 类型 —— M 侧编译时完全不需要 lvgl.h；
 *   3. 字段宽度固定（int32_t / uint16_t）—— 不会因为平台是 8/16/32 位而变。
 *
 * 注意：结构体本身在内存里的布局仍受编译器 padding 影响，所以跨进程传输
 * 不能直接 memcpy 结构体，必须走 aiui/protocol.h 的显式字节编码。
 * 这里"定长"指的是语义上的字段宽度固定，不是"内存布局一致"。
 */

/* 所有 id 都是 16 位无符号数。0xFFFF 保留表示"无效/找不到"。 */
typedef uint16_t aiui_id;

#define AIUI_ID_NONE ((aiui_id)0xFFFFu)

/* 状态值的三种类型。LVGL 没有 bool subject，适配层会把 bool 映射成 0/1。 */
typedef enum {
    AIUI_VAL_INT  = 0,
    AIUI_VAL_BOOL = 1,
    AIUI_VAL_STR  = 2
} aiui_val_type;

/*
 * M -> V：一个 subject 的当前值。
 *
 * 为什么用 union：一条消息只承载一种类型，union 省内存也让协议编码简单。
 * 字符串是"按值"拷贝的（固定 AIUI_STR_LEN 字节），所以这条消息的生命周期
 * 与调用方无关，队列里存着也安全。
 *
 * type 字段是冗余的（schema 里其实知道类型），但保留它有两个好处：
 *   - 接收端可以校验（schema 和消息不一致说明版本错位）
 *   - 调试时单看一条消息就能解释自己
 */
typedef struct {
    aiui_id       id;
    aiui_val_type type;
    union {
        int32_t i;
        bool    b;
        char    s[AIUI_STR_LEN];
    } v;
} aiui_state;

/*
 * V -> M：用户意图（按键、编码器、点击）。
 *
 * 语义上是"必须送达、必须保序"的：丢一条命令就是丢一次用户操作。
 * arg 的含义由 contract.json 里该命令的声明决定（当前例子只用了 0 和
 * SET_VOLUME 的数值）。
 */
typedef struct {
    aiui_id id;
    int32_t arg;
} aiui_cmd;

/*
 * V -> M：需要业务判断的输入事实（例如滑条值变了、页面加载完成）。
 *
 * 和 cmd 的区别是"意图 vs 事实"：
 *   cmd   = 用户明确要求做某事（PUSH / BACK）
 *   event = 发生了某事，要不要处理由 M 决定（VALUE_CHANGED / SCREEN_READY）
 * 结构一样，分开是为了让规则代码读起来更清楚，也方便将来给 event 加时间戳。
 */
typedef struct {
    aiui_id id;
    int32_t arg;
} aiui_event;

AIUI_EXTERN_C_END

#endif /* AIUI_TYPES_H */
