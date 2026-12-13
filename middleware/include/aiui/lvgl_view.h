#ifndef AIUI_LVGL_VIEW_H
#define AIUI_LVGL_VIEW_H

#include "aiui/bus.h"
#include "aiui/types.h"
#include "lvgl.h"

#include <stddef.h>

/* Optional LVGL adapter. It owns:
 *   - one lv_subject_t per contract subject
 *   - a declarative binding table (subject <-> widget property / event)
 *   - the pump that drains bus state into subjects and runs lv_timer_handler
 *
 * It does NOT own the page: the application builds screens and registers
 * widgets by name via aiui_view_add(). Rewriting the page never touches M. */

typedef enum {
    AIUI_BIND_TEXT = 0,     /* string subject -> label text (fmt ignored) */
    AIUI_BIND_TEXT_INT,     /* int subject + fmt -> label text */
    AIUI_BIND_SLIDER,       /* two-way: slider <-> int subject */
    AIUI_BIND_ARC,          /* arc value <- int subject */
    AIUI_BIND_BAR,          /* bar value <- int subject */
    AIUI_BIND_HIDDEN_IF_ZERO, /* int subject -> hidden when zero */
    AIUI_BIND_TEXT_MAP,     /* int subject -> values[value] (units/gear/...) */
    AIUI_BIND_CHECKED,      /* two-way: switch/checkbox <-> bool/int subject */
    AIUI_BIND_DROPDOWN,     /* two-way: dropdown/roller <-> int subject */
    AIUI_BIND_HIDDEN_IF_TRUE,   /* int/bool subject -> hidden when truthy */
    AIUI_BIND_DISABLED_IF_TRUE, /* int/bool subject -> disabled when truthy */
    AIUI_BIND_CLICK_CMD,    /* click -> post cmd id */
    AIUI_BIND_CLICK_EVENT,  /* click -> post event id */
    AIUI_BIND_VALUE_EVENT,  /* value changed -> post event id with value */
    AIUI_BIND_VALUE_CMD     /* value changed -> post cmd id with value */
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
    /* Optional event posted with the new index after a screen is loaded.
     * Use AIUI_ID_NONE to disable. Generated sims pass AIUI_EV_SCREEN_READY. */
    aiui_id              screen_ready_event;

    /* NULL  = create a headless display with a dummy flush (CI, frame capture)
     * other = use the caller's display (SDL window, fbdev, RGB panel...) */
    lv_display_t        *display;

    /* Optional review viewport: when set, screen roots are children of this
     * container instead of display screens.  Used by the split-window review
     * app (device on the left, IO panel on the right). */
    lv_obj_t            *viewport;
} aiui_view_cfg;

aiui_view *aiui_view_create(const aiui_view_cfg *cfg);
aiui_view *aiui_view_create_in(const aiui_view_cfg *cfg, lv_obj_t *viewport);
void       aiui_view_set_viewport(aiui_view *v, lv_obj_t *viewport);
lv_obj_t  *aiui_view_viewport(aiui_view *v);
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

/* Introspection for TREE?/WIDGETS? and click-to-tap in the PC panel. */
int          aiui_view_widget_count(aiui_view *v);
const char  *aiui_view_widget_name(aiui_view *v, int index);
lv_obj_t    *aiui_view_widget_obj(aiui_view *v, int index);
const char  *aiui_view_name_of(aiui_view *v, lv_obj_t *obj);
int          aiui_view_hit_test(aiui_view *v, int x, int y, char *name, size_t cap);
int          aiui_view_screen_index(aiui_view *v);

/* Current bound subject value (only subjects referenced by a binding exist). */
bool         aiui_view_state(aiui_view *v, aiui_id id, aiui_state *out);

#endif /* AIUI_LVGL_VIEW_H */
