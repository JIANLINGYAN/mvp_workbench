/* Optional LVGL adapter (v2: one screen alive at a time).
 *
 * Contract in, widgets out. The page owns its widgets and registers them by
 * name; the binding table maps a subject to a widget property (or a widget
 * event to a command). Nothing here knows about the application.
 *
 * RAM model:
 *   - at most one screen object exists; switching builds the new one and then
 *     deletes the old one;
 *   - a lv_subject_t is created only for a subject that a binding actually
 *     references, and only once (subjects survive screen changes);
 *   - widget names are stored as pointers; they must be string literals or
 *     otherwise static (the page's bind table already references literals);
 *   - string subjects with str_ram==0 use a pointer subject (zero copy);
 *     only str_ram==1 subjects get two AIUI_STR_LEN buffers.
 */
#include "aiui/lvgl_view.h"

#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui_util.h"

typedef struct {
    const char *name;   /* borrowed; must outlive the screen */
    lv_obj_t   *obj;
} widget_slot;

typedef struct {
    aiui_id      id;
    lv_subject_t *subj;
} subject_slot;

typedef struct {
    const char    *screen;
    const char    *widget;
    aiui_id        subject;
    aiui_format_cb cb;
    void          *user;
} fmt_req;

struct aiui_view {
    lv_display_t   *disp;
    uint8_t        *draw_buf;

    const aiui_screen_def *defs;
    int             n_screens;
    lv_obj_t       *root;          /* 当前屏；NULL = 还没建 */

    const aiui_bind *binds;
    int             n_binds;

    widget_slot     widgets[AIUI_MAX_WIDGETS_PER_SCREEN];
    int             n_widgets;

    subject_slot    subjects[AIUI_MAX_BOUND_SUBJECTS];
    int             n_subjects;

    char          (*ram_buf)[AIUI_STR_LEN];
    char          (*ram_prev)[AIUI_STR_LEN];
    int             n_ram_strings;

    fmt_req         fmts[AIUI_MAX_FMT_BINDINGS];
    int             n_fmts;

    aiui_id         screen_subject;
    aiui_id         screen_ready_event;
    lv_obj_t       *viewport;
    int             width;
    int             height;
    int             cur_screen;
    uint32_t        last_tick;
    bool            owns_display;
};

/* One display per process: the LVGL callbacks below need the view, and a
 * device has a single UI. Documented in README.md. */
static aiui_view *g_view;

static bool build_screen(aiui_view *v, int idx);
static void apply_binds(aiui_view *v, const char *screen_name);
static void apply_fmt_bindings(aiui_view *v, const char *screen_name);

static void *zalloc(size_t n)
{
    void *p = aiui_port_alloc(n);
    if (p) aiui_mem_zero(p, n);
    return p;
}

static void flush_cb(lv_display_t *d, const lv_area_t *area, uint8_t *px)
{
    (void)area;
    (void)px;
    lv_display_flush_ready(d);
}

static lv_obj_t *find_obj(aiui_view *v, const char *name)
{
    for (int i = 0; i < v->n_widgets; i++) {
        if (aiui_str_cmp(v->widgets[i].name, name) == 0) return v->widgets[i].obj;
    }
    return NULL;
}

/* ------------------------------------------------------------- callbacks */

static void on_click_cmd(lv_event_t *e)
{
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    aiui_post_cmd(id, 0);
}

static void on_click_event(lv_event_t *e)
{
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    aiui_post_event(id, 0);
}

static void on_value_cmd(lv_event_t *e)
{
    aiui_view *v = g_view;
    if (!v || v->root == NULL) return;
    lv_obj_t *obj = lv_event_get_target(e);
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    int32_t value = 0;
    if (lv_obj_check_type(obj, &lv_slider_class)) value = lv_slider_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_arc_class)) value = lv_arc_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_bar_class)) value = lv_bar_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_switch_class) ||
             lv_obj_check_type(obj, &lv_checkbox_class)) {
        value = lv_obj_has_state(obj, LV_STATE_CHECKED) ? 1 : 0;
    } else if (lv_obj_check_type(obj, &lv_dropdown_class)) {
        value = lv_dropdown_get_selected(obj);
    } else if (lv_obj_check_type(obj, &lv_roller_class)) {
        value = lv_roller_get_selected(obj);
    }
    aiui_post_cmd(id, value);
}

static void on_value_event(lv_event_t *e)
{
    aiui_view *v = g_view;
    if (!v || v->root == NULL) return;
    lv_obj_t *obj = lv_event_get_target(e);
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    int32_t value = 0;
    if (lv_obj_check_type(obj, &lv_slider_class)) value = lv_slider_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_arc_class)) value = lv_arc_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_bar_class)) value = lv_bar_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_switch_class) ||
             lv_obj_check_type(obj, &lv_checkbox_class)) {
        value = lv_obj_has_state(obj, LV_STATE_CHECKED) ? 1 : 0;
    } else if (lv_obj_check_type(obj, &lv_dropdown_class)) {
        value = lv_dropdown_get_selected(obj);
    } else if (lv_obj_check_type(obj, &lv_roller_class)) {
        value = lv_roller_get_selected(obj);
    }
    aiui_post_event(id, value);
}

/* LVGL 9.3 has no lv_bar_bind_value(); a one-line observer is equivalent. */
static void on_bar_value(lv_observer_t *obs, lv_subject_t *subject)
{
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (obj) lv_bar_set_value(obj, lv_subject_get_int(subject), LV_ANIM_OFF);
}

static void on_text_map(lv_observer_t *obs, lv_subject_t *subject)
{
    const aiui_bind *b = lv_observer_get_user_data(obs);
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    int32_t v = lv_subject_get_int(subject);
    if (!obj || !b) return;
    if (v >= 0 && v < b->n_values) lv_label_set_text(obj, b->values[v]);
}

static void on_int_format(lv_observer_t *obs, lv_subject_t *subject)
{
    fmt_req *e = lv_observer_get_user_data(obs);
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (e && e->cb) e->cb(obj, lv_subject_get_int(subject), e->user);
}

static void on_hidden_if_zero(lv_observer_t *obs, lv_subject_t *subject)
{
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (!obj) return;
    if (lv_subject_get_int(subject)) lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
}

static void on_hidden_if_true(lv_observer_t *obs, lv_subject_t *subject)
{
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (!obj) return;
    if (lv_subject_get_int(subject)) lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
}

static void on_disabled_if_true(lv_observer_t *obs, lv_subject_t *subject)
{
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (!obj) return;
    if (lv_subject_get_int(subject)) lv_obj_add_state(obj, LV_STATE_DISABLED);
    else lv_obj_remove_state(obj, LV_STATE_DISABLED);
}

static void on_screen_changed(lv_observer_t *obs, lv_subject_t *subject)
{
    aiui_view *v = lv_observer_get_user_data(obs);
    if (!v) return;
    int idx = lv_subject_get_int(subject);
    if (idx < 0) idx = 0;
    if (idx >= v->n_screens) idx = v->n_screens - 1;

    if (v->root && idx == v->cur_screen) return;

    lv_obj_t *old = v->root;
    v->root = NULL;
    if (!build_screen(v, idx)) return;
    v->cur_screen = idx;
    /* 先加载新屏，再删旧屏：LVGL 不能没有活动屏幕。 */
    if (old) lv_obj_delete(old);
}

/* 建一屏：创建根对象 -> 页面 build -> 应用这一屏的绑定 -> 加载。 */
static bool build_screen(aiui_view *v, int idx)
{
    v->n_widgets = 0;
    v->root = lv_obj_create(v->viewport);
    if (!v->root) return false;
    lv_obj_remove_flag(v->root, LV_OBJ_FLAG_SCROLLABLE);
    /* Absolute positions in the prototype are relative to the screen edge.
     * The default object padding would shift every child by ~22 px when the
     * screen root is parented into a review viewport. */
    lv_obj_set_style_pad_all(v->root, 0, 0);
    lv_obj_set_style_border_width(v->root, 0, 0);
    if (v->viewport) {
        lv_obj_set_pos(v->root, 0, 0);
        lv_obj_set_size(v->root, v->width, v->height);
    }
    /* The data-driven loader (ui_data.c) has no closure: its build callback
     * reads the target screen index via aiui_view_screen_index(), so publish
     * it before invoking build.  Screen switching code below still sets it. */
    v->cur_screen = idx;
    if (v->defs[idx].build) v->defs[idx].build(v);
    apply_binds(v, v->defs[idx].name);
    apply_fmt_bindings(v, v->defs[idx].name);
    if (!v->viewport) lv_screen_load(v->root);
    if (v->screen_ready_event != AIUI_ID_NONE) {
        aiui_post_event(v->screen_ready_event, idx);
    }
    return true;
}

/* --------------------------------------------------------------- subjects */

/*
 * 按需创建 subject：只有被绑定表引用到的字段才会分配 lv_subject_t。
 * 同一个 id 只建一次，之后跨屏幕复用（切屏不丢状态）。
 */
static lv_subject_t *get_subject(aiui_view *v, aiui_id id)
{
    const aiui_schema_t *s = aiui_schema();
    if (id >= s->n_subjects) return NULL;

    for (int i = 0; i < v->n_subjects; i++) {
        if (v->subjects[i].id == id) return v->subjects[i].subj;
    }
    if (v->n_subjects >= AIUI_MAX_BOUND_SUBJECTS) {
        aiui_port_log("aiui: too many bound subjects\n");
        return NULL;
    }

    const aiui_subject_desc *d = &s->subjects[id];
    lv_subject_t *subj = aiui_port_alloc(sizeof(*subj));
    if (!subj) return NULL;

    if (d->type == AIUI_VAL_STR) {
        if (d->str_ram) {
            if (v->n_ram_strings >= AIUI_MAX_RAM_STRINGS) {
                aiui_port_free(subj);
                aiui_port_log("aiui: too many RAM string subjects\n");
                return NULL;
            }
            if (!v->ram_buf) {
                v->ram_buf = zalloc((size_t)AIUI_MAX_RAM_STRINGS * AIUI_STR_LEN);
                v->ram_prev = zalloc((size_t)AIUI_MAX_RAM_STRINGS * AIUI_STR_LEN);
                if (!v->ram_buf || !v->ram_prev) {
                    aiui_port_free(v->ram_buf);
                    aiui_port_free(v->ram_prev);
                    v->ram_buf = v->ram_prev = NULL;
                    aiui_port_free(subj);
                    return NULL;
                }
            }
            int slot = v->n_ram_strings++;
            lv_subject_init_string(subj, v->ram_buf[slot], v->ram_prev[slot],
                                   AIUI_STR_LEN, d->init_s ? d->init_s : "");
        } else {
            /* flash/静态字符串：零拷贝，指针必须稳定 */
            lv_subject_init_pointer(subj, (void *)(d->init_s ? d->init_s : ""));
        }
    } else {
        lv_subject_init_int(subj, d->init_i);
    }

    v->subjects[v->n_subjects].id = id;
    v->subjects[v->n_subjects].subj = subj;
    v->n_subjects++;
    return subj;
}

static lv_subject_t *find_subject(aiui_view *v, aiui_id id)
{
    for (int i = 0; i < v->n_subjects; i++) {
        if (v->subjects[i].id == id) return v->subjects[i].subj;
    }
    return NULL;
}

/* --------------------------------------------------------------- bindings */

static void apply_binds(aiui_view *v, const char *screen_name)
{
    for (int i = 0; i < v->n_binds; i++) {
        const aiui_bind *b = &v->binds[i];
        if (b->screen && b->screen[0] &&
            aiui_str_cmp(b->screen, screen_name) != 0) {
            continue;
        }
        lv_obj_t *obj = find_obj(v, b->widget);
        if (!obj) {
            aiui_port_log("aiui: bind target not found\n");
            continue;
        }

        switch (b->kind) {
        case AIUI_BIND_TEXT:
        case AIUI_BIND_TEXT_INT:
        case AIUI_BIND_TEXT_MAP:
        case AIUI_BIND_SLIDER:
        case AIUI_BIND_ARC:
        case AIUI_BIND_BAR:
        case AIUI_BIND_HIDDEN_IF_ZERO:
        case AIUI_BIND_HIDDEN_IF_TRUE:
        case AIUI_BIND_DISABLED_IF_TRUE:
        case AIUI_BIND_CHECKED:
        case AIUI_BIND_DROPDOWN: {
            lv_subject_t *subj = get_subject(v, b->id);
            if (!subj) continue;
            switch (b->kind) {
            case AIUI_BIND_TEXT:      lv_label_bind_text(obj, subj, b->fmt); break;
            case AIUI_BIND_TEXT_INT:  lv_label_bind_text(obj, subj, b->fmt ? b->fmt : "%d"); break;
            case AIUI_BIND_TEXT_MAP:
                lv_subject_add_observer_obj(subj, on_text_map, obj, (void *)b);
                break;
            case AIUI_BIND_SLIDER:     lv_slider_bind_value(obj, subj); break;
            case AIUI_BIND_ARC:        lv_arc_bind_value(obj, subj); break;
            case AIUI_BIND_BAR:
                lv_subject_add_observer_obj(subj, on_bar_value, obj, NULL);
                break;
            case AIUI_BIND_HIDDEN_IF_ZERO:
                lv_subject_add_observer_obj(subj, on_hidden_if_zero, obj, NULL);
                break;
            case AIUI_BIND_HIDDEN_IF_TRUE:
                lv_subject_add_observer_obj(subj, on_hidden_if_true, obj, NULL);
                break;
            case AIUI_BIND_DISABLED_IF_TRUE:
                lv_subject_add_observer_obj(subj, on_disabled_if_true, obj, NULL);
                break;
            case AIUI_BIND_CHECKED:
                lv_obj_bind_checked(obj, subj);
                break;
            case AIUI_BIND_DROPDOWN:
                if (lv_obj_check_type(obj, &lv_dropdown_class)) lv_dropdown_bind_value(obj, subj);
                else if (lv_obj_check_type(obj, &lv_roller_class)) lv_roller_bind_value(obj, subj);
                break;
            default: break;
            }
            break;
        }
        case AIUI_BIND_CLICK_CMD:
            lv_obj_add_event_cb(obj, on_click_cmd, LV_EVENT_CLICKED,
                                (void *)(uintptr_t)b->id);
            break;
        case AIUI_BIND_CLICK_EVENT:
            lv_obj_add_event_cb(obj, on_click_event, LV_EVENT_CLICKED,
                                (void *)(uintptr_t)b->id);
            break;
        case AIUI_BIND_VALUE_EVENT:
            lv_obj_add_event_cb(obj, on_value_event, LV_EVENT_VALUE_CHANGED,
                                (void *)(uintptr_t)b->id);
            break;
        case AIUI_BIND_VALUE_CMD:
            lv_obj_add_event_cb(obj, on_value_cmd, LV_EVENT_VALUE_CHANGED,
                                (void *)(uintptr_t)b->id);
            break;
        }
    }
}

/* ----------------------------------------------------------------- create */

aiui_view *aiui_view_create(const aiui_view_cfg *cfg)
{
    if (!cfg || cfg->n_screens <= 0) return NULL;

    aiui_view *v = zalloc(sizeof(*v));
    if (!v) return NULL;
    v->defs = cfg->screens;
    v->n_screens = cfg->n_screens;
    v->binds = cfg->binds;
    v->n_binds = cfg->n_binds;
    v->screen_subject = cfg->screen_subject;
    v->screen_ready_event = cfg->screen_ready_event;
    v->viewport = cfg->viewport;
    v->width = cfg->width;
    v->height = cfg->height;
    v->cur_screen = -1;
    v->last_tick = aiui_port_tick_ms();
    g_view = v;

    if (cfg->display) {
        v->disp = cfg->display;
        v->owns_display = false;
    } else {
        lv_init();
        v->disp = lv_display_create(cfg->width, cfg->height);
        size_t bytes = (size_t)cfg->width * (size_t)cfg->height * 4u;
        v->draw_buf = aiui_port_alloc(bytes);
        if (!v->draw_buf) {
            aiui_view_destroy(v);
            return NULL;
        }
        lv_display_set_buffers(v->disp, v->draw_buf, NULL, (uint32_t)bytes,
                               LV_DISPLAY_RENDER_MODE_PARTIAL);
        lv_display_set_flush_cb(v->disp, flush_cb);
        v->owns_display = true;
    }

    lv_subject_t *screen_subj = get_subject(v, v->screen_subject);
    if (screen_subj) {
        lv_subject_add_observer(screen_subj, on_screen_changed, v);
    }
    aiui_view_set_screen(v, 0);
    return v;
}

aiui_view *aiui_view_create_in(const aiui_view_cfg *cfg, lv_obj_t *viewport)
{
    if (!cfg) return NULL;
    aiui_view_cfg copy = *cfg;
    copy.viewport = viewport;
    return aiui_view_create(&copy);
}

void aiui_view_set_viewport(aiui_view *v, lv_obj_t *viewport)
{
    if (!v) return;
    v->viewport = viewport;
}

lv_obj_t *aiui_view_viewport(aiui_view *v) { return v ? v->viewport : NULL; }

void aiui_view_destroy(aiui_view *v)
{
    if (!v) return;
    if (g_view == v) g_view = NULL;
    /* Delete the display first: it deletes screens/widgets, whose observer
     * teardown still touches the subjects.  Freeing subjects earlier is a UAF. */
    if (v->owns_display && v->disp) lv_display_delete(v->disp);
    for (int i = 0; i < v->n_subjects; i++) aiui_port_free(v->subjects[i].subj);
    aiui_port_free(v->ram_buf);
    aiui_port_free(v->ram_prev);
    aiui_port_free(v->draw_buf);
    aiui_port_free(v);
}

/* ------------------------------------------------------------ page helpers */

lv_obj_t *aiui_view_root(aiui_view *v) { return v ? v->root : NULL; }

void aiui_view_add(aiui_view *v, const char *name, lv_obj_t *obj)
{
    if (!v || !obj || !name || v->n_widgets >= AIUI_MAX_WIDGETS_PER_SCREEN) return;
    v->widgets[v->n_widgets].name = name;   /* 借用指针：必须是静态字符串 */
    v->widgets[v->n_widgets].obj = obj;
    v->n_widgets++;
}

/* --------------------------------------------------------------- pumping */

void aiui_view_pump(aiui_view *v)
{
    if (!v) return;
    aiui_state s;
    while (aiui_take_state(&s)) {
        lv_subject_t *subj = find_subject(v, s.id);
        if (!subj) continue;   /* 没被任何控件绑定：不需要更新 */
        switch (s.type) {
        case AIUI_VAL_INT:
            lv_subject_set_int(subj, s.v.i);
            break;
        case AIUI_VAL_BOOL:
            lv_subject_set_int(subj, s.v.b ? 1 : 0);
            break;
        case AIUI_VAL_STR: {
            const aiui_schema_t *sc = aiui_schema();
            if (s.id < sc->n_subjects && sc->subjects[s.id].str_ram) {
                lv_subject_copy_string(subj, s.v.s ? s.v.s : "");
            } else {
                lv_subject_set_pointer(subj, (void *)(s.v.s ? s.v.s : ""));
            }
            break;
        }
        }
    }
    if (v->owns_display) {
        uint32_t now = aiui_port_tick_ms();
        uint32_t dt = (now > v->last_tick) ? (now - v->last_tick) : 5u;
        if (dt > 100u) dt = 100u;
        v->last_tick = now;
        lv_tick_inc(dt);
    }
    lv_timer_handler();
}

void aiui_view_set_screen(aiui_view *v, int index)
{
    if (!v || index < 0 || index >= v->n_screens) return;
    lv_subject_t *subj = find_subject(v, v->screen_subject);
    if (subj) {
        /* 观察者会真正执行建屏/切屏 */
        lv_subject_set_int(subj, index);
    } else {
        /* 契约里没有 screen subject：直接建，不经过观察者 */
        lv_obj_t *old = v->root;
        v->root = NULL;
        if (build_screen(v, index)) {
            v->cur_screen = index;
            if (old) lv_obj_delete(old);
        }
    }
}

/* ---------------------------------------------------------- introspection */

const char *aiui_view_text(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (!obj || !lv_obj_check_type(obj, &lv_label_class)) return "";
    const char *t = lv_label_get_text(obj);
    return t ? t : "";
}

int32_t aiui_view_value(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (!obj) return 0;
    if (lv_obj_check_type(obj, &lv_slider_class)) return lv_slider_get_value(obj);
    if (lv_obj_check_type(obj, &lv_arc_class)) return lv_arc_get_value(obj);
    if (lv_obj_check_type(obj, &lv_bar_class)) return lv_bar_get_value(obj);
    if (lv_obj_check_type(obj, &lv_switch_class) ||
        lv_obj_check_type(obj, &lv_checkbox_class)) {
        return lv_obj_has_state(obj, LV_STATE_CHECKED) ? 1 : 0;
    }
    if (lv_obj_check_type(obj, &lv_dropdown_class)) return lv_dropdown_get_selected(obj);
    if (lv_obj_check_type(obj, &lv_roller_class)) return lv_roller_get_selected(obj);
    return 0;
}

void aiui_view_set_value(aiui_view *v, const char *widget, int32_t value)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (!obj) return;
    int32_t before = aiui_view_value(v, widget);
    if (lv_obj_check_type(obj, &lv_slider_class)) lv_slider_set_value(obj, value, LV_ANIM_OFF);
    else if (lv_obj_check_type(obj, &lv_arc_class)) lv_arc_set_value(obj, value);
    else if (lv_obj_check_type(obj, &lv_bar_class)) lv_bar_set_value(obj, value, LV_ANIM_OFF);
    else if (lv_obj_check_type(obj, &lv_switch_class) ||
             lv_obj_check_type(obj, &lv_checkbox_class)) {
        if (value) lv_obj_add_state(obj, LV_STATE_CHECKED);
        else lv_obj_remove_state(obj, LV_STATE_CHECKED);
    } else if (lv_obj_check_type(obj, &lv_dropdown_class)) {
        lv_dropdown_set_selected(obj, (uint32_t)value);
    } else if (lv_obj_check_type(obj, &lv_roller_class)) {
        lv_roller_set_selected(obj, (uint32_t)value, LV_ANIM_OFF);
    } else {
        return;
    }
    /* Programmatic setters do not raise VALUE_CHANGED; a real touch/encoder
     * does. Raise it so the test harness sees the same facts as a user. */
    if (aiui_view_value(v, widget) != before) {
        lv_obj_send_event(obj, LV_EVENT_VALUE_CHANGED, NULL);
    }
}

void aiui_view_bind_int_format(aiui_view *v, const char *screen, const char *widget,
                               aiui_id subject, aiui_format_cb cb, void *user)
{
    if (!v || !screen || !widget || v->n_fmts >= AIUI_MAX_FMT_BINDINGS) return;
    fmt_req *e = &v->fmts[v->n_fmts++];
    e->screen = screen;
    e->widget = widget;
    e->subject = subject;
    e->cb = cb;
    e->user = user;
}

/* 屏幕建好后，把该屏的自定义格式化绑定真正挂上去。 */
static void apply_fmt_bindings(aiui_view *v, const char *screen_name)
{
    for (int i = 0; i < v->n_fmts; i++) {
        fmt_req *e = &v->fmts[i];
        if (aiui_str_cmp(e->screen, screen_name) != 0) continue;
        lv_obj_t *obj = find_obj(v, e->widget);
        if (!obj) {
            aiui_port_log("aiui: fmt target not found\n");
            continue;
        }
        lv_subject_t *subj = get_subject(v, e->subject);
        if (!subj) continue;
        lv_subject_add_observer_obj(subj, on_int_format, obj, e);
    }
}

/* Internal hook for the data-driven UI loader (ui_data.c).  The normal
 * screen_def path is bound by build_screen() itself; a direct
 * aiui_ui_build_screen() call bypasses that path and re-runs the subset of the
 * binding table for the screen here. */
void aiui_view_apply_screen_binds(aiui_view *v, const char *screen_name)
{
    if (!v || !screen_name) return;
    apply_binds(v, screen_name);
    apply_fmt_bindings(v, screen_name);
}

void aiui_view_tap(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (!obj) return;
    if (lv_obj_check_type(obj, &lv_switch_class) ||
        lv_obj_check_type(obj, &lv_checkbox_class)) {
        if (lv_obj_has_state(obj, LV_STATE_CHECKED)) lv_obj_remove_state(obj, LV_STATE_CHECKED);
        else lv_obj_add_state(obj, LV_STATE_CHECKED);
        lv_obj_send_event(obj, LV_EVENT_VALUE_CHANGED, NULL);
    } else {
        lv_obj_send_event(obj, LV_EVENT_CLICKED, NULL);
    }
}

lv_obj_t *aiui_view_obj(aiui_view *v, const char *widget)
{
    return v ? find_obj(v, widget) : NULL;
}

lv_obj_t *aiui_view_active_screen(aiui_view *v)
{
    return v ? lv_screen_active() : NULL;
}

lv_display_t *aiui_view_display(aiui_view *v)
{
    return v ? v->disp : NULL;
}

/* ------------------------------------------------------------- introspection */

int aiui_view_widget_count(aiui_view *v)
{
    return v ? v->n_widgets : 0;
}

const char *aiui_view_widget_name(aiui_view *v, int index)
{
    if (!v || index < 0 || index >= v->n_widgets) return NULL;
    return v->widgets[index].name;
}

lv_obj_t *aiui_view_widget_obj(aiui_view *v, int index)
{
    if (!v || index < 0 || index >= v->n_widgets) return NULL;
    return v->widgets[index].obj;
}

const char *aiui_view_name_of(aiui_view *v, lv_obj_t *obj)
{
    if (!v || !obj) return NULL;
    for (int i = 0; i < v->n_widgets; i++) {
        if (v->widgets[i].obj == obj) return v->widgets[i].name;
    }
    return NULL;
}

int aiui_view_screen_index(aiui_view *v)
{
    return v ? v->cur_screen : -1;
}

int aiui_view_hit_test(aiui_view *v, int x, int y, char *name, size_t cap)
{
    int best = -1;
    int32_t best_area = 0x7fffffff;
    if (!v || !name || cap == 0) return -1;
    for (int i = 0; i < v->n_widgets; i++) {
        lv_obj_t *obj = v->widgets[i].obj;
        if (!obj || !lv_obj_is_valid(obj)) continue;
        if (lv_obj_has_flag(obj, LV_OBJ_FLAG_HIDDEN)) continue;
        lv_area_t a;
        lv_obj_get_coords(obj, &a);
        if (x < a.x1 || x > a.x2 || y < a.y1 || y > a.y2) continue;
        int32_t area = (a.x2 - a.x1 + 1) * (a.y2 - a.y1 + 1);
        if (area < best_area) {
            best_area = area;
            best = i;
        }
    }
    if (best < 0) return -1;
    const char *src = v->widgets[best].name;
    size_t i = 0;
    while (src && src[i] && i + 1 < cap) {
        name[i] = src[i];
        i++;
    }
    name[i] = '\0';
    return 0;
}

bool aiui_view_state(aiui_view *v, aiui_id id, aiui_state *out)
{
    if (!v || !out) return false;
    const aiui_schema_t *s = aiui_schema();
    if (!s || id >= s->n_subjects) return false;
    for (int i = 0; i < v->n_subjects; i++) {
        if (v->subjects[i].id != id) continue;
        lv_subject_t *subj = v->subjects[i].subj;
        const aiui_subject_desc *d = &s->subjects[id];
        out->id = id;
        out->type = d->type;
        if (d->type == AIUI_VAL_STR) {
            if (d->str_ram) out->v.s = lv_subject_get_string(subj);
            else out->v.s = (const char *)lv_subject_get_pointer(subj);
        } else if (d->type == AIUI_VAL_BOOL) {
            out->v.b = lv_subject_get_int(subj) != 0;
        } else {
            out->v.i = lv_subject_get_int(subj);
        }
        return true;
    }
    return false;
}
