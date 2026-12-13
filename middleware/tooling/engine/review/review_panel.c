#include "review_panel.h"

#include <stdio.h>
#include <string.h>
#include <time.h>

#define REVIEW_MAX_SUBJECT_UI 64

typedef struct {
    const review_control_def *def;
    lv_obj_t *value;
} subject_ui_t;

typedef struct {
    const sim_app_t *app;
    lv_obj_t *last;
    lv_obj_t *status;
    subject_ui_t subjects[REVIEW_MAX_SUBJECT_UI];
    int n_subjects;
} review_ctx_t;

static review_ctx_t g_ctx;

static void style_panel(lv_obj_t *obj)
{
    lv_obj_set_style_bg_color(obj, lv_color_hex(0x1B1814), 0);
    lv_obj_set_style_bg_opa(obj, 255, 0);
    lv_obj_set_style_border_width(obj, 0, 0);
    lv_obj_set_style_pad_all(obj, 0, 0);
    lv_obj_set_style_radius(obj, 0, 0);
}

static lv_obj_t *label(lv_obj_t *parent, const char *text, int size, uint32_t color)
{
    lv_obj_t *l = lv_label_create(parent);
    lv_label_set_text(l, text ? text : "");
    lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
    lv_obj_set_style_text_font(l, &lv_font_montserrat_14, 0);
    if (size >= 18) lv_obj_set_style_text_font(l, &lv_font_montserrat_18, 0);
    if (size >= 24) lv_obj_set_style_text_font(l, &lv_font_montserrat_24, 0);
    return l;
}

static lv_obj_t *row(lv_obj_t *parent)
{
    lv_obj_t *r = lv_obj_create(parent);
    lv_obj_remove_flag(r, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_width(r, LV_PCT(100));
    lv_obj_set_height(r, LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(r, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_all(r, 0, 0);
    lv_obj_set_style_pad_row(r, 3, 0);
    lv_obj_set_style_bg_opa(r, 0, 0);
    lv_obj_set_style_border_width(r, 0, 0);
    return r;
}

static lv_obj_t *button(lv_obj_t *parent, const char *text, bool primary, bool danger)
{
    lv_obj_t *b = lv_button_create(parent);
    lv_obj_set_width(b, LV_PCT(100));
    lv_obj_set_height(b, 38);
    lv_obj_set_style_radius(b, 8, 0);
    lv_obj_set_style_bg_color(b, lv_color_hex(danger ? 0x8A3B2A : (primary ? 0xE96B3A : 0x25201A)), 0);
    lv_obj_set_style_bg_opa(b, 255, 0);
    lv_obj_set_style_border_width(b, 1, 0);
    lv_obj_set_style_border_color(b, lv_color_hex(0x332D24), 0);
    lv_obj_set_style_shadow_width(b, 0, 0);
    lv_obj_t *l = lv_label_create(b);
    lv_label_set_text(l, text ? text : "");
    lv_obj_set_style_text_color(l, lv_color_hex(primary ? 0x1A0F08 : 0xEEE7DA), 0);
    lv_obj_set_style_text_font(l, &lv_font_montserrat_14, 0);
    lv_obj_center(l);
    return b;
}

static void set_last(const char *text)
{
    if (g_ctx.last) lv_label_set_text(g_ctx.last, text ? text : "");
}

static void on_command(lv_event_t *e)
{
    const review_control_def *def = (const review_control_def *)lv_event_get_user_data(e);
    if (!def) return;
    const aiui_schema_t *sc = aiui_schema();
    if (g_ctx.app->post_cmd && sc && def->target < sc->n_cmds) g_ctx.app->post_cmd(sc->cmd_names[def->target], 0);
    char buf[160];
    snprintf(buf, sizeof(buf), "command: %s", def->label ? def->label : def->id);
    set_last(buf);
}

static void on_event(lv_event_t *e)
{
    const review_control_def *def = (const review_control_def *)lv_event_get_user_data(e);
    if (!def) return;
    const aiui_schema_t *sc = aiui_schema();
    if (g_ctx.app->post_event && sc && def->target < sc->n_events) g_ctx.app->post_event(sc->event_names[def->target], 0);
    char buf[160];
    snprintf(buf, sizeof(buf), "event: %s", def->label ? def->label : def->id);
    set_last(buf);
}

static void on_number_event(lv_event_t *e)
{
    const review_control_def *def = (const review_control_def *)lv_event_get_user_data(e);
    lv_obj_t *slider = (lv_obj_t *)lv_event_get_user_data(e);
    (void)slider;
    if (!def || !g_ctx.app->post_event) return;
    const aiui_schema_t *sc = aiui_schema();
    if (!sc || def->target >= sc->n_events) return;
    int32_t value = 0;
    lv_obj_t *p = lv_obj_get_parent(lv_event_get_target(e));
    lv_obj_t *s = lv_obj_get_child(p, 1);
    if (s && lv_obj_check_type(s, &lv_slider_class)) value = lv_slider_get_value(s);
    g_ctx.app->post_event(sc->event_names[def->target], value);
    char buf[160];
    snprintf(buf, sizeof(buf), "event: %s = %d", def->label ? def->label : def->id, (int)value);
    set_last(buf);
}

static void on_screen(lv_event_t *e)
{
    int index = (int)(intptr_t)lv_event_get_user_data(e);
    if (g_ctx.app->set_screen) g_ctx.app->set_screen(index);
    char buf[96];
    snprintf(buf, sizeof(buf), "screen -> %d", index);
    set_last(buf);
}

static int32_t latest_int(aiui_id id)
{
    aiui_state st;
    if (aiui_latest(id, &st) && st.type == AIUI_VAL_INT) return st.v.i;
    return 0;
}

static void on_subject_slider(lv_event_t *e)
{
    subject_ui_t *ui = (subject_ui_t *)lv_event_get_user_data(e);
    if (!ui || !ui->def) return;
    lv_obj_t *slider = lv_event_get_target(e);
    int32_t value = lv_slider_get_value(slider);
    aiui_pub_i(ui->def->target, value);
    if (ui->value) {
        char buf[64];
        snprintf(buf, sizeof(buf), "%d%s", (int)value, ui->def->unit ? ui->def->unit : "");
        lv_label_set_text(ui->value, buf);
    }
}

static void on_subject_switch(lv_event_t *e)
{
    const review_control_def *def = (const review_control_def *)lv_event_get_user_data(e);
    if (!def) return;
    lv_obj_t *sw = lv_event_get_target(e);
    aiui_pub_b(def->target, lv_obj_has_state(sw, LV_STATE_CHECKED));
    char buf[96];
    snprintf(buf, sizeof(buf), "state: %s = %s", def->label ? def->label : def->id,
             lv_obj_has_state(sw, LV_STATE_CHECKED) ? "on" : "off");
    set_last(buf);
}

static void add_control(lv_obj_t *parent, const review_control_def *def)
{
    lv_obj_t *r = row(parent);
    lv_obj_t *head = lv_obj_create(r);
    lv_obj_remove_flag(head, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_width(head, LV_PCT(100));
    lv_obj_set_height(head, LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(head, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(head, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_bg_opa(head, 0, 0);
    lv_obj_set_style_border_width(head, 0, 0);
    lv_obj_set_style_pad_all(head, 0, 0);
    label(head, def->label ? def->label : def->id, 14, 0xEEE7DA);
    if (def->unit) label(head, def->unit, 12, 0x9B9285);
    if (def->hint && def->hint[0] && (def->primary || def->danger)) {
        lv_obj_t *h = label(r, def->hint, 11, 0x9B9285);
        lv_obj_set_width(h, LV_PCT(100));
        lv_label_set_long_mode(h, LV_LABEL_LONG_WRAP);
    }

    if (def->kind == REVIEW_KIND_COMMAND) {
        lv_obj_t *b = button(r, def->label ? def->label : def->id, def->primary != 0, def->danger != 0);
        lv_obj_add_event_cb(b, on_command, LV_EVENT_CLICKED, (void *)def);
    } else if (def->kind == REVIEW_KIND_EVENT) {
        if (def->control == REVIEW_CONTROL_NUMBER) {
            lv_obj_t *s = lv_slider_create(r);
            lv_obj_set_width(s, LV_PCT(100));
            lv_slider_set_range(s, 0, 100);
            lv_slider_set_value(s, 0, LV_ANIM_OFF);
            lv_obj_t *b = button(r, "send", false, false);
            lv_obj_add_event_cb(b, on_number_event, LV_EVENT_CLICKED, (void *)def);
        } else {
            lv_obj_t *b = button(r, def->label ? def->label : def->id, false, false);
            lv_obj_add_event_cb(b, on_event, LV_EVENT_CLICKED, (void *)def);
        }
    } else if (def->kind == REVIEW_KIND_SUBJECT) {
        if (def->control == REVIEW_CONTROL_SLIDER) {
            lv_obj_t *s = lv_slider_create(r);
            lv_obj_set_width(s, LV_PCT(100));
            lv_slider_set_range(s, def->min, def->max);
            int32_t current = latest_int(def->target);
            lv_slider_set_value(s, current, LV_ANIM_OFF);
            lv_obj_t *v = label(head, "", 12, 0xE96B3A);
            char initial[64];
            snprintf(initial, sizeof(initial), "%d%s", (int)current, def->unit ? def->unit : "");
            lv_label_set_text(v, initial);
            if (g_ctx.n_subjects < REVIEW_MAX_SUBJECT_UI) {
                subject_ui_t *ui = &g_ctx.subjects[g_ctx.n_subjects++];
                ui->def = def;
                ui->value = v;
                lv_obj_add_event_cb(s, on_subject_slider, LV_EVENT_VALUE_CHANGED, ui);
            }
        } else if (def->control == REVIEW_CONTROL_SWITCH) {
            lv_obj_t *sw = lv_switch_create(r);
            lv_obj_set_width(sw, 52);
            if (latest_int(def->target)) lv_obj_add_state(sw, LV_STATE_CHECKED);
            lv_obj_add_event_cb(sw, on_subject_switch, LV_EVENT_VALUE_CHANGED, (void *)def);
        } else {
            label(r, "(subject control not implemented in MVP)", 12, 0x9B9285);
        }
    } else if (def->kind == REVIEW_KIND_SCREEN) {
        lv_obj_t *b = button(r, def->label ? def->label : def->id, false, false);
        lv_obj_add_event_cb(b, on_screen, LV_EVENT_CLICKED, (void *)(intptr_t)def->target);
    }
}

static void refresh_timer(lv_timer_t *t)
{
    (void)t;
    if (!g_ctx.status) return;
    aiui_state st;
    const aiui_schema_t *schema = aiui_schema();
    if (!schema) return;
    char buf[512];
    size_t n = 0;
    for (int i = 0; i < schema->n_subjects && n + 48 < sizeof(buf); i++) {
        if (!schema->subjects[i].name || !schema->subjects[i].name[0]) continue;
        if (!aiui_latest((aiui_id)i, &st)) continue;
        if (st.type == AIUI_VAL_INT) n += (size_t)snprintf(buf + n, sizeof(buf) - n, "%s=%d  ", schema->subjects[i].name, (int)st.v.i);
        else if (st.type == AIUI_VAL_BOOL) n += (size_t)snprintf(buf + n, sizeof(buf) - n, "%s=%s  ", schema->subjects[i].name, st.v.b ? "on" : "off");
        else n += (size_t)snprintf(buf + n, sizeof(buf) - n, "%s=%s  ", schema->subjects[i].name, st.v.s ? st.v.s : "");
    }
    lv_label_set_text(g_ctx.status, buf);
}

static void on_accept(lv_event_t *e) { (void)e; review_panel_decision(1, "accepted from review panel"); }
static void on_reject(lv_event_t *e) { (void)e; review_panel_decision(0, "rejected from review panel"); }

void review_panel_create(lv_obj_t *parent, const sim_app_t *app)
{
    memset(&g_ctx, 0, sizeof(g_ctx));
    g_ctx.app = app;
    style_panel(parent);
    lv_obj_set_flex_flow(parent, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(parent, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START);
    lv_obj_set_style_pad_all(parent, 16, 0);
    lv_obj_set_style_pad_row(parent, 8, 0);

    label(parent, REVIEW_PANEL.title ? REVIEW_PANEL.title : "review", 18, 0xEEE7DA);
    label(parent, REVIEW_PANEL.input_label ? REVIEW_PANEL.input_label : "", 12, 0x9B9285);

    lv_obj_t *tabs = lv_obj_create(parent);
    lv_obj_remove_flag(tabs, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_width(tabs, LV_PCT(100));
    lv_obj_set_height(tabs, LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(tabs, LV_FLEX_FLOW_ROW);
    lv_obj_set_style_bg_opa(tabs, 0, 0);
    lv_obj_set_style_border_width(tabs, 0, 0);
    lv_obj_set_style_pad_all(tabs, 0, 0);
    lv_obj_set_style_pad_column(tabs, 6, 0);
    for (int i = 0; i < REVIEW_PANEL.n_controls; i++) {
        const review_control_def *def = &REVIEW_PANEL.controls[i];
        if (def->kind != REVIEW_KIND_SCREEN) continue;
        lv_obj_t *b = button(tabs, def->label ? def->label : def->id, false, false);
        lv_obj_set_flex_grow(b, 1);
        lv_obj_set_height(b, 32);
        lv_obj_add_event_cb(b, on_screen, LV_EVENT_CLICKED, (void *)(intptr_t)def->target);
    }

    lv_obj_t *content = lv_obj_create(parent);
    lv_obj_set_width(content, LV_PCT(100));
    lv_obj_set_flex_grow(content, 1);
    lv_obj_set_flex_flow(content, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_bg_opa(content, 0, 0);
    lv_obj_set_style_border_width(content, 0, 0);
    lv_obj_set_style_pad_all(content, 0, 0);
    lv_obj_set_style_pad_row(content, 10, 0);
    lv_obj_set_scroll_dir(content, LV_DIR_VER);
    lv_obj_set_scrollbar_mode(content, LV_SCROLLBAR_MODE_AUTO);

    for (int gi = 0; gi < REVIEW_PANEL.n_groups; gi++) {
        const review_group_def *group = &REVIEW_PANEL.groups[gi];
        if (group->id && strcmp(group->id, "screens") == 0) continue;
        bool any = false;
        for (int i = 0; i < REVIEW_PANEL.n_controls; i++) {
            if (strcmp(REVIEW_PANEL.controls[i].group ? REVIEW_PANEL.controls[i].group : "", group->id ? group->id : "") == 0) { any = true; break; }
        }
        if (!any) continue;
        label(content, group->label, 12, 0xE96B3A);
        for (int i = 0; i < REVIEW_PANEL.n_controls; i++) {
            const review_control_def *def = &REVIEW_PANEL.controls[i];
            if (strcmp(def->group ? def->group : "", group->id ? group->id : "") != 0) continue;
            add_control(content, def);
        }
    }

    label(parent, "state", 10, 0x9B9285);
    g_ctx.status = label(parent, "", 11, 0x9B9285);
    lv_obj_set_width(g_ctx.status, LV_PCT(100));
    lv_label_set_long_mode(g_ctx.status, LV_LABEL_LONG_WRAP);
    g_ctx.last = label(parent, "ready", 11, 0xE96B3A);
    lv_obj_set_width(g_ctx.last, LV_PCT(100));
    lv_label_set_long_mode(g_ctx.last, LV_LABEL_LONG_WRAP);
    lv_obj_t *hint = label(parent, REVIEW_PANEL.report_hint ? REVIEW_PANEL.report_hint : "", 10, 0x9B9285);
    lv_obj_set_width(hint, LV_PCT(100));
    lv_label_set_long_mode(hint, LV_LABEL_LONG_WRAP);

    lv_obj_t *actions = lv_obj_create(parent);
    lv_obj_remove_flag(actions, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_width(actions, LV_PCT(100));
    lv_obj_set_height(actions, LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(actions, LV_FLEX_FLOW_ROW);
    lv_obj_set_style_bg_opa(actions, 0, 0);
    lv_obj_set_style_border_width(actions, 0, 0);
    lv_obj_set_style_pad_all(actions, 0, 0);
    lv_obj_set_style_pad_column(actions, 8, 0);
    lv_obj_t *accept = button(actions, "Accept", true, false);
    lv_obj_set_flex_grow(accept, 1);
    lv_obj_add_event_cb(accept, on_accept, LV_EVENT_CLICKED, NULL);
    lv_obj_t *reject = button(actions, "Reject", false, true);
    lv_obj_set_flex_grow(reject, 1);
    lv_obj_add_event_cb(reject, on_reject, LV_EVENT_CLICKED, NULL);

    lv_timer_create(refresh_timer, 250, NULL);
    refresh_timer(NULL);
}

int review_panel_selftest(const sim_app_t *app)
{
    if (!app) return 1;
    for (int i = 0; i < REVIEW_PANEL.n_controls; i++) {
        const review_control_def *def = &REVIEW_PANEL.controls[i];
        if (def->kind == REVIEW_KIND_COMMAND && def->widget && def->widget[0]) {
            if (app->tap) app->tap(def->widget);
            printf("review selftest: tapped %s (%s)\n", def->widget, def->label ? def->label : "");
            if (app->tick) app->tick();
            return 0;
        }
    }
    printf("review selftest: no command widget found\n");
    return 0;
}

int review_panel_decision(int accept, const char *note)
{
    FILE *f = fopen("acceptance.json", "w");
    if (!f) return 1;
    time_t now = time(NULL);
    char stamp[64];
    struct tm tmv;
#ifdef _WIN32
    localtime_s(&tmv, &now);
#else
    localtime_r(&now, &tmv);
#endif
    strftime(stamp, sizeof(stamp), "%Y-%m-%dT%H:%M:%S", &tmv);
    fprintf(f,
            "{\n  \"decision\": \"%s\",\n  \"at\": \"%s\",\n  \"by\": \"human\",\n"
            "  \"note\": \"%s\"\n}\n",
            accept ? "accept" : "reject", stamp, note ? note : "");
    fclose(f);
    printf("acceptance: %s -> acceptance.json\n", accept ? "accept" : "reject");
    return 0;
}
