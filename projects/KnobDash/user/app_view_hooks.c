/* USER CODE - the generator creates this file once and never touches it again.
 *
 * KnobDash view layer: runtime-only behaviour.
 *
 * Static look (layout, arc range/angles, knob-less ring, fonts, colours, hint
 * bar size) lives in the design file and is emitted into ui/. This hook only
 * owns what a static canvas cannot show:
 *
 *   - speed easing toward a drifting target (arc value + indicator colour),
 *   - gear + rpm bars follow the speed,
 *   - status-bar clock (24h / 12h),
 *   - backlight dim overlay,
 *   - settings edit affordance colours,
 *   - contextual hint text.
 *
 * =====================================================================
 *  PORTING NOTE - DEMO CODE, SAFE TO DELETE
 * =====================================================================
 * The sections marked [DEMO] below exist only to make the example move on a
 * bench. A real product replaces them with its own signals:
 *
 *   [DEMO] speed/gear/rpm simulation  -> drive m->speed etc. from CAN/sensor
 *   [DEMO] wall-clock status bar      -> feed your RTC, or delete clock_apply()
 *   [DEMO] backlight dim overlay      -> map your LCD backlight PWM instead
 *
 * Everything in a [DEMO] block is guarded by MVP_KNOBDASH_DEMO (default 1).
 * Build with -DMVP_KNOBDASH_DEMO=0 to drop the simulation, the wall clock and
 * the software dimmer in one switch; the display binds and the menu keep
 * working, they simply stop animating.
 * =====================================================================
 *
 * All of it runs in the View layer, so it may touch LVGL objects and ui.h;
 * the Model stays pure C. The timer writes the Model and then asks the
 * Presenter's view bridge to re-apply every display bind, so model -> widget
 * stays one-way: the timer never caches widget state.
 */
#include "app_view_hooks.h"
#include "ui.h"

/* Demo switch: 1 = bench animation, 0 = product build (no simulation,
 * no wall clock, no software dimming).
 *
 * The value comes from the generated mvp_config.h, which the IO console can
 * flip (io.json -> demo.simulation) and then rebuild the project. */
#include "mvp_config.h"
#ifndef MVP_DEMO_SIMULATION
#  define MVP_DEMO_SIMULATION 1
#endif
#define MVP_KNOBDASH_DEMO MVP_DEMO_SIMULATION

#if MVP_KNOBDASH_DEMO
#  include <math.h>
#  include <time.h>
#endif
#include <stdio.h>

/* app_view_api.h lives in the runtime layer; the user block only needs the
 * one pure-C entry point, so it is declared here instead of pulling the
 * runtime include path into the project. */
void mvp_view_refresh(const app_model_t * m);

#define TICK_MS 200

static lv_timer_t * s_tick;
static lv_obj_t * s_dim;          /* backlight dimmer over the whole screen */
static double s_speed;            /* eased speed, km/h */
static double s_target = 58.0;    /* where the simulation is heading */
/* The simulator drives speed/gear/rpm at TICK_MS. Writing those fields marks
 * the model dirty, and every dirty write must not repaint the whole tree: the
 * EEZ preview and the SDL host both re-run the Flow on change, so an
 * unconditional refresh per tick turned into a repaint storm (and, together
 * with a load-time navigation loop, filled the execution queue). Repaint only
 * when a value the UI actually shows has changed. */
static int s_last_speed = -1;
static int s_last_gear = -1;
static int s_last_rpm = -1;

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

/* [DEMO] Wall clock in the status bar (24h / 12h per the model).
 * Replace with your RTC feed, or build with -DMVP_KNOBDASH_DEMO=0 to drop it. */
#if MVP_KNOBDASH_DEMO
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

    if (alive(mvp_ui.RIDE.ride_time)) lv_label_set_text(mvp_ui.RIDE.ride_time, text);
    if (alive(mvp_ui.TRIP.trip_time)) lv_label_set_text(mvp_ui.TRIP.trip_time, text);
    if (alive(mvp_ui.SETTINGS.settings_time)) lv_label_set_text(mvp_ui.SETTINGS.settings_time, text);
}
#else
static void clock_apply(const app_model_t * m) { (void)m; }
#endif

/* [DEMO] Software backlight: a black overlay on the top layer, 10..100 %.
 * On a board drive the LCD backlight PWM instead; disabled together with the
 * rest of the bench code (-DMVP_KNOBDASH_DEMO=0). */
#if MVP_KNOBDASH_DEMO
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

#else
static void dimmer_apply(const app_model_t * m) { (void)m; }
#endif

/* RPM bars: 0..5 lit, the top two turn red (reference: i >= 3 is "hot"). */
static void rpm_apply(const app_model_t * m)
{
    lv_obj_t * bars[5] = {
        mvp_ui.RIDE.rpm0, mvp_ui.RIDE.rpm1, mvp_ui.RIDE.rpm2,
        mvp_ui.RIDE.rpm3, mvp_ui.RIDE.rpm4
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
    if (!alive(mvp_ui.RIDE.lbl_speed)) return;
    if (m->units == 1) {
        char text[8];
        snprintf(text, sizeof(text), "%d", (int)(m->speed / 1.609344 + 0.5));
        lv_label_set_text(mvp_ui.RIDE.lbl_speed, text);
        if (alive(mvp_ui.RIDE.lbl_unit)) lv_label_set_text(mvp_ui.RIDE.lbl_unit, "mph");
    } else if (alive(mvp_ui.RIDE.lbl_unit)) {
        lv_label_set_text(mvp_ui.RIDE.lbl_unit, "km/h");
    }
}

/* Live needle: value + indicator colour only. Range/angles/knob-off come from
 * the design / generated ui_RIDE.c. */
static void gauge_apply(const app_model_t * m)
{
    lv_obj_t * arc = mvp_ui.RIDE.arc_gauge;
    if (!alive(arc)) return;

    int value = m->speed;
    if (value < 0) value = 0;
    if (value > 140) value = 140;
    lv_arc_set_value(arc, value);
    lv_obj_set_style_arc_color(arc, speed_color(value / 140.0), LV_PART_INDICATOR);
}

/* --------------------------------------------------------------- the tick */

/* [DEMO] Speed/gear/rpm simulation: eases toward a drifting target so the
 * bench shows a live cluster. A product feeds m->speed / m->gear / m->rpm
 * from CAN or a sensor callback instead and never creates this timer.
 * Build with -DMVP_KNOBDASH_DEMO=0 to remove it entirely. */
#if MVP_KNOBDASH_DEMO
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

    /* Only the visible values matter: a tick that changes nothing must not
     * trigger a repaint (or a Flow re-run in the preview). */
    if (speed == s_last_speed && gear == s_last_gear && lit == s_last_rpm) {
        return;
    }
    s_last_speed = speed;
    s_last_gear = gear;
    s_last_rpm = lit;

    /* The Model changed, so let the normal refresh path repaint the bindings. */
    mvp_view_refresh(m);
}
#endif /* MVP_KNOBDASH_DEMO */

/* The hint bar has 160 px and the smallest built-in font is 8 px, so the
 * reference's 5 px hints do not fit verbatim. Keep one line per state. */
static void hint_apply(const app_model_t * m)
{
    const char * text = "ROTATE: PAGE   ENTER: SETTINGS";
    if (m->screen == APP_SCREEN_SETTINGS) {
        text = m->adjust_settings ? "ROTATE:ADJ  ENTER:OK  ESC:BACK"
                                  : "ROTATE:SEL  ENTER:EDIT  ESC:BACK";
    }
    if (alive(mvp_ui.RIDE.ride_hint)) lv_label_set_text(mvp_ui.RIDE.ride_hint, text);
    if (alive(mvp_ui.TRIP.trip_hint)) lv_label_set_text(mvp_ui.TRIP.trip_hint, text);
    if (alive(mvp_ui.SETTINGS.settings_hint)) lv_label_set_text(mvp_ui.SETTINGS.settings_hint, text);
}

/* Edit affordance: while a row is being adjusted the reference turns it
 * yellow. The generated menu code paints a light value chip instead; the
 * project's own style wins because this hook runs after the bindings. */
static void settings_edit_apply(const app_model_t * m)
{
    if (m->screen != APP_SCREEN_SETTINGS) return;

    lv_obj_t * frame = mvp_ui.SETTINGS.frame;
    if (alive(frame)) {
        lv_obj_set_style_border_color(
            frame, lv_color_hex(m->adjust_settings ? 0xffd54f : 0x00d4ff), LV_PART_MAIN);
    }

    lv_obj_t * values[3] = {
        mvp_ui.SETTINGS.lbl_backlight_v,
        mvp_ui.SETTINGS.lbl_units_v,
        mvp_ui.SETTINGS.lbl_clock_v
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

#if MVP_KNOBDASH_DEMO
    /* Bench only: start the speed simulation once. */
    if (!s_tick) {
        s_tick = lv_timer_create(tick_cb, TICK_MS, NULL);
    }
#endif

    gauge_apply(m);
    speed_text_apply(m);
    rpm_apply(m);
    clock_apply(m);
    hint_apply(m);
    settings_edit_apply(m);
    dimmer_apply(m);
}
