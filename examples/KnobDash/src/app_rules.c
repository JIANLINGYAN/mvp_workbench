/* KnobDash: the M side. Pure C, no LVGL.
 *
 * A 3-screen knob dashboard (RIDE / TRIP / SETTINGS) with an encoder and a
 * push/back key. This is the only place that knows what the numbers mean. */
#include <stdio.h>
#include <string.h>

#include "aiui.h"
#include "aiui/contract_gen.h"

typedef struct {
    int32_t screen;      /* 0 RIDE, 1 TRIP, 2 SETTINGS */
    int32_t speed;
    int32_t gear;
    int32_t rpm;
    int32_t fuel;
    int32_t backlight;
    int32_t units;       /* 0 km/h, 1 mph */
    int32_t clock_fmt;   /* 0 24h, 1 12h */
    int32_t focus;       /* settings row */
    int32_t trip_dist;   /* metres */
    int32_t trip_mm;
    int32_t trip_time;   /* seconds */
    int32_t trip_ms;
    int32_t avg_speed;
    int32_t fuel_used;   /* x10 */
    int32_t sim_ms;
} knobdash;

static knobdash m;

static void pub_all(void)
{
    aiui_pub_i(AIUI_SUBJ_SCREEN, m.screen);
    aiui_pub_i(AIUI_SUBJ_SPEED, m.speed);
    aiui_pub_i(AIUI_SUBJ_GEAR, m.gear);
    aiui_pub_i(AIUI_SUBJ_RPM, m.rpm);
    aiui_pub_i(AIUI_SUBJ_FUEL, m.fuel);
    aiui_pub_i(AIUI_SUBJ_BACKLIGHT, m.backlight);
    aiui_pub_i(AIUI_SUBJ_UNITS, m.units);
    aiui_pub_i(AIUI_SUBJ_CLOCK_FMT, m.clock_fmt);
    aiui_pub_i(AIUI_SUBJ_FOCUS, m.focus);
    aiui_pub_i(AIUI_SUBJ_TRIP_DIST, m.trip_dist);
    aiui_pub_i(AIUI_SUBJ_TRIP_TIME, m.trip_time);
    aiui_pub_i(AIUI_SUBJ_AVG_SPEED, m.avg_speed);
    aiui_pub_i(AIUI_SUBJ_FUEL_USED, m.fuel_used);
}

void app_init(void)
{
    memset(&m, 0, sizeof(m));
    m.screen = 0;
    m.speed = 0;
    m.gear = 0;
    m.rpm = 1;
    m.fuel = 78;
    m.backlight = 80;
    m.units = 0;
    m.clock_fmt = 0;
    m.focus = 0;
    aiui_pub_s(AIUI_SUBJ_CLOCK_TEXT, "08:42");
    aiui_pub_s(AIUI_SUBJ_TEMP_TEXT, "18 C");
    pub_all();
}

static void toggle_focused(void)
{
    if (m.focus == 0) {
        m.backlight = (m.backlight >= 100) ? 25 : (m.backlight + 25 > 100 ? 100 : m.backlight + 25);
        aiui_pub_i(AIUI_SUBJ_BACKLIGHT, m.backlight);
    } else if (m.focus == 1) {
        m.units = !m.units;
        aiui_pub_i(AIUI_SUBJ_UNITS, m.units);
    } else {
        m.clock_fmt = !m.clock_fmt;
        aiui_pub_i(AIUI_SUBJ_CLOCK_FMT, m.clock_fmt);
    }
}

void app_on_cmd(const aiui_cmd *c)
{
    switch (c->id) {
    case AIUI_CMD_UP:
    case AIUI_CMD_DOWN:
        if (m.screen == 2) {
            m.focus = (m.focus + 1) % 3;
            aiui_pub_i(AIUI_SUBJ_FOCUS, m.focus);
        } else {
            m.screen = (m.screen == 0) ? 1 : 0;
            aiui_pub_i(AIUI_SUBJ_SCREEN, m.screen);
        }
        break;

    case AIUI_CMD_PUSH:
        if (m.screen != 2) {
            m.screen = 2;
            m.focus = 0;
            aiui_pub_i(AIUI_SUBJ_SCREEN, m.screen);
            aiui_pub_i(AIUI_SUBJ_FOCUS, m.focus);
        } else {
            toggle_focused();
        }
        break;

    case AIUI_CMD_BACK:
        m.screen = 0;
        aiui_pub_i(AIUI_SUBJ_SCREEN, m.screen);
        break;

    default:
        break;
    }
}

/* Deterministic drive cycle so the demo and the tests see the same numbers. */
void app_on_event(const aiui_event *e)
{
    if (e->id != AIUI_EV_TICK) return;
    int32_t dt = e->arg > 0 ? e->arg : 16;
    m.sim_ms += dt;

    int phase = (m.sim_ms / 100) % 120;           /* 12 s triangle */
    m.speed = 40 + (phase < 60 ? phase : 120 - phase);
    m.rpm = m.speed / 18;
    if (m.rpm > 7) m.rpm = 7;

    m.trip_mm += m.speed * dt * 10 / 36;          /* mm: 60 km/h * 50 ms -> 833 mm */
    m.trip_dist = m.trip_mm / 1000;               /* metres */
    m.trip_ms += dt;
    m.trip_time = m.trip_ms / 1000;
    m.avg_speed = (m.avg_speed * 3 + m.speed) / 4;
    if ((m.sim_ms / 2000) != ((m.sim_ms - dt) / 2000) && m.fuel > 0) m.fuel--;
    m.fuel_used = 52 + m.trip_dist / 300;         /* x10 L */

    aiui_pub_i(AIUI_SUBJ_SPEED, m.speed);
    aiui_pub_i(AIUI_SUBJ_RPM, m.rpm);
    aiui_pub_i(AIUI_SUBJ_FUEL, m.fuel);
    aiui_pub_i(AIUI_SUBJ_TRIP_DIST, m.trip_dist);
    aiui_pub_i(AIUI_SUBJ_TRIP_TIME, m.trip_time);
    aiui_pub_i(AIUI_SUBJ_AVG_SPEED, m.avg_speed);
    aiui_pub_i(AIUI_SUBJ_FUEL_USED, m.fuel_used);

    /* gear follows speed, like a simple gearbox */
    int32_t g = m.speed < 20 ? 1 : m.speed / 25 + 1;
    if (g > 5) g = 5;
    if (g != m.gear) {
        m.gear = g;
        aiui_pub_i(AIUI_SUBJ_GEAR, m.gear);
    }
}

void app_tick(void)
{
    aiui_cmd c;
    aiui_event e;
    while (aiui_pop_cmd(&c)) app_on_cmd(&c);
    while (aiui_pop_event(&e)) app_on_event(&e);
}
