/* USER CODE - Tymphany PA view behaviour.
 *
 * The design file carries the per-page content (nav titles, list rows, hint
 * line). This hook owns what a static canvas cannot express:
 *
 *   - the LCD status bar (shared by every page, so one HUD instead of 76 copies),
 *   - the volume arc + dB readout on the two arc pages,
 *   - the popup overlay: the reference keeps the page underneath mounted and
 *     draws the box on top, which is what lv_layer_top() is for.
 */
#include "app_view_hooks.h"
#include "ui.h"
#include "ty_popup_tables.h"
#include <stdio.h>

/* LVGL objects are created once, lazily, and reused for every page. */
static lv_obj_t * s_status;
static lv_obj_t * s_sb_w1;
static lv_obj_t * s_sb_w2;
static lv_obj_t * s_sb_vol;
static lv_obj_t * s_sb_pct;

static lv_obj_t * s_dim;
static lv_obj_t * s_box;
static lv_obj_t * s_border;
static lv_obj_t * s_title;
static lv_obj_t * s_yes;
static lv_obj_t * s_no;

#define TY_FG 0xffffff
#define TY_DIM 0xd5d5d5
#define TY_BG 0x202830
#define TY_ACCENT 0xADD1EC
#define TY_STRIP 0x16191f

static bool alive(lv_obj_t * obj)
{
    return obj != NULL && lv_obj_is_valid(obj);
}

static void style_plain(lv_obj_t * obj)
{
    lv_obj_set_style_bg_opa(obj, LV_OPA_TRANSP, LV_PART_MAIN);
    lv_obj_set_style_border_width(obj, 0, LV_PART_MAIN);
    lv_obj_set_style_radius(obj, 0, LV_PART_MAIN);
    lv_obj_set_style_pad_all(obj, 0, LV_PART_MAIN);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(obj, LV_OBJ_FLAG_IGNORE_LAYOUT);
}

static lv_obj_t * make_label(lv_obj_t * parent, const lv_font_t * font, uint32_t color, lv_text_align_t align)
{
    lv_obj_t * label = lv_label_create(parent);
    style_plain(label);
    lv_obj_set_style_text_font(label, font, LV_PART_MAIN);
    lv_obj_set_style_text_color(label, lv_color_hex(color), LV_PART_MAIN);
    lv_obj_set_style_text_align(label, align, LV_PART_MAIN);
    return label;
}

/* ------------------------------------------------------------- status bar */
static void status_build(void)
{
    if (alive(s_status)) return;
    s_status = lv_obj_create(lv_layer_top());
    style_plain(s_status);
    lv_obj_set_size(s_status, 160, 16);
    lv_obj_set_pos(s_status, 0, 0);
    lv_obj_set_style_bg_opa(s_status, LV_OPA_TRANSP, LV_PART_MAIN);

    s_sb_w1 = lv_obj_create(s_status);
    style_plain(s_sb_w1);
    lv_obj_set_size(s_sb_w1, 8, 8);
    lv_obj_set_pos(s_sb_w1, 4, 4);
    lv_obj_set_style_bg_color(s_sb_w1, lv_color_hex(TY_DIM), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(s_sb_w1, LV_OPA_COVER, LV_PART_MAIN);

    s_sb_w2 = lv_obj_create(s_status);
    style_plain(s_sb_w2);
    lv_obj_set_size(s_sb_w2, 8, 8);
    lv_obj_set_pos(s_sb_w2, 16, 4);
    lv_obj_set_style_bg_color(s_sb_w2, lv_color_hex(0x585858), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(s_sb_w2, LV_OPA_COVER, LV_PART_MAIN);

    s_sb_vol = make_label(s_status, &lv_font_montserrat_8, TY_DIM, LV_TEXT_ALIGN_LEFT);
    lv_obj_set_pos(s_sb_vol, 30, 3);

    s_sb_pct = make_label(s_status, &lv_font_montserrat_8, TY_DIM, LV_TEXT_ALIGN_RIGHT);
    lv_obj_set_pos(s_sb_pct, 110, 3);
    lv_obj_set_width(s_sb_pct, 46);
}

static void status_apply(const app_model_t * m)
{
    status_build();
    if (!alive(s_status)) return;
    char buf[24];
    snprintf(buf, sizeof(buf), "%d dB", (int)m->master_db);
    lv_label_set_text(s_sb_vol, buf);
    /* battery / link indicators are fixed at the reference's initial state */
    lv_label_set_text(s_sb_pct, "78%");
}

/* ------------------------------------------------------------------- arc */
static void arc_apply(const app_model_t * m)
{
    lv_obj_t * arc = NULL;
    lv_obj_t * label = NULL;
    if (m->screen == APP_SCREEN_STARTUP) {
        arc = mvp_ui.startup.arc_vol;
        label = mvp_ui.startup.vol_label;
    } else if (m->screen == APP_SCREEN_CHANNELVOLUME) {
        arc = mvp_ui.channelVolume.arc_vol;
        label = mvp_ui.channelVolume.vol_label;
    }
    if (!alive(arc)) return;
    int span = 32;
    int value = (int)m->master_vol;
    if (value < 0) value = 0;
    if (value > span) value = span;
    lv_arc_set_bg_angles(arc, 135, 45);
    lv_arc_set_range(arc, 0, span);
    lv_arc_set_value(arc, value);
    lv_obj_set_style_arc_color(arc, lv_color_hex(TY_ACCENT), LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(arc, lv_color_hex(0x2b3a4a), LV_PART_MAIN);
    if (alive(label)) {
        char buf[16];
        snprintf(buf, sizeof(buf), "%d dB", (int)m->master_db);
        lv_label_set_text(label, buf);
    }
}

/* ----------------------------------------------------------------- popup */
static void popup_build(void)
{
    if (alive(s_box)) return;
    s_dim = lv_obj_create(lv_layer_top());
    style_plain(s_dim);
    lv_obj_set_size(s_dim, 160, 128);
    lv_obj_set_pos(s_dim, 0, 0);
    lv_obj_set_style_bg_opa(s_dim, LV_OPA_TRANSP, LV_PART_MAIN);
    lv_obj_remove_flag(s_dim, LV_OBJ_FLAG_HIDDEN);

    s_box = lv_obj_create(lv_layer_top());
    style_plain(s_box);
    lv_obj_set_size(s_box, 136, 104);
    lv_obj_set_pos(s_box, 12, 12);
    lv_obj_set_style_bg_color(s_box, lv_color_hex(TY_BG), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(s_box, LV_OPA_COVER, LV_PART_MAIN);

    s_border = lv_obj_create(s_box);
    style_plain(s_border);
    lv_obj_set_size(s_border, 136, 104);
    lv_obj_set_pos(s_border, 0, 0);
    lv_obj_set_style_bg_opa(s_border, LV_OPA_TRANSP, LV_PART_MAIN);
    lv_obj_set_style_border_width(s_border, 2, LV_PART_MAIN);
    lv_obj_set_style_border_color(s_border, lv_color_hex(TY_FG), LV_PART_MAIN);

    s_title = make_label(s_box, &lv_font_montserrat_12, TY_FG, LV_TEXT_ALIGN_CENTER);
    lv_obj_set_pos(s_title, 8, 24);
    lv_obj_set_size(s_title, 120, 50);
    lv_label_set_long_mode(s_title, LV_LABEL_LONG_WRAP);

    s_yes = make_label(s_box, &lv_font_montserrat_12, TY_BG, LV_TEXT_ALIGN_CENTER);
    lv_obj_set_pos(s_yes, 0, 83);
    lv_obj_set_size(s_yes, 68, 21);
    lv_label_set_text(s_yes, "Yes");

    s_no = make_label(s_box, &lv_font_montserrat_12, TY_FG, LV_TEXT_ALIGN_CENTER);
    lv_obj_set_pos(s_no, 68, 83);
    lv_obj_set_size(s_no, 68, 21);
    lv_label_set_text(s_no, "No");
}

static void popup_apply(const app_model_t * m)
{
    popup_build();
    if (!alive(s_box)) return;
    int idx = (int)m->popup;
    bool on = idx > 0 && idx < TY_POPUP_COUNT;

    if (!on) {
        lv_obj_add_flag(s_dim, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(s_box, LV_OBJ_FLAG_HIDDEN);
        return;
    }

    lv_obj_remove_flag(s_dim, LV_OBJ_FLAG_HIDDEN);
    lv_obj_remove_flag(s_box, LV_OBJ_FLAG_HIDDEN);
    lv_label_set_text(s_title, TY_POPUPS[idx].title);
    lv_obj_move_foreground(s_box);

    bool yes = m->popup_yes != 0;
    lv_obj_set_style_bg_color(s_yes, lv_color_hex(yes ? TY_ACCENT : TY_BG), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(s_yes, yes ? LV_OPA_COVER : LV_OPA_TRANSP, LV_PART_MAIN);
    lv_obj_set_style_text_color(s_yes, lv_color_hex(yes ? TY_BG : TY_FG), LV_PART_MAIN);
    lv_obj_set_style_bg_color(s_no, lv_color_hex(yes ? TY_BG : TY_ACCENT), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(s_no, yes ? LV_OPA_TRANSP : LV_OPA_COVER, LV_PART_MAIN);
    lv_obj_set_style_text_color(s_no, lv_color_hex(yes ? TY_FG : TY_BG), LV_PART_MAIN);
}

/* ---------------------------------------------------------------- contract */
void view_apply_user(const app_model_t * m)
{
    if (!m) return;
    status_apply(m);
    arc_apply(m);
    popup_apply(m);
}