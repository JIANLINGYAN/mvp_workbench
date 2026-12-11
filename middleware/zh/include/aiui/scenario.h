#ifndef AIUI_SCENARIO_H
#define AIUI_SCENARIO_H

#include "aiui/backend.h"
#include "aiui/config.h"
#include "aiui/types.h"

#include <stddef.h>

AIUI_EXTERN_C_BEGIN

/*
 * 一份 JSONL 剧本，同时驱动 M 和 V 两侧。
 *
 * 核心思想：每个 runner 只处理"写给自己"的行，其它行直接跳过。
 * 于是同一个文件既是 M 的测试，也是 V 的测试，还能作为两端的"共同真相"。
 *
 * 行的种类：
 *
 *   M 侧（只跑业务，不链接 LVGL）：
 *     {"dir":"cmd","cmd":"PUSH"}                     输入一条命令
 *     {"dir":"event","event":"TICK","arg":16}        输入一条事件
 *     {"dir":"expect_state","subj":"speed","v":42}   断言 M 发布的状态
 *
 *   V 侧（只跑页面，喂录制流）：
 *     {"dir":"m2v","subj":"speed","v":42}            注入一条状态
 *     {"dir":"tap","widget":"btn_ok"}                模拟点击
 *     {"dir":"set","widget":"sld_vol","v":9}         模拟拖动
 *     {"dir":"expect_widget","widget":"lbl_speed","text":"42"}
 *     {"dir":"expect_event","event":"VALUE_CHANGED"} 断言 V 发出了什么事实
 *
 * 为什么核心 runner 只吃"内存 buffer"：
 *   裸机上没有 FILE*、没有 malloc、没有 printf。把解析和 IO 拆开之后，
 *   同一份 runner 既能在 PC 上跑，也能在目标板上跑。
 *   读文件/打印报告这些事放在可选的 src/scenario_stdio.c 里。
 */

/* 报告输出口。out 为 NULL 时静默；host 版提供 aiui_report_stdout。 */
typedef struct {
    void (*out)(void *ctx, const char *text);
    void *ctx;
} aiui_report;

/* M 侧需要应用提供的两个钩子。
 * init：复位模型并发布初值；tick：抽干命令/事件、跑规则、发布新状态。 */
typedef struct {
    void (*init)(void);
    void (*tick)(void);
} aiui_app_hooks;

/* 返回值 = 失败的检查条数（0 表示全过）。
 * 失败原因会通过 aiui_port_log 或 report 输出。 */
int aiui_run_m_buffer(const char *jsonl, size_t len,
                      const aiui_app_hooks *hooks, const aiui_report *rep);
int aiui_run_v_buffer(const char *jsonl, size_t len,
                      const aiui_backend *be, const aiui_report *rep);

#if AIUI_WITH_STDIO
/* 便捷包装：把文件读进内存，再调用上面的 buffer 版。 */
int aiui_run_m_file(const char *path, const aiui_app_hooks *hooks, const aiui_report *rep);
int aiui_run_v_file(const char *path, const aiui_backend *be, const aiui_report *rep);
/* 把报告写到 stdout（JSON 一行）。 */
void aiui_report_stdout(void *ctx, const char *text);
#endif

AIUI_EXTERN_C_END

#endif /* AIUI_SCENARIO_H */
