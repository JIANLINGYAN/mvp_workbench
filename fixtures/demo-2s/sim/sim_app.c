/* @generated from the approved prototype - do not edit */
#include "sim_app.h"
#include "ui_runtime.h"
#include "app.h"
#include "aiui.h"
#include "aiui/contract_gen.h"
#include <stdio.h>
#include <string.h>

static int post_cmd(const char *name, int32_t arg)
{
    aiui_id id = aiui_cmd_by_name(name);
    if (id == AIUI_ID_NONE) return -1;
    return aiui_post_cmd(id, arg) ? 0 : -1;
}
static int post_event(const char *name, int32_t arg)
{
    aiui_id id = aiui_event_by_name(name);
    if (id == AIUI_ID_NONE) return -1;
    return aiui_post_event(id, arg) ? 0 : -1;
}
static int tap(const char *w) { aiui_ui_tap(w); return 0; }
static int set_widget(const char *w, int32_t v) { aiui_ui_set_value(w, v); return 0; }

static void json_escape(char *dst, size_t cap, const char *src)
{
    size_t n = 0;
    if (!cap) return;
    if (!src) src = "";
    for (; *src && n + 1 < cap; src++) {
        unsigned char c = (unsigned char)*src;
        if (c == '"' || c == '\\') { if (n + 2 >= cap) break; dst[n++] = '\\'; dst[n++] = (char)c; }
        else if (c == '\n') { if (n + 2 >= cap) break; dst[n++] = '\\'; dst[n++] = 'n'; }
        else if (c == '\r') { if (n + 2 >= cap) break; dst[n++] = '\\'; dst[n++] = 'r'; }
        else if (c == '\t') { if (n + 2 >= cap) break; dst[n++] = '\\'; dst[n++] = 't'; }
        else if (c < 0x20) { if (n + 6 >= cap) break; n += (size_t)snprintf(dst + n, cap - n, "\\u%04x", c); }
        else dst[n++] = (char)c;
    }
    dst[n] = '\0';
}

static int state(char *buf, size_t cap)
{
    const aiui_schema_t *s = aiui_schema();
    size_t n = 0;
    n += (size_t)snprintf(buf + n, cap - n, "{");
    int first = 1;
    for (uint16_t i = 0; i < s->n_subjects && n + 1 < cap; i++) {
        aiui_state st;
        if (!aiui_latest(i, &st)) continue;
        n += (size_t)snprintf(buf + n, cap - n, "%s\"%s\":", first ? "" : ",", s->subjects[i].name);
        first = 0;
        if (st.type == AIUI_VAL_STR) {
            n += (size_t)snprintf(buf + n, cap - n, "\"%s\"", st.v.s ? st.v.s : "");
        } else if (st.type == AIUI_VAL_BOOL) {
            n += (size_t)snprintf(buf + n, cap - n, "%s", st.v.b ? "true" : "false");
        } else {
            n += (size_t)snprintf(buf + n, cap - n, "%d", (int)st.v.i);
        }
    }
    n += (size_t)snprintf(buf + n, cap - n, "}");
    buf[n < cap ? n : cap - 1] = '\0';
    return 0;
}

static int widgets(char *buf, size_t cap)
{
    size_t n = 0;
    int count = aiui_view_widget_count(aiui_ui_view());
    for (int i = 0; i < count && n + 1 < cap; i++) {
        const char *nm = aiui_view_widget_name(aiui_ui_view(), i);
        n += (size_t)snprintf(buf + n, cap - n, "%s%s", n ? "," : "", nm ? nm : "");
    }
    buf[n < cap ? n : cap - 1] = '\0';
    return 0;
}

static void init(lv_display_t *disp) { aiui_app_init(); aiui_ui_create(disp); }
static void tick(void) { aiui_app_tick(); aiui_ui_pump(); }

#include <stdlib.h>

static int set_state(const char *name, const char *value)
{
    aiui_id id = aiui_subject_by_name(name);
    const aiui_schema_t *s = aiui_schema();
    if (id == AIUI_ID_NONE || !s || id >= s->n_subjects) return -1;
    static char bufs[4][AIUI_STR_LEN];
    static int slot;
    if (s->subjects[id].type == AIUI_VAL_INT) aiui_pub_i(id, (int32_t)strtol(value, NULL, 10));
    else if (s->subjects[id].type == AIUI_VAL_BOOL) aiui_pub_b(id, (value[0] == '1' || value[0] == 't' || value[0] == 'T'));
    else { char *b = bufs[slot++ & 3]; snprintf(b, AIUI_STR_LEN, "%s", value); aiui_pub_s(id, b); }
    return 0;
}

static const char *obj_type(lv_obj_t *obj)
{
    if (lv_obj_check_type(obj, &lv_label_class)) return "label";
    if (lv_obj_check_type(obj, &lv_button_class)) return "button";
    if (lv_obj_check_type(obj, &lv_image_class)) return "image";
    if (lv_obj_check_type(obj, &lv_slider_class)) return "slider";
    if (lv_obj_check_type(obj, &lv_arc_class)) return "arc";
    if (lv_obj_check_type(obj, &lv_bar_class)) return "bar";
    if (lv_obj_check_type(obj, &lv_switch_class)) return "switch";
    if (lv_obj_check_type(obj, &lv_checkbox_class)) return "checkbox";
    if (lv_obj_check_type(obj, &lv_dropdown_class)) return "dropdown";
    if (lv_obj_check_type(obj, &lv_roller_class)) return "roller";
    return "obj";
}

static void tree_node(lv_obj_t *obj, char *buf, size_t cap, size_t *n, const aiui_view *view)
{
    lv_area_t a; lv_obj_get_coords(obj, &a);
    const char *name = aiui_view_name_of((aiui_view *)view, obj);
    const char *cls = obj_type(obj);
    *n += (size_t)snprintf(buf + *n, cap - *n, "{\"type\":\"%s\",\"name\":\"%s\",\"x\":%d,\"y\":%d,\"w\":%d,\"h\":%d,\"hidden\":%s",
        cls, name ? name : "", (int)a.x1, (int)a.y1, (int)(a.x2 - a.x1 + 1), (int)(a.y2 - a.y1 + 1),
        lv_obj_has_flag(obj, LV_OBJ_FLAG_HIDDEN) ? "true" : "false");
    if (lv_obj_check_type(obj, &lv_label_class)) {
        const char *t = lv_label_get_text(obj);
        char esc[512]; json_escape(esc, sizeof(esc), t);
        *n += (size_t)snprintf(buf + *n, cap - *n, ",\"text\":\"%s\"", esc);
    } else if (lv_obj_check_type(obj, &lv_slider_class)) {
        *n += (size_t)snprintf(buf + *n, cap - *n, ",\"value\":%d", (int)lv_slider_get_value(obj));
    } else if (lv_obj_check_type(obj, &lv_arc_class)) {
        *n += (size_t)snprintf(buf + *n, cap - *n, ",\"value\":%d", (int)lv_arc_get_value(obj));
    } else if (lv_obj_check_type(obj, &lv_bar_class)) {
        *n += (size_t)snprintf(buf + *n, cap - *n, ",\"value\":%d", (int)lv_bar_get_value(obj));
    } else if (lv_obj_check_type(obj, &lv_switch_class) || lv_obj_check_type(obj, &lv_checkbox_class)) {
        *n += (size_t)snprintf(buf + *n, cap - *n, ",\"checked\":%s", lv_obj_has_state(obj, LV_STATE_CHECKED) ? "true" : "false");
    }
    uint32_t count = lv_obj_get_child_count(obj);
    *n += (size_t)snprintf(buf + *n, cap - *n, ",\"children\":[");
    for (uint32_t i = 0; i < count; i++) {
        if (i) *n += (size_t)snprintf(buf + *n, cap - *n, ",");
        tree_node(lv_obj_get_child(obj, (int32_t)i), buf, cap, n, view);
    }
    *n += (size_t)snprintf(buf + *n, cap - *n, "]}") ;
}

static int tree(char *buf, size_t cap)
{
    size_t n = 0;
    lv_obj_t *root = aiui_view_root(aiui_ui_view());
    tree_node(root ? root : lv_screen_active(), buf, cap, &n, aiui_ui_view());
    buf[n < cap ? n : cap - 1] = '\0';
    return 0;
}

static int perf(char *buf, size_t cap)
{
    lv_mem_monitor_t m; lv_mem_monitor(&m);
    snprintf(buf, cap, "{\"heap_total\":%u,\"heap_free\":%u,\"heap_used\":%u,\"heap_max\":%u,\"heap_frag\":%u,\"writes\":%u,\"coalesced\":%u,\"cmd_overflow\":%u}",
        (unsigned)m.total_size, (unsigned)m.free_size, (unsigned)(m.total_size - m.free_size),
        (unsigned)m.max_used, (unsigned)m.frag_pct, aiui_stat_writes(), aiui_stat_coalesced(), aiui_stat_cmd_overflow());
    return 0;
}

static int screen_index(const char *name) { return aiui_ui_screen_index(name); }
static int set_screen(int index) { aiui_view_set_screen(aiui_ui_view(), index); return 0; }

static const sim_app_t APP = {
    "AURA Mini", 480, 480,
    "TEMP_UP", "TEMP_DOWN", NULL, "GO_HOME",
    init, tick, post_cmd, post_event, tap, set_widget, state, widgets,
    tree, perf, aiui_ui_screen, screen_index, set_screen, set_state
};
const sim_app_t *sim_app(void) { return &APP; }
