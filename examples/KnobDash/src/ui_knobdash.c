/* KnobDash: the V side. LVGL only.
 *
 * The page owns every widget name and every coordinate. The only thing it
 * shares with M is the subject/command contract, so this file can be rewritten
 * (or generated) without touching app_rules.c. */
#include <stdio.h>

#include "aiui.h"
#include "aiui/contract_gen.h"
#include "aiui/lvgl_view.h"

#define BG      0x05080C
#define PANEL   0x0E1620
#define TEXT    0xE6F1FF
#define DIM     0x5A6B7B
#define ACCENT  0x39C0FF
#define WARN    0xFFB020

static lv_obj_t *mk_label(lv_obj_t *parent, int x, int y, int w, int h,
                          const char *text, const lv_font_t *font,
                          uint32_t color, lv_text_align_t align)
{
    lv_obj_t *o = lv_label_create(parent);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_label_set_text(o, text);
    lv_obj_set_style_text_font(o, font, 0);
    lv_obj_set_style_text_color(o, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(o, align, 0);
    lv_obj_set_style_pad_all(o, 0, 0);
    return o;
}

static lv_obj_t *mk_panel(lv_obj_t *parent, int x, int y, int w, int h)
{
    lv_obj_t *o = lv_obj_create(parent);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_bg_color(o, lv_color_hex(PANEL), 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(o, 0, 0);
    lv_obj_set_style_radius(o, 5, 0);
    lv_obj_set_style_pad_all(o, 0, 0);
    return o;
}

static void hint(lv_obj_t *root, const char *left, const char *right)
{
    mk_label(root, 4, 108, 82, 10, left, &lv_font_montserrat_10, DIM, LV_TEXT_ALIGN_LEFT);
    mk_label(root, 74, 108, 82, 10, right, &lv_font_montserrat_10, DIM, LV_TEXT_ALIGN_RIGHT);
}

static void top_bar(aiui_view *v, lv_obj_t *root, const char *prefix,
                    char *clock_name, char *temp_name, char *fuel_name,
                    size_t name_size)
{
    snprintf(clock_name, name_size, "%s_clock", prefix);
    snprintf(temp_name, name_size, "%s_temp", prefix);
    snprintf(fuel_name, name_size, "%s_fuel_top", prefix);
    aiui_view_add(v, clock_name, mk_label(root, 5, 1, 44, 10, "08:42",
                                         &lv_font_montserrat_10, TEXT, LV_TEXT_ALIGN_LEFT));
    aiui_view_add(v, temp_name, mk_label(root, 56, 1, 48, 10, "18 C",
                                        &lv_font_montserrat_10, DIM, LV_TEXT_ALIGN_CENTER));
    aiui_view_add(v, fuel_name, mk_label(root, 96, 1, 60, 10, "FUEL 78%",
                                        &lv_font_montserrat_10, TEXT, LV_TEXT_ALIGN_RIGHT));
}

/* ------------------------------------------------------------------ RIDE */

static void build_ride(aiui_view *v)
{
    lv_obj_t *root = aiui_view_root(v);
    lv_obj_set_style_bg_color(root, lv_color_hex(BG), 0);
    lv_obj_set_style_bg_opa(root, LV_OPA_COVER, 0);

    {
        char a[32], b[32], c[32];
        top_bar(v, root, "ride", a, b, c, sizeof(a));
    }

    lv_obj_t *arc = lv_arc_create(root);
    lv_obj_set_pos(arc, 14, 21);
    lv_obj_set_size(arc, 76, 76);
    lv_arc_set_bg_angles(arc, 135, 45);
    lv_arc_set_range(arc, 0, 140);
    lv_obj_remove_style(arc, NULL, LV_PART_KNOB);
    lv_obj_set_style_arc_width(arc, 6, LV_PART_MAIN);
    lv_obj_set_style_arc_width(arc, 6, LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(arc, lv_color_hex(PANEL), LV_PART_MAIN);
    lv_obj_set_style_arc_color(arc, lv_color_hex(ACCENT), LV_PART_INDICATOR);
    lv_obj_remove_flag(arc, LV_OBJ_FLAG_CLICKABLE);
    aiui_view_add(v, "ride_arc", arc);

    aiui_view_add(v, "ride_speed", mk_label(root, 14, 44, 76, 22, "0",
                                           &lv_font_montserrat_18, TEXT, LV_TEXT_ALIGN_CENTER));
    aiui_view_add(v, "ride_unit", mk_label(root, 14, 67, 76, 10, "km/h",
                                          &lv_font_montserrat_10, DIM, LV_TEXT_ALIGN_CENTER));

    aiui_view_add(v, "ride_gear", mk_label(root, 106, 18, 48, 22, "N",
                                          &lv_font_montserrat_18, ACCENT, LV_TEXT_ALIGN_CENTER));
    mk_label(root, 106, 41, 48, 10, "GEAR", &lv_font_montserrat_10, DIM, LV_TEXT_ALIGN_CENTER);

    lv_obj_t *rpm = lv_bar_create(root);
    lv_obj_set_pos(rpm, 118, 60);
    lv_obj_set_size(rpm, 24, 26);
    lv_bar_set_range(rpm, 0, 7);
    lv_obj_set_style_bg_color(rpm, lv_color_hex(PANEL), LV_PART_MAIN);
    lv_obj_set_style_bg_color(rpm, lv_color_hex(WARN), LV_PART_INDICATOR);
    lv_obj_set_style_radius(rpm, 3, LV_PART_MAIN);
    aiui_view_add(v, "ride_rpm", rpm);
    mk_label(root, 106, 88, 48, 10, "RPM", &lv_font_montserrat_10, DIM, LV_TEXT_ALIGN_CENTER);

    hint(root, "ROTATE", "ENTER  SET");
}

/* ------------------------------------------------------------------ TRIP */

static void tile(aiui_view *v, lv_obj_t *root, int x, int y,
                 const char *cap, const char *name, const char *initial)
{
    mk_panel(root, x, y, 72, 40);
    mk_label(root, x + 6, y + 4, 60, 10, cap, &lv_font_montserrat_10, DIM, LV_TEXT_ALIGN_LEFT);
    lv_obj_t *val = mk_label(root, x + 6, y + 18, 60, 16, initial,
                             &lv_font_montserrat_12, TEXT, LV_TEXT_ALIGN_LEFT);
    lv_label_set_long_mode(val, LV_LABEL_LONG_CLIP);
    aiui_view_add(v, name, val);
}

static void build_trip(aiui_view *v)
{
    lv_obj_t *root = aiui_view_root(v);
    lv_obj_set_style_bg_color(root, lv_color_hex(BG), 0);
    lv_obj_set_style_bg_opa(root, LV_OPA_COVER, 0);

    {
        char a[32], b[32], c[32];
        top_bar(v, root, "trip", a, b, c, sizeof(a));
    }

    tile(v, root, 6, 17, "DIST", "trip_dist", "0.0 km");
    tile(v, root, 81, 17, "TIME", "trip_time", "0.0 h");
    tile(v, root, 6, 61, "AVG", "trip_avg", "0 km/h");
    tile(v, root, 81, 61, "FUEL", "trip_fuel", "0.0 L");

    hint(root, "ROTATE", "ENTER  SET");
}

/* -------------------------------------------------------------- SETTINGS */

static void row(aiui_view *v, lv_obj_t *root, int y, const char *cap,
                const char *name, const char *initial)
{
    mk_panel(root, 6, y, 148, 26);
    mk_label(root, 14, y + 7, 88, 12, cap, &lv_font_montserrat_12, TEXT, LV_TEXT_ALIGN_LEFT);
    aiui_view_add(v, name, mk_label(root, 100, y + 7, 46, 12, initial,
                                    &lv_font_montserrat_12, ACCENT, LV_TEXT_ALIGN_RIGHT));
}

static void build_settings(aiui_view *v)
{
    lv_obj_t *root = aiui_view_root(v);
    lv_obj_set_style_bg_color(root, lv_color_hex(BG), 0);
    lv_obj_set_style_bg_opa(root, LV_OPA_COVER, 0);

    {
        char a[32], b[32], c[32];
        top_bar(v, root, "setg", a, b, c, sizeof(a));
    }

    row(v, root, 18, "Backlight", "set_backlight", "80%");
    row(v, root, 46, "Units", "set_units", "km/h");
    row(v, root, 74, "Clock", "set_clock", "24h");

    /* focus ring: the only widget whose position is driven by a subject */
    lv_obj_t *frame = lv_obj_create(root);
    lv_obj_set_pos(frame, 6, 18);
    lv_obj_set_size(frame, 148, 26);
    lv_obj_remove_flag(frame, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_remove_flag(frame, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_style_bg_opa(frame, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(frame, 2, 0);
    lv_obj_set_style_border_color(frame, lv_color_hex(ACCENT), 0);
    lv_obj_set_style_radius(frame, 6, 0);
    lv_obj_set_style_pad_all(frame, 0, 0);
    aiui_view_add(v, "set_focus", frame);

    hint(root, "ROTATE", "ENTER  BACK");
}

/* --------------------------------------------------------------- bindings */

static const char *const UNITS[]  = { "km/h", "mph" };
static const char *const GEARS[]  = { "N", "1", "2", "3", "4", "5" };
static const char *const CLOCKS[] = { "24h", "12h" };

static const aiui_bind BINDS[] = {
    { "RIDE", "ride_clock", AIUI_BIND_TEXT, AIUI_SUBJ_CLOCK_TEXT, NULL, NULL, 0 },
    { "RIDE", "ride_temp",  AIUI_BIND_TEXT, AIUI_SUBJ_TEMP_TEXT,  NULL, NULL, 0 },
    { "RIDE", "ride_fuel_top",  AIUI_BIND_TEXT_INT, AIUI_SUBJ_FUEL, "FUEL %d%%", NULL, 0 },
    { "RIDE", "ride_arc",  AIUI_BIND_ARC,  AIUI_SUBJ_SPEED, NULL, NULL, 0 },
    { "RIDE", "ride_speed", AIUI_BIND_TEXT_INT, AIUI_SUBJ_SPEED, "%d", NULL, 0 },
    { "RIDE", "ride_unit", AIUI_BIND_TEXT_MAP, AIUI_SUBJ_UNITS, NULL, UNITS, 2 },
    { "RIDE", "ride_gear", AIUI_BIND_TEXT_MAP, AIUI_SUBJ_GEAR, NULL, GEARS, 6 },
    { "RIDE", "ride_rpm",  AIUI_BIND_BAR, AIUI_SUBJ_RPM, NULL, NULL, 0 },

    { "TRIP", "trip_clock", AIUI_BIND_TEXT, AIUI_SUBJ_CLOCK_TEXT, NULL, NULL, 0 },
    { "TRIP", "trip_temp",  AIUI_BIND_TEXT, AIUI_SUBJ_TEMP_TEXT,  NULL, NULL, 0 },
    { "TRIP", "trip_fuel_top",  AIUI_BIND_TEXT_INT, AIUI_SUBJ_FUEL, "FUEL %d%%", NULL, 0 },
    { "TRIP", "trip_avg",  AIUI_BIND_TEXT_INT, AIUI_SUBJ_AVG_SPEED, "%d km/h", NULL, 0 },

    { "SETTINGS", "setg_clock", AIUI_BIND_TEXT, AIUI_SUBJ_CLOCK_TEXT, NULL, NULL, 0 },
    { "SETTINGS", "setg_temp",  AIUI_BIND_TEXT, AIUI_SUBJ_TEMP_TEXT,  NULL, NULL, 0 },
    { "SETTINGS", "setg_fuel_top",  AIUI_BIND_TEXT_INT, AIUI_SUBJ_FUEL, "FUEL %d%%", NULL, 0 },
    { "SETTINGS", "set_backlight", AIUI_BIND_TEXT_INT, AIUI_SUBJ_BACKLIGHT, "%d%%", NULL, 0 },
    { "SETTINGS", "set_units", AIUI_BIND_TEXT_MAP, AIUI_SUBJ_UNITS, NULL, UNITS, 2 },
    { "SETTINGS", "set_clock", AIUI_BIND_TEXT_MAP, AIUI_SUBJ_CLOCK_FMT, NULL, CLOCKS, 2 },
};
#define NBINDS ((int)(sizeof(BINDS) / sizeof(BINDS[0])))

static const aiui_screen_def SCREENS[] = {
    { "RIDE",     build_ride },
    { "TRIP",     build_trip },
    { "SETTINGS", build_settings },
};

/* Page-owned formatting: M sends raw numbers, V decides how they read. */
static void fmt_km(lv_obj_t *o, int32_t v, void *user)
{
    (void)user;
    char buf[24];
    if (v < 1000) snprintf(buf, sizeof(buf), "%d m", (int)v);
    else snprintf(buf, sizeof(buf), "%d.%d km", (int)(v / 1000), (int)((v % 1000) / 100));
    lv_label_set_text(o, buf);
}

static void fmt_hours(lv_obj_t *o, int32_t v, void *user)
{
    (void)user;
    char buf[24];
    snprintf(buf, sizeof(buf), "%d:%02d", (int)(v / 60), (int)(v % 60));
    lv_label_set_text(o, buf);
}

static void fmt_liters(lv_obj_t *o, int32_t v, void *user)
{
    (void)user;
    char buf[24];
    snprintf(buf, sizeof(buf), "%d.%d L", (int)(v / 10), (int)(v % 10));
    lv_label_set_text(o, buf);
}

static void fmt_focus(lv_obj_t *o, int32_t v, void *user)
{
    (void)user;
    if (v < 0) v = 0;
    if (v > 2) v = 2;
    lv_obj_set_y(o, 18 + (int)v * 28);
}

aiui_view *knobdash_ui_create_on(lv_display_t *display)
{
    aiui_view_cfg cfg = {
        .width = 160,
        .height = 120,
        .screens = SCREENS,
        .n_screens = (int)(sizeof(SCREENS) / sizeof(SCREENS[0])),
        .binds = BINDS,
        .n_binds = NBINDS,
        .screen_subject = AIUI_SUBJ_SCREEN,
        .display = display,
    };
    aiui_view *v = aiui_view_create(&cfg);
    if (!v) return NULL;

    aiui_view_bind_int_format(v, "trip_dist", AIUI_SUBJ_TRIP_DIST, fmt_km, NULL);
    aiui_view_bind_int_format(v, "trip_time", AIUI_SUBJ_TRIP_TIME, fmt_hours, NULL);
    aiui_view_bind_int_format(v, "trip_fuel", AIUI_SUBJ_FUEL_USED, fmt_liters, NULL);
    aiui_view_bind_int_format(v, "set_focus", AIUI_SUBJ_FOCUS, fmt_focus, NULL);
    return v;
}

aiui_view *knobdash_ui_create(void)
{
    return knobdash_ui_create_on(NULL);
}
