#ifndef AIUI_LVGL_VIEW_H
#define AIUI_LVGL_VIEW_H

#include "aiui/bus.h"
#include "aiui/types.h"
#include "lvgl.h"

/*
 * 可选的 LVGL 适配层（v2 中文阅读版）—— 同一时刻只存在当前屏。
 *
 * 它负责三件事：
 *   1. 给"被绑定到控件"的 subject 惰性创建 lv_subject_t；
 *   2. 按绑定表把 subject 接到控件属性上，把控件事件接回命令；
 *   3. pump：把总线里的变更灌进 subject，然后跑 lv_timer_handler。
 *
 * RAM 约定：
 *   - 只保留 1 个屏幕对象；屏幕表（aiui_screen_def）放在 flash；
 *   - 控件名只存指针，必须是静态字符串（字面量）；
 *   - 字符串 subject 默认 pointer 模式（零拷贝），storage="ram" 的才分配缓冲。
 *
 * 它不负责"页面长什么样"：页面自己创建控件并 aiui_view_add 注册名字。
 * 所以页面整体重写（甚至由 AI 生成）不会影响 M。
 */

typedef enum {
    AIUI_BIND_TEXT = 0,     /* string subject -> label text (fmt ignored) */
    AIUI_BIND_TEXT_INT,     /* int subject + fmt -> label text */
    AIUI_BIND_SLIDER,       /* two-way: slider <-> int subject */
    AIUI_BIND_ARC,          /* arc value <- int subject */
    AIUI_BIND_BAR,          /* bar value <- int subject */
    AIUI_BIND_HIDDEN_IF_ZERO, /* int subject -> hidden when zero */
    AIUI_BIND_TEXT_MAP,     /* int subject -> values[value] (units/gear/...) */
    AIUI_BIND_CLICK_CMD,    /* click -> post cmd id */
    AIUI_BIND_VALUE_EVENT   /* value changed -> post event id with value */
} aiui_bind_kind;

typedef struct {
    const char     *screen;  /* logical screen name, "" = current screen */
    const char     *widget;  /* name registered by the page */
    aiui_bind_kind  kind;
    aiui_id         id;      /* subject / cmd / event, depending on kind */
    const char     *fmt;     /* printf format for TEXT_INT / TEXT */
    const char *const *values; /* TEXT_MAP table */
    int             n_values;
} aiui_bind;

typedef struct aiui_view aiui_view;

typedef struct {
    const char *name;
    void (*build)(aiui_view *v); /* create widgets under aiui_view_root(v) */
} aiui_screen_def;

typedef struct {
    int                  width;
    int                  height;
    const aiui_screen_def *screens;
    int                  n_screens;
    const aiui_bind     *binds;
    int                  n_binds;
    aiui_id              screen_subject; /* int subject: 0..n_screens-1 */

    /* NULL  = create a headless display with a dummy flush (CI, frame capture)
     * other = use the caller's display (SDL window, fbdev, RGB panel...) */
    lv_display_t        *display;
} aiui_view_cfg;

aiui_view *aiui_view_create(const aiui_view_cfg *cfg);
void       aiui_view_destroy(aiui_view *v);

/* Page-building helpers, called from aiui_screen_def::build. */
lv_obj_t *aiui_view_root(aiui_view *v);
void      aiui_view_add(aiui_view *v, const char *name, lv_obj_t *obj);

/* Pump: bus state -> lv subjects -> widgets, then lv_timer_handler(). */
void aiui_view_pump(aiui_view *v);

/* Switch screens directly (the screen subject does this through a binding). */
void aiui_view_set_screen(aiui_view *v, int index);

/* Escape hatch for page-owned formatting (e.g. 124 -> "12.4 km").
 * The callback runs whenever the subject changes; keep it in V. */
typedef void (*aiui_format_cb)(lv_obj_t *obj, int32_t value, void *user);
/* 声明一个"页面自己格式化"的绑定。
 * screen 必须给（延迟绑定：屏幕懒加载，调用时控件可能还不存在）。
 * 声明保存在视图里，等对应屏幕建好后再真正挂到控件上。 */
void aiui_view_bind_int_format(aiui_view *v, const char *screen, const char *widget,
                               aiui_id subject, aiui_format_cb cb, void *user);

/* Introspection for tests / the headless backend. */
const char *aiui_view_text(aiui_view *v, const char *widget);
int32_t     aiui_view_value(aiui_view *v, const char *widget);
void        aiui_view_tap(aiui_view *v, const char *widget);
void        aiui_view_set_value(aiui_view *v, const char *widget, int32_t value);
lv_obj_t   *aiui_view_obj(aiui_view *v, const char *widget);
lv_obj_t   *aiui_view_active_screen(aiui_view *v);
lv_display_t *aiui_view_display(aiui_view *v);

#endif /* AIUI_LVGL_VIEW_H */
