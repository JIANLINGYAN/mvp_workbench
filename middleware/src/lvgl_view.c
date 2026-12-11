/* Optional LVGL adapter.
 *
 * Contract in, widgets out. The page owns its widgets and registers them by
 * name; the binding table maps a subject to a widget property (or a widget
 * event to a command). Nothing here knows about the application.
 */
#include "aiui/lvgl_view.h"

#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui_util.h"

struct aiui_view {
    lv_display_t   *disp;
    uint8_t        *draw_buf;

    const aiui_screen_def *defs;
    int             n_screens;
    lv_obj_t       *screens[AIUI_MAX_SCREENS];
    lv_obj_t       *cur_root;

    char            w_name[AIUI_MAX_WIDGETS][32];
    lv_obj_t       *w_obj[AIUI_MAX_WIDGETS];
    int             n_widgets;

    const aiui_bind *binds;
    int             n_binds;

    lv_subject_t    subj[AIUI_MAX_SUBJECTS];
    char          (*sbuf)[AIUI_STR_LEN];
    char          (*sprev)[AIUI_STR_LEN];

    aiui_id         screen_subject;
    int             cur_screen;
    bool            owns_display;

    void           *fmt_entries[AIUI_MAX_WIDGETS];
    int             n_fmt_entries;
};

/* One display per process: the LVGL callbacks below need the view, and a
 * device has a single UI. Documented in README.md. */
static aiui_view *g_view;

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
        if (aiui_str_cmp(v->w_name[i], name) == 0) return v->w_obj[i];
    }
    return NULL;
}

/* ------------------------------------------------------------- callbacks */

static void on_click_cmd(lv_event_t *e)
{
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    aiui_post_cmd(id, 0);
}

static void on_value_event(lv_event_t *e)
{
    aiui_view *v = g_view;
    if (!v || v->cur_root == NULL) return;
    /* Ignore the change we just wrote ourselves: the bus also coalesces, so
     * this is belt and braces, but it keeps the event stream honest. */
    lv_obj_t *obj = lv_event_get_target(e);
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    int32_t value = 0;
    if (lv_obj_check_type(obj, &lv_slider_class)) value = lv_slider_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_arc_class)) value = lv_arc_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_bar_class)) value = lv_bar_get_value(obj);
    aiui_post_event(id, value);
}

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

typedef struct {
    aiui_format_cb cb;
    void          *user;
} fmt_entry;

static void on_int_format(lv_observer_t *obs, lv_subject_t *subject)
{
    fmt_entry *e = lv_observer_get_user_data(obs);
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

static void on_screen_changed(lv_observer_t *obs, lv_subject_t *subject)
{
    aiui_view *v = lv_observer_get_user_data(obs);
    if (!v) return;
    int idx = lv_subject_get_int(subject);
    if (idx < 0) idx = 0;
    if (idx >= v->n_screens) idx = v->n_screens - 1;
    if (idx == v->cur_screen && lv_screen_active() == v->screens[idx]) return;
    v->cur_screen = idx;
    lv_screen_load(v->screens[idx]);
}

/* ----------------------------------------------------------------- create */

static void init_subjects(aiui_view *v)
{
    const aiui_schema_t *s = aiui_schema();
    for (uint16_t i = 0; i < s->n_subjects && i < AIUI_MAX_SUBJECTS; i++) {
        const aiui_subject_desc *d = &s->subjects[i];
        switch (d->type) {
        case AIUI_VAL_INT:
            lv_subject_init_int(&v->subj[i], d->init_i);
            break;
        case AIUI_VAL_BOOL:
            lv_subject_init_int(&v->subj[i], d->init_i != 0);
            break;
        case AIUI_VAL_STR:
            lv_subject_init_string(&v->subj[i], v->sbuf[i], v->sprev[i],
                                   AIUI_STR_LEN, d->init_s ? d->init_s : "");
            break;
        }
    }
}

static void apply_binds(aiui_view *v)
{
    for (int i = 0; i < v->n_binds; i++) {
        const aiui_bind *b = &v->binds[i];
        lv_obj_t *obj = find_obj(v, b->widget);
        if (!obj) {
            aiui_port_log("aiui: bind target not found\n");
            continue;
        }
        lv_subject_t *subj = (b->id < AIUI_MAX_SUBJECTS) ? &v->subj[b->id] : NULL;
        switch (b->kind) {
        case AIUI_BIND_TEXT:
            lv_label_bind_text(obj, subj, b->fmt);
            break;
        case AIUI_BIND_TEXT_INT:
            lv_label_bind_text(obj, subj, b->fmt ? b->fmt : "%d");
            break;
        case AIUI_BIND_SLIDER:
            lv_slider_bind_value(obj, subj);
            break;
        case AIUI_BIND_ARC:
            lv_arc_bind_value(obj, subj);
            break;
        case AIUI_BIND_BAR:
            /* LVGL 9.3 has no lv_bar_bind_value(); a one-line observer is
             * equivalent and keeps the adapter version-independent. */
            lv_subject_add_observer_obj(subj, on_bar_value, obj, NULL);
            break;
        case AIUI_BIND_HIDDEN_IF_ZERO:
            lv_subject_add_observer_obj(subj, on_hidden_if_zero, obj, NULL);
            break;
        case AIUI_BIND_TEXT_MAP:
            lv_subject_add_observer_obj(subj, on_text_map, obj, (void *)b);
            break;
        case AIUI_BIND_CLICK_CMD:
            lv_obj_add_event_cb(obj, on_click_cmd, LV_EVENT_CLICKED,
                                (void *)(uintptr_t)b->id);
            break;
        case AIUI_BIND_VALUE_EVENT:
            lv_obj_add_event_cb(obj, on_value_event, LV_EVENT_VALUE_CHANGED,
                                (void *)(uintptr_t)b->id);
            break;
        }
    }
}

aiui_view *aiui_view_create(const aiui_view_cfg *cfg)
{
    if (!cfg || cfg->n_screens <= 0 || cfg->n_screens > AIUI_MAX_SCREENS) return NULL;

    aiui_view *v = zalloc(sizeof(*v));
    if (!v) return NULL;
    v->defs = cfg->screens;
    v->n_screens = cfg->n_screens;
    v->binds = cfg->binds;
    v->n_binds = cfg->n_binds;
    v->screen_subject = cfg->screen_subject;
    v->cur_screen = -1;
    v->sbuf = zalloc((size_t)AIUI_MAX_SUBJECTS * sizeof(*v->sbuf));
    v->sprev = zalloc((size_t)AIUI_MAX_SUBJECTS * sizeof(*v->sprev));
    if (!v->sbuf || !v->sprev) {
        aiui_port_free(v->sbuf);
        aiui_port_free(v->sprev);
        aiui_port_free(v);
        return NULL;
    }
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

    init_subjects(v);

    for (int i = 0; i < v->n_screens; i++) {
        aiui_view *vv = v;
        vv->cur_root = lv_obj_create(NULL);
        lv_obj_remove_flag(vv->cur_root, LV_OBJ_FLAG_SCROLLABLE);
        v->screens[i] = vv->cur_root;
        if (cfg->screens[i].build) cfg->screens[i].build(v);
    }

    apply_binds(v);

    if (v->screen_subject < AIUI_MAX_SUBJECTS) {
        lv_subject_add_observer(&v->subj[v->screen_subject], on_screen_changed, v);
    }
    aiui_view_set_screen(v, 0);
    return v;
}

void aiui_view_destroy(aiui_view *v)
{
    if (!v) return;
    if (g_view == v) g_view = NULL;
    for (int i = 0; i < v->n_fmt_entries; i++) aiui_port_free(v->fmt_entries[i]);
    aiui_port_free(v->draw_buf);
    aiui_port_free(v->sbuf);
    aiui_port_free(v->sprev);
    aiui_port_free(v);
}

/* ------------------------------------------------------------ page helpers */

lv_obj_t *aiui_view_root(aiui_view *v) { return v ? v->cur_root : NULL; }

void aiui_view_add(aiui_view *v, const char *name, lv_obj_t *obj)
{
    if (!v || !obj || !name || v->n_widgets >= AIUI_MAX_WIDGETS) return;
    /* Copy the name: page builders often build it in a local buffer. */
    aiui_str_copy(v->w_name[v->n_widgets], name, sizeof(v->w_name[0]));
    v->w_obj[v->n_widgets] = obj;
    v->n_widgets++;
}

/* --------------------------------------------------------------- pumping */

void aiui_view_pump(aiui_view *v)
{
    if (!v) return;
    aiui_state s;
    while (aiui_take_state(&s)) {
        if (s.id >= AIUI_MAX_SUBJECTS) continue;
        switch (s.type) {
        case AIUI_VAL_INT:
            lv_subject_set_int(&v->subj[s.id], s.v.i);
            break;
        case AIUI_VAL_BOOL:
            lv_subject_set_int(&v->subj[s.id], s.v.b ? 1 : 0);
            break;
        case AIUI_VAL_STR:
            lv_subject_copy_string(&v->subj[s.id], s.v.s);
            break;
        }
    }
    /* Only advance the clock when we created the headless display; an SDL or
     * board port drives LVGL's tick itself. */
    if (v->owns_display) lv_tick_inc(5);
    lv_timer_handler();
}

void aiui_view_set_screen(aiui_view *v, int index)
{
    if (!v || index < 0 || index >= v->n_screens) return;
    v->cur_screen = index;
    lv_screen_load(v->screens[index]);
    if (v->screen_subject < AIUI_MAX_SUBJECTS) {
        lv_subject_set_int(&v->subj[v->screen_subject], index);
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
    else return;
    /* Programmatic setters do not raise VALUE_CHANGED; a real touch/encoder
     * does. Raise it here so the test harness sees the same facts as a user. */
    if (aiui_view_value(v, widget) != before) {
        lv_obj_send_event(obj, LV_EVENT_VALUE_CHANGED, NULL);
    }
}

void aiui_view_bind_int_format(aiui_view *v, const char *widget, aiui_id subject,
                               aiui_format_cb cb, void *user)
{
    if (!v || subject >= AIUI_MAX_SUBJECTS) return;
    lv_obj_t *obj = find_obj(v, widget);
    if (!obj || v->n_fmt_entries >= AIUI_MAX_WIDGETS) return;
    fmt_entry *e = zalloc(sizeof(*e));
    if (!e) return;
    e->cb = cb;
    e->user = user;
    v->fmt_entries[v->n_fmt_entries++] = e;
    lv_subject_add_observer_obj(&v->subj[subject], on_int_format, obj, e);
}

void aiui_view_tap(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (obj) lv_obj_send_event(obj, LV_EVENT_CLICKED, NULL);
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
