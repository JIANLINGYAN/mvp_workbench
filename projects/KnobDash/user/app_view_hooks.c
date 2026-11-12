/* USER CODE - the generator creates this file once and never touches it again.
 *
 * KnobDash view layer: the live part of the cluster.
 *
 * The design file gives the static layout (three screens, the ring, the ticks,
 * the rpm bars); what a designer cannot express is the simulation behind it:
 *
 *   - the speed needle (the arc) eases toward a drifting target, exactly like
 *     the reference demo,
 *   - gear + rpm bars follow the speed,
 *   - the status bar clock honours the 24h / 12h setting,
 *   - the backlight setting dims the whole screen with a black overlay.
 *
 * All of it runs in the View layer, so it may touch LVGL objects and ui.h;
 * the Model stays pure C. The timer writes the Model and then asks the
 * Presenter's view bridge to re-apply every display bind, so model -> widget
 * stays one-way: the timer never caches widget state.
 */
#include "app_view_hooks.h"
#include "ui.h"
#include <math.h>
#include <stdio.h>
#include <time.h>

/* app_view_api.h lives in the runtime layer; the user block only needs the
 * one pure-C entry point, so it is declared here instead of pulling the
 * runtime include path into the project. */
void mvp_view_refresh(const app_model_t * m);

#define TICK_MS 50

static lv_timer_t * s_tick;
static lv_obj_t * s_dim;          /* backlight dimmer over the whole screen */
static double s_speed;            /* eased speed, km/h */
static double s_target = 58.0;    /* where the simulation is heading */

/* ---------------------------------------------------------------- helpers */

static lv_color_t speed_color(double ratio)
{
    /* #00d4ff -> #4ade80 -> #ff5252, the reference gradient stops. */
    uint8_t r, g, b;
    if (ratio < 0.55) {
        double t = ratio / 0.55;
        r = (uint8_t)(0x00 + (0x4a - 0x00) * t);
        g = (uint8_t)(0xd4 + (0xde - 0xd4) * t);
        b = (uint8_t)(0xff + (0x80 - 0xff) * t);
    } else {
        double t = (ratio - 0.55) / 0.45;
        if (t > 1) t = 1;
        r = (uint8_t)(0x4a + (0xff - 0x4a) * t);
        g = (uint8_t)(0xde + (0x52 - 0xde) * t);
        b = (uint8_t)(0x80 + (0x52 - 0x80) * t);
    }
    return lv_color_make(r, g, b);
}

static bool alive(lv_obj_t * obj)
{
    return obj != NULL && lv_obj_is_valid(obj);
}

/* Clock in the status bar of the visible screen (24h / 12h per the model). */
static void clock_apply(const app_model_t * m)
{
    time_t now = time(NULL);
    struct tm * lt = localtime(&now);
    char text[16];
    int hour = lt->tm_hour;
    const char * suffix = "";
    if (m->clock == 1) {
        suffix = hour >= 12 ? " PM" : " AM";
        hour = hour % 12;
        if (hour == 0) hour = 12;
    }
    snprintf(text, sizeof(text), "%02d:%02d%s", hour, lt->tm_min, suffix);

    if (alive(aidogui_ui.RIDE.ride_time)) lv_label_set_text(aidogui_ui.RIDE.ride_time, text);
    if (alive(aidogui_ui.TRIP.trip_time)) lv_label_set_text(aidogui_ui.TRIP.trip_time, text);
    if (alive(aidogui_ui.SETTINGS.settings_time)) lv_label_set_text(aidogui_ui.SETTINGS.settings_time, text);
}

/* Black overlay on the top layer: backlight 10..100 -> opacity. */
static void dimmer_apply(const app_model_t * m)
{
    int level = m->backlight;
    if (level < 10) level = 10;
    if (level > 100) level = 100;
    if (!alive(s_dim)) {
        s_dim = lv_obj_create(lv_layer_top());
        lv_obj_set_size(s_dim, SCREEN_WIDTH, SCREEN_HEIGHT);
        lv_obj_set_pos(s_dim, 0, 0);
        lv_obj_set_style_bg_color(s_dim, lv_color_black(), LV_PART_MAIN);
        lv_obj_set_style_border_width(s_dim, 0, LV_PART_MAIN);
        lv_obj_set_style_radius(s_dim, 0, LV_PART_MAIN);
        lv_obj_set_style_pad_all(s_dim, 0, LV_PART_MAIN);
        /* never eat knob / touch input */
        lv_obj_remove_flag(s_dim, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_remove_flag(s_dim, LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_add_flag(s_dim, LV_OBJ_FLAG_IGNORE_LAYOUT);
    }
    /* 100 % backlight = fully clear, 10 % = heavily dimmed. */
    int opa = (int)((100 - level) * 255 / 100.0 * 0.85);
    lv_obj_set_style_bg_opa(s_dim, (lv_opa_t)opa, LV_PART_MAIN);
    lv_obj_move_foreground(s_dim);
}

/* RPM bars: 0..5 lit, the top two turn red (reference: i >= 3 is "hot"). */
static void rpm_apply(const app_model_t * m)
{
    lv_obj_t * bars[5] = {
        aidogui_ui.RIDE.rpm0, aidogui_ui.RIDE.rpm1, aidogui_ui.RIDE.rpm2,
        aidogui_ui.RIDE.rpm3, aidogui_ui.RIDE.rpm4
    };
    for (int i = 0; i < 5; ++i) {
        if (!alive(bars[i])) continue;
        lv_color_t color = lv_color_hex(0x17202b);
        if (i < m->rpm) color = lv_color_hex(i >= 3 ? 0xff5252 : 0x00d4ff);
        lv_obj_set_style_bg_color(bars[i], color, LV_PART_MAIN);
    }
}

/* Unit label + the mph readout the raw bind cannot express (the model keeps
 * km/h, the screen shows mph when units == 1). */
static void speed_text_apply(const app_model_t * m)
{
    if (!alive(aidogui_ui.RIDE.lbl_speed)) return;
    if (m->units == 1) {
        char text[8];
        snprintf(text, sizeof(text), "%d", (int)(m->speed / 1.609344 + 0.5));
        lv_label_set_text(aidogui_ui.RIDE.lbl_speed, text);
        if (alive(aidogui_ui.RIDE.lbl_unit)) lv_label_set_text(aidogui_ui.RIDE.lbl_unit, "mph");
    } else if (alive(aidogui_ui.RIDE.lbl_unit)) {
        lv_label_set_text(aidogui_ui.RIDE.lbl_unit, "km/h");
    }
}

/* The ring: same 240 deg sweep as the reference (150 deg start, clockwise). */
static void gauge_apply(const app_model_t * m)
{
    lv_obj_t * arc = aidogui_ui.RIDE.arc_gauge;
    if (!alive(arc)) return;

    static bool configured;
    if (!configured) {
        lv_arc_set_range(arc, 0, 140);
        lv_arc_set_bg_angles(arc, 150, 30);
        lv_arc_set_rotation(arc, 0);
        lv_obj_set_style_arc_width(arc, 5, LV_PART_INDICATOR);
        lv_obj_set_style_arc_rounded(arc, true, LV_PART_INDICATOR);
        lv_obj_set_style_arc_width(arc, 5, LV_PART_MAIN);
        lv_obj_set_style_arc_rounded(arc, true, LV_PART_MAIN);
        lv_obj_remove_flag(arc, LV_OBJ_FLAG_CLICKABLE);
        /* The reference ring has no handle: drop the theme's round knob so the
         * indicator reads as a plain rounded stroke. */
        lv_obj_remove_style(arc, NULL, LV_PART_KNOB);
        configured = true;
    }
    int value = m->speed;
    if (value < 0) value = 0;
    if (value > 140) value = 140;
    lv_arc_set_value(arc, value);
    lv_obj_set_style_arc_color(arc, speed_color(value / 140.0), LV_PART_INDICATOR);
}

/* --------------------------------------------------------------- the tick */

static void tick_cb(lv_timer_t * timer)
{
    (void)timer;
    app_model_t * m = app_model_get();

    /* Ease toward the target, then pick a new one now and then. */
    s_speed += (s_target - s_speed) * 0.045;
    if (fabs(s_speed - s_target) < 2.0 && (lv_rand(0, 1000) < 12)) {
        s_target = 15.0 + lv_rand(0, 95);
    }

    int speed = (int)(s_speed + 0.5);
    m->speed = speed;

    int gear = 0;
    if (speed >= 2) {
        gear = 1;
        if (speed > 10) gear = 2;
        if (speed > 30) gear = 3;
        if (speed > 55) gear = 4;
        if (speed > 80) gear = 5;
    }
    m->gear = gear;

    double ratio = 0.15 + (s_speed / 140.0) * 0.95;
    int lit = (int)(ratio * 5.0 + 0.5);
    if (lit < 0) lit = 0;
    if (lit > 5) lit = 5;
    m->rpm = lit;

    /* The Model changed, so let the normal refresh path repaint the bindings. */
    mvp_view_refresh(m);
}

/* The hint bar has 160 px and the smallest built-in font is 8 px, so the
 * reference's 5 px hints do not fit verbatim. Keep one line per state. */
static void hint_apply(const app_model_t * m)
{
    const char * text = "ROTATE: PAGE   ENTER: SETTINGS";
    if (m->screen == APP_SCREEN_SETTINGS) {
        text = m->adjust_settings ? "ROTATE:ADJ  ENTER:OK  ESC:BACK"
                                  : "ROTATE:SEL  ENTER:EDIT  ESC:BACK";
    }
    if (alive(aidogui_ui.RIDE.ride_hint)) lv_label_set_text(aidogui_ui.RIDE.ride_hint, text);
    if (alive(aidogui_ui.TRIP.trip_hint)) lv_label_set_text(aidogui_ui.TRIP.trip_hint, text);
    if (alive(aidogui_ui.SETTINGS.settings_hint)) lv_label_set_text(aidogui_ui.SETTINGS.settings_hint, text);

    /* The 12 px bar clips the descenders of an 8 px line (the design was
     * authored from the reference's 5 px hints, which LVGL cannot render).
     * Grow the bar by two pixels at the top and keep the text inside it. */
    lv_obj_t * bars[3] = {
        aidogui_ui.RIDE.ride_hb,
        aidogui_ui.TRIP.trip_hb,
        aidogui_ui.SETTINGS.settings_hb
    };
    for (int i = 0; i < 3; ++i) {
        if (!alive(bars[i])) continue;
        if (lv_obj_get_y(bars[i]) != 106) {
            lv_obj_set_pos(bars[i], 0, 106);
            lv_obj_set_size(bars[i], 160, 14);
        }
    }
    lv_obj_t * hints[3] = {
        aidogui_ui.RIDE.ride_hint,
        aidogui_ui.TRIP.trip_hint,
        aidogui_ui.SETTINGS.settings_hint
    };
    for (int i = 0; i < 3; ++i) {
        if (!alive(hints[i])) continue;
        if (lv_obj_get_y(hints[i]) != 107) {
            lv_obj_set_pos(hints[i], 0, 107);
            lv_obj_set_size(hints[i], 160, 12);
        }
    }
}

/* Edit affordance: while a row is being adjusted the reference turns it
 * yellow. The generated menu code paints a light value chip instead; the
 * project's own style wins because this hook runs after the bindings. */
static void settings_edit_apply(const app_model_t * m)
{
    if (m->screen != APP_SCREEN_SETTINGS) return;

    lv_obj_t * frame = aidogui_ui.SETTINGS.frame;
    if (alive(frame)) {
        lv_obj_set_style_border_color(
            frame, lv_color_hex(m->adjust_settings ? 0xffd54f : 0x00d4ff), LV_PART_MAIN);
    }

    lv_obj_t * values[3] = {
        aidogui_ui.SETTINGS.lbl_backlight_v,
        aidogui_ui.SETTINGS.lbl_units_v,
        aidogui_ui.SETTINGS.lbl_clock_v
    };
    for (int i = 0; i < 3; ++i) {
        if (!alive(values[i])) continue;
        bool active = m->adjust_settings && i == m->focus_settings;
        lv_obj_set_style_bg_opa(values[i], LV_OPA_TRANSP, LV_PART_MAIN);
        lv_obj_set_style_text_color(
            values[i], lv_color_hex(active ? 0xffd54f : 0xe6edf5), LV_PART_MAIN);
    }
}

/* ------------------------------------------------------------- the contract */

void view_apply_user(const app_model_t * m)
{
    if (!m) return;

    if (!s_tick) {
        s_tick = lv_timer_create(tick_cb, TICK_MS, NULL);
    }

    gauge_apply(m);
    speed_text_apply(m);
    rpm_apply(m);
    clock_apply(m);
    hint_apply(m);
    settings_edit_apply(m);
    dimmer_apply(m);
}
