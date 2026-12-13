#ifndef SIM_APP_H
#define SIM_APP_H

#include <stddef.h>
#include <stdint.h>

#include "lvgl.h"

/* 每个 example 提供一份 sim_app.c 实现这个接口。
 * middleware/tooling/engine/host/sim_main.c 是通用的：窗口、按键、管道协议、截图，
 * 完全不知道页面和业务长什么样。 */
typedef struct {
    const char *title;
    int         width;
    int         height;

    /* 方向键/确认/返回映射到哪个命令名；不需要就留 NULL。 */
    const char *cmd_up;
    const char *cmd_down;
    const char *cmd_push;
    const char *cmd_back;

    void (*init)(lv_display_t *disp);
    void (*tick)(void);

    /* 上位机控制面板用的钩子。返回 0 成功，-1 表示名字未知。 */
    int (*post_cmd)(const char *name, int32_t arg);
    int (*post_event)(const char *name, int32_t arg);
    int (*tap)(const char *widget);
    int (*set_widget)(const char *widget, int32_t value);

    /* "k=v k=v" 一行状态，供 STATE? 使用。 */
    int (*state)(char *buf, size_t cap);

    /* "a,b,c" 当前屏可操作的控件名，供 WIDGETS? / 上位机下拉框使用。 */
    int (*widgets)(char *buf, size_t cap);

    /* Optional v2 hooks for the AI tooling.  NULL means "not available". */
    int (*tree)(char *buf, size_t cap);          /* JSON widget tree (TREE?) */
    int (*perf)(char *buf, size_t cap);          /* JSON memory/counters (PERF?) */
    int (*screen)(void);                         /* current screen index (SCREEN?) */
    int (*screen_index)(const char *name);       /* logical screen name -> index */
    int (*set_screen)(int index);                /* force a screen (SCREEN <idx>) */
    int (*set_state)(const char *subject, const char *value); /* STATE <subj>=<v> */
} sim_app_t;

const sim_app_t *sim_app(void);

#endif /* SIM_APP_H */
