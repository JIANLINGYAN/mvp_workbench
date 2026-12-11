#ifndef AIUI_LVGL_VIEW_H
#define AIUI_LVGL_VIEW_H

#include "aiui/bus.h"
#include "aiui/types.h"
#include "lvgl.h"

/*
 * 可选的 LVGL 适配层。
 *
 * 它负责三件事：
 *   1. 给每个契约字段建一个 lv_subject_t；
 *   2. 按"绑定表"把 subject 接到控件属性上（以及把控件事件接回命令）；
 *   3. 提供 pump：把总线里的状态灌进 subject，然后跑 lv_timer_handler。
 *
 * 它不负责"页面长什么样"：
 *   页面由应用自己创建，并用 aiui_view_add("名字", obj) 注册。
 *   所以页面整体重写（甚至由 AI 生成）不会影响 M，也不需要改这个适配层。
 *
 * 生命周期：
 *   aiui_view_create() 里给每个 subject 建 lv_subject；绑定用
 *   lv_subject_add_observer_obj()，控件被删除时观察者会自动解绑，
 *   不会留下野指针。这也是为什么页面可以频繁销毁/重建。
 */

/* 绑定类型。选择哪一种，取决于"这个控件属性怎么随 subject 变化"。 */
typedef enum {
    AIUI_BIND_TEXT = 0,       /* 字符串 subject -> 标签文本（忽略 fmt） */
    AIUI_BIND_TEXT_INT,       /* 整数 subject + fmt -> 标签文本，如 "VOL %d" */
    AIUI_BIND_SLIDER,         /* 双向：滑条 <-> 整数 subject */
    AIUI_BIND_ARC,            /* 弧值 <- 整数 subject */
    AIUI_BIND_BAR,            /* 进度条 <- 整数 subject（9.3 没有 bind_value，用观察者实现） */
    AIUI_BIND_HIDDEN_IF_ZERO, /* 整数 subject 为 0 时隐藏控件 */
    AIUI_BIND_TEXT_MAP,       /* 整数 subject -> values[value]，如 0/1 -> km/h/mph */
    AIUI_BIND_CLICK_CMD,      /* 点击 -> 发一条命令 */
    AIUI_BIND_VALUE_EVENT     /* 值变化 -> 发一条事件（带当前值） */
} aiui_bind_kind;

/* 一行绑定。id 的含义由 kind 决定：
 *   TEXT/TEXT_INT/SLIDER/ARC/BAR/HIDDEN_IF_ZERO/TEXT_MAP -> subject id
 *   CLICK_CMD                                            -> command id
 *   VALUE_EVENT                                          -> event id
 */
typedef struct {
    const char     *screen;  /* 逻辑屏幕名，"" = 当前屏幕 */
    const char     *widget;  /* 页面注册时用的名字 */
    aiui_bind_kind  kind;
    aiui_id         id;      /* subject / cmd / event，取决于 kind */
    const char     *fmt;     /* TEXT_INT 的 printf 格式 */
    const char *const *values; /* TEXT_MAP 的映射表 */
    int             n_values;
} aiui_bind;

typedef struct aiui_view aiui_view;

/* 一个屏幕 = 一个名字 + 一个 build 回调。
 * build 里用 aiui_view_root() 拿到根对象，创建控件后 aiui_view_add() 注册。 */
typedef struct {
    const char *name;
    void (*build)(aiui_view *v);
} aiui_screen_def;

typedef struct {
    int                  width;
    int                  height;
    const aiui_screen_def *screens;
    int                  n_screens;
    const aiui_bind     *binds;
    int                  n_binds;
    aiui_id              screen_subject; /* 整数 subject：0..n_screens-1 表示当前屏 */

    /* NULL  = 自建一个 headless display（哑 flush，用于 CI/出图）
     * 其它  = 使用调用方给的 display（SDL 窗口、fbdev、RGB 屏……） */
    lv_display_t        *display;
} aiui_view_cfg;

aiui_view *aiui_view_create(const aiui_view_cfg *cfg);
void       aiui_view_destroy(aiui_view *v);

/* 页面构建辅助，在 aiui_screen_def::build 里调用。 */
lv_obj_t *aiui_view_root(aiui_view *v);
void      aiui_view_add(aiui_view *v, const char *name, lv_obj_t *obj);

/* 泵：总线状态 -> lv subject -> 控件，然后跑一次 lv_timer_handler。
 * 必须在 UI 线程里调用（LVGL 不是线程安全的）。 */
void aiui_view_pump(aiui_view *v);

/* 直接切屏（正常路径是改 screen subject，由观察者切）。 */
void aiui_view_set_screen(aiui_view *v, int index);

/* 页面自己负责格式化时的逃生口，例如 1246 -> "124.6 km"。
 * 回调在 subject 变化时执行；这类逻辑属于 V，不要放进 M。 */
typedef void (*aiui_format_cb)(lv_obj_t *obj, int32_t value, void *user);
void aiui_view_bind_int_format(aiui_view *v, const char *widget, aiui_id subject,
                               aiui_format_cb cb, void *user);

/* 给测试 / headless 后端用的自省接口。 */
const char *aiui_view_text(aiui_view *v, const char *widget);
int32_t     aiui_view_value(aiui_view *v, const char *widget);
void        aiui_view_tap(aiui_view *v, const char *widget);
void        aiui_view_set_value(aiui_view *v, const char *widget, int32_t value);
lv_obj_t   *aiui_view_obj(aiui_view *v, const char *widget);
lv_obj_t   *aiui_view_active_screen(aiui_view *v);
lv_display_t *aiui_view_display(aiui_view *v);

#endif /* AIUI_LVGL_VIEW_H */
