/* KnobDash simulator: demo + both sides of the scenario tests, one binary. */
#include <stdio.h>
#include <string.h>

#include "aiui.h"
#include "aiui/contract_gen.h"
#include "app_rules.h"
#include "host/png_write.h"
#include "lvgl.h"
#include "ui_knobdash.h"

static aiui_view *g_view;

/* ------------------------------------------------------- V backend adapter */

static void be_init(void) { g_view = knobdash_ui_create(); }
static void be_pump(void) { aiui_view_pump(g_view); }
static const char *be_text(const char *w) { return aiui_view_text(g_view, w); }
static int32_t be_value(const char *w) { return aiui_view_value(g_view, w); }
static void be_tap(const char *w) { aiui_view_tap(g_view, w); }
static void be_set(const char *w, int32_t v) { aiui_view_set_value(g_view, w, v); }

static const aiui_backend VIEW_BE = {
    .name = "knobdash-lvgl",
    .init = be_init,
    .pump = be_pump,
    .text = be_text,
    .value = be_value,
    .tap = be_tap,
    .set_value = be_set,
};

static const aiui_app_hooks APP = { .init = app_init, .tick = app_tick };
static const aiui_report REPORT = { .out = aiui_report_stdout, .ctx = NULL };

/* ------------------------------------------------------------------- demo */

static bool shot(const char *path)
{
    lv_display_t *disp = aiui_view_display(g_view);
    lv_refr_now(disp);
    lv_obj_t *scr = aiui_view_active_screen(g_view);
    lv_draw_buf_t *buf = lv_snapshot_take(scr, LV_COLOR_FORMAT_ARGB8888);
    if (!buf) {
        fprintf(stderr, "snapshot failed: %s\n", path);
        return false;
    }
    char err[128] = { 0 };
    bool ok = mvp_png_write_rgba(path, (int)buf->header.w, (int)buf->header.h,
                                 buf->data, (int)buf->header.stride, true,
                                 err, sizeof(err));
    lv_draw_buf_destroy(buf);
    if (!ok) fprintf(stderr, "png write failed: %s (%s)\n", path, err);
    else printf("  shot %s\n", path);
    return ok;
}

static void pump(void) { aiui_view_pump(g_view); }

static void do_cmd(aiui_id id)
{
    aiui_post_cmd(id, 0);
    app_tick();
    pump();
}

static void do_tick(int32_t ms)
{
    aiui_post_event(AIUI_EV_TICK, ms);
    app_tick();
    pump();
}

static int run_demo(void)
{
    aiui_bus_init();
    app_init();
    g_view = knobdash_ui_create();
    if (!g_view) {
        fprintf(stderr, "could not create the view\n");
        return 1;
    }
    pump();

    printf("demo: RIDE at rest\n");
    shot("build/shots/01_ride.png");

    for (int i = 0; i < 40; i++) do_tick(50); /* 2 s of driving */
    printf("demo: RIDE at speed\n");
    shot("build/shots/02_ride_moving.png");

    do_cmd(AIUI_CMD_PUSH); /* -> SETTINGS */
    printf("demo: SETTINGS, row 0\n");
    shot("build/shots/03_settings.png");

    do_cmd(AIUI_CMD_DOWN); /* row 1 = units */
    do_cmd(AIUI_CMD_PUSH); /* switch to mph */
    printf("demo: SETTINGS, units toggled\n");
    shot("build/shots/04_settings_units.png");

    do_cmd(AIUI_CMD_DOWN); /* row 2 = clock */
    do_cmd(AIUI_CMD_PUSH); /* 24h -> 12h */
    printf("demo: SETTINGS, clock toggled\n");
    shot("build/shots/05_settings_clock.png");

    do_cmd(AIUI_CMD_BACK); /* -> RIDE */
    do_cmd(AIUI_CMD_UP);   /* -> TRIP */
    for (int i = 0; i < 120; i++) do_tick(50);
    printf("demo: TRIP after 6 s\n");
    shot("build/shots/06_trip.png");

    aiui_view_destroy(g_view);
    g_view = NULL;
    return 0;
}

/* ------------------------------------------------------------------- main */

int main(int argc, char **argv)
{
    const char *mode = (argc > 1) ? argv[1] : "demo";

    if (strcmp(mode, "test-m") == 0) {
        return aiui_run_m_file("scenario/knobdash.jsonl", &APP, &REPORT) ? 1 : 0;
    }
    if (strcmp(mode, "test-v") == 0) {
        return aiui_run_v_file("scenario/knobdash.jsonl", &VIEW_BE, &REPORT) ? 1 : 0;
    }
    if (strcmp(mode, "demo") == 0) {
        return run_demo();
    }
    fprintf(stderr, "usage: %s [demo|test-m|test-v]\n", argv[0]);
    return 2;
}
