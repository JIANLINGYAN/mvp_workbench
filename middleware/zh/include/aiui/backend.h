#ifndef AIUI_BACKEND_H
#define AIUI_BACKEND_H

#include "aiui/types.h"

/*
 * V 侧对测试暴露的最小接口。
 *
 * 为什么需要它：测试要在"不知道页面内部结构"的前提下驱动和检查 V。
 * 于是定义这 7 个动作：初始化、泵一帧、读控件文本、读控件数值、模拟点击、
 * 模拟拖动。真正的 LVGL 实现和"假 UI"都实现同一组函数，测试代码只认它。
 *
 * 注意：widget 名字只存在于 V 侧。契约里没有 widget id，所以页面整体重写
 * （甚至由 AI 重新生成）时，M 和测试脚本都不需要改。
 */
typedef struct aiui_backend {
    const char *name;
    void        (*init)(void);
    void        (*pump)(void);                        /* 状态 -> 控件，然后跑 lv_timer_handler */
    const char *(*text)(const char *widget);          /* 读标签文本；不存在返回 "" */
    int32_t     (*value)(const char *widget);         /* 读滑条/弧/进度条数值 */
    void        (*tap)(const char *widget);           /* 模拟一次点击 */
    void        (*set_value)(const char *widget, int32_t v); /* 模拟一次拖动 */
} aiui_backend;

#endif /* AIUI_BACKEND_H */
