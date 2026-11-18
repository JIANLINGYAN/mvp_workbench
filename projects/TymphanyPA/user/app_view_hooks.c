/* USER CODE - Tymphany PA view behaviour.
 *
 * The design file carries the per-page content (nav titles, list rows, arcs,
 * popup-free pages). This hook owns what a static canvas cannot express:
 *
 *   - the LCD status bar (shared by every page, so one HUD instead of 76
 *     copies) - icons and positions are the reference's: wifi slots (empty in
 *     the reference's default state), speaker + level at x=66, Bluetooth at
 *     x=105, battery bitmap at x=115, "78%" at x=132, all 10 px,
 *   - the backlight: the prototype renders the whole LCD with
 *     `filter: brightness(0.675)` (LCD contrast 50%), which is one translucent
 *     black layer over everything - content, HUD and popups alike,
 *   - the volume arc's knob dot and dB readout on the two arc pages,
 *   - the popup overlay: the reference keeps the page underneath mounted and
 *     draws a 136x104 bordered box on top, which is what lv_layer_top() is for.
 */
#include "app_view_hooks.h"
#include "ui.h"
#include "ty_popup_tables.h"
#include <stdio.h>
#include <math.h>

#define TY_FG 0xffffff
#define TY_DIM 0xd5d5d5
#define TY_BG 0x202830
#define TY_ACCENT 0xADD1EC
#define TY_GREEN 0x66D575
#define TY_HUD_INK 0x7d8b9c
#define TY_OPA_DIM 83 /* 32% black = the prototype's brightness(0.675) */

/* LVGL objects are created once, lazily, and reused for every page. */
static lv_obj_t * s_status;
static lv_obj_t * s_sb_vol_ico;
static lv_obj_t * s_sb_vol;
static lv_obj_t * s_sb_bt;
static lv_obj_t * s_sb_batt;
static lv_obj_t * s_sb_pct;

static lv_obj_t * s_dim;

static lv_obj_t * s_box;
static lv_obj_t * s_border;
static lv_obj_t * s_title;
static lv_obj_t * s_yes;
static lv_obj_t * s_no;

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
/* Reference is a 160x16 band, icons at y=4, everything 10 px tall. */
static void status_build(void)
{
    if (alive(s_status)) return;
    s_status = lv_obj_create(lv_layer_top());
    style_plain(s_status);
    lv_obj_set_size(s_status, 160, 16);
    lv_obj_set_pos(s_status, 0, 0);

    /* speaker + master level: 10x10 icon at x=66, number right after it */
    s_sb_vol_ico = lv_image_create(s_status);
    style_plain(s_sb_vol_ico);
    lv_obj_set_pos(s_sb_vol_ico, 66, 4);
    lv_obj_set_size(s_sb_vol_ico, 10, 10);
    lv_image_set_src(s_sb_vol_ico, &ui_img_vol);

    s_sb_vol = make_label(s_status, &ui_font_TITILLIUM_10, TY_DIM, LV_TEXT_ALIGN_LEFT);
    lv_obj_set_pos(s_sb_vol, 78, 2);
    lv_label_set_text(s_sb_vol, "0");

    /* Bluetooth, dim = not connected (reference default). The built-in
     * Montserrat faces carry the FontAwesome glyphs, Titillium does not. */
    s_sb_bt = make_label(s_status, &lv_font_montserrat_10, TY_DIM, LV_TEXT_ALIGN_LEFT);
    lv_obj_set_pos(s_sb_bt, 105, 3);
    lv_label_set_text(s_sb_bt, LV_SYMBOL_BLUETOOTH);

    /* 16x10 battery, 78% is the reference's default */
    s_sb_batt = lv_image_create(s_status);
    style_plain(s_sb_batt);
    lv_obj_set_pos(s_sb_batt, 115, 4);
    lv_obj_set_size(s_sb_batt, 16, 10);
    lv_image_set_src(s_sb_batt, &ui_img_batt_78);

    s_sb_pct = make_label(s_status, &ui_font_TITILLIUM_10, TY_DIM, LV_TEXT_ALIGN_LEFT);
    lv_obj_set_pos(s_sb_pct, 132, 2);
    lv_label_set_text(s_sb_pct, "78%");
}

static void status_apply(const app_model_t * m)
{
    status_build();
    if (!alive(s_status)) return;

    /* The lock screen and the snake egg draw their own chrome. */
    bool show = m->screen != APP_SCREEN_LOCK && m->screen != APP_SCREEN_KNOBSNAKE;
    if (show) lv_obj_remove_flag(s_status, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(s_status, LV_OBJ_FLAG_HIDDEN);
    if (!show) return;

    char buf[24];
    snprintf(buf, sizeof(buf), "%d", (int)m->master_db);
    lv_label_set_text(s_sb_vol, buf);
    lv_obj_set_style_text_color(s_sb_vol, lv_color_hex(TY_DIM), LV_PART_MAIN);
}

/* ------------------------------------------------------------------- arc */
/* Reference: circle centre (79.5, 85.5), r=36, 270 degrees from 135 to 405,
 * a 7 px knob dot at the value's angle, dB readout centred at (78,79). */
static void arc_place_knob(lv_obj_t * knob, int value, int max)
{
    if (!alive(knob)) return;
    if (max <= 0) max = 1;
    double t = (double)value / (double)max;
    if (t < 0) t = 0;
    if (t > 1) t = 1;
    double ang = (135.0 + 270.0 * t) * 3.14159265358979 / 180.0;
    int cx = 79, cy = 85, r = 36, half = 3;
    int x = cx + (int)lround(r * cos(ang)) - half;
    int y = cy + (int)lround(r * sin(ang)) - half;
    lv_obj_set_pos(knob, x, y);
}

static int level_db(int step)
{
    if (step <= 0) return -80;
    if (step > 32) step = 32;
    return (int)lround((step - 32) * (80.0 / 32.0));
}

static void arc_apply(const app_model_t * m)
{
    lv_obj_t * arc = NULL;
    lv_obj_t * knob = NULL;
    lv_obj_t * label = NULL;
    int value = 0;

    if (m->screen == APP_SCREEN_STARTUP) {
        arc = mvp_ui.startup.arc_vol;
        knob = mvp_ui.startup.arc_knob;
        label = mvp_ui.startup.vol_label;
        value = (int)m->master_vol;
    } else if (m->screen == APP_SCREEN_CHANNELVOLUME) {
        arc = mvp_ui.channelVolume.arc_vol;
        knob = mvp_ui.channelVolume.arc_knob;
        label = mvp_ui.channelVolume.vol_label;
        value = (int)m->ch_vol;
    }
    if (!alive(arc)) return;

    if (value < 0) value = 0;
    if (value > 32) value = 32;
    lv_arc_set_bg_angles(arc, 135, 45);
    lv_arc_set_range(arc, 0, 32);
    lv_arc_set_value(arc, value);
    lv_obj_set_style_arc_color(arc, lv_color_hex(0x000000), LV_PART_MAIN);
    lv_obj_set_style_arc_color(arc, lv_color_hex(TY_GREEN), LV_PART_INDICATOR);
    lv_obj_set_style_arc_width(arc, 4, LV_PART_MAIN);
    lv_obj_set_style_arc_width(arc, 4, LV_PART_INDICATOR);
    /* no LVGL knob: the design carries the reference's round dot instead */
    lv_obj_set_style_bg_opa(arc, LV_OPA_TRANSP, LV_PART_KNOB);
    arc_place_knob(knob, value, 32);

    if (alive(label)) {
        char buf[16];
        snprintf(buf, sizeof(buf), "%d dB", level_db(value));
        lv_label_set_text(label, buf);
    }
}

/* ----------------------------------------------------------------- popup */
static int count_lines(const char * text)
{
    int n = 1;
    if (!text) return 1;
    while (*text) {
        if (*text == '\n') n++;
        text++;
    }
    return n;
}

static void popup_build(void)
{
    if (alive(s_box)) return;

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
    lv_obj_set_style_border_width(s_border, 2, LV_PART_MAIN);
    lv_obj_set_style_border_color(s_border, lv_color_hex(TY_FG), LV_PART_MAIN);

    s_title = make_label(s_box, &ui_font_TITILLIUM_14, TY_FG, LV_TEXT_ALIGN_CENTER);
    lv_obj_set_pos(s_title, 18, 36);
    lv_obj_set_size(s_title, 100, 46);
    lv_label_set_long_mode(s_title, LV_LABEL_LONG_WRAP);

    s_yes = make_label(s_box, &ui_font_TITILLIUM_12, TY_FG, LV_TEXT_ALIGN_CENTER);
    lv_obj_set_pos(s_yes, 0, 83);
    lv_obj_set_size(s_yes, 68, 21);
    lv_label_set_text(s_yes, "Yes");

    s_no = make_label(s_box, &ui_font_TITILLIUM_12, TY_FG, LV_TEXT_ALIGN_CENTER);
    lv_obj_set_pos(s_no, 68, 83);
    lv_obj_set_size(s_no, 68, 21);
    lv_label_set_text(s_no, "No");
}

static void popup_button_style(lv_obj_t * btn, bool selected)
{
    lv_obj_set_style_border_width(btn, 2, LV_PART_MAIN);
    lv_obj_set_style_border_color(btn, lv_color_hex(selected ? TY_ACCENT : TY_FG), LV_PART_MAIN);
    lv_obj_set_style_bg_color(btn, lv_color_hex(selected ? TY_ACCENT : TY_BG), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(btn, selected ? LV_OPA_COVER : LV_OPA_TRANSP, LV_PART_MAIN);
    lv_obj_set_style_text_color(btn, lv_color_hex(selected ? TY_BG : TY_FG), LV_PART_MAIN);
    /* reference line-height 17 inside a 21 px box: nudge down 2 px */
    lv_obj_set_style_pad_top(btn, 2, LV_PART_MAIN);
    lv_obj_set_style_text_align(btn, LV_TEXT_ALIGN_CENTER, LV_PART_MAIN);
}

static void popup_apply(const app_model_t * m)
{
    popup_build();
    if (!alive(s_box)) return;
    int idx = (int)m->popup;
    bool on = idx > 0 && idx < TY_POPUP_COUNT;

    if (!on) {
        lv_obj_add_flag(s_box, LV_OBJ_FLAG_HIDDEN);
        return;
    }

    lv_obj_remove_flag(s_box, LV_OBJ_FLAG_HIDDEN);
    const char * title = TY_POPUPS[idx].title;
    lv_label_set_text(s_title, title);
    /* the reference centres the title block in (18,36)-(118,82) */
    int lines = count_lines(title);
    int line_h = 18;
    int block = lines * line_h;
    int ty = 36 + (46 - block) / 2;
    if (ty < 36) ty = 36;
    lv_obj_set_pos(s_title, 18, ty);
    lv_obj_set_size(s_title, 100, block + 2);
    lv_obj_move_foreground(s_box);

    bool yes = m->popup_yes != 0;
    popup_button_style(s_yes, yes);
    popup_button_style(s_no, !yes);
    lv_obj_move_foreground(s_yes);
    lv_obj_move_foreground(s_no);
}

/* ------------------------------------------------------------------- dim */
static void dim_apply(void)
{
    if (!alive(s_dim)) {
        s_dim = lv_obj_create(lv_layer_top());
        style_plain(s_dim);
        lv_obj_set_pos(s_dim, 0, 0);
        lv_obj_set_size(s_dim, SCREEN_WIDTH, SCREEN_HEIGHT);
        lv_obj_set_style_bg_color(s_dim, lv_color_hex(0x000000), LV_PART_MAIN);
        lv_obj_set_style_bg_opa(s_dim, (lv_opa_t)TY_OPA_DIM, LV_PART_MAIN);
    }
    /* Above HUD and popups: the prototype dims the entire LCD panel. */
    lv_obj_move_foreground(s_dim);
}

/* ---------------------------------------------------------------- contract */
void view_apply_user(const app_model_t * m)
{
    if (!m) return;
    status_apply(m);
    arc_apply(m);
    popup_apply(m);
    dim_apply();
}