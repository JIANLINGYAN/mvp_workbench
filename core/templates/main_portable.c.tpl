/**
 * Portable drop-in example for @PROJECT@.
 *
 * No SDL, no pipes, no workbench host. Shows the 3-step integration:
 *   lv_init() + display stub -> mvp_init() -> timer loop (lv + mvp_tick).
 *
 * Scripted mode (for tools/verify-portable.ps1):
 *   argv[1] = path to a script with lines "CMD NAME"
 *   or set env MVP_PORTABLE_SCRIPT=<path>
 * Prints STATE lines and exits 0 when the script finishes.
 *
 * Hardware map example (integrator):
 *   encoder CW  -> mvp_send_cmd(MVP_CMD_UP);
 *   encoder CCW -> mvp_send_cmd(MVP_CMD_DOWN);
 *   button push -> mvp_send_cmd(MVP_CMD_PUSH);
 */
#include "mvp_app.h"
#include "mvp_config.h"

#include "lvgl.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "mvp_str.h"
#include <ctype.h>

#ifndef SCREEN_WIDTH
#define SCREEN_WIDTH @WIDTH@
#endif
#ifndef SCREEN_HEIGHT
#define SCREEN_HEIGHT @HEIGHT@
#endif

#if LV_COLOR_DEPTH == 32
#define PORTABLE_PX_SIZE 4
#elif LV_COLOR_DEPTH == 24
#define PORTABLE_PX_SIZE 3
#else
#define PORTABLE_PX_SIZE 2
#endif

static uint8_t g_fb[SCREEN_WIDTH * SCREEN_HEIGHT * PORTABLE_PX_SIZE];
static uint32_t g_tick_ms = 0;

static uint32_t portable_tick_cb(void)
{
    return g_tick_ms;
}

static void portable_flush_cb(lv_display_t * disp, const lv_area_t * area, uint8_t * px_map)
{
    (void)area;
    (void)px_map;
    lv_display_flush_ready(disp);
}

static lv_display_t * portable_display_init(void)
{
    lv_display_t * disp = lv_display_create(SCREEN_WIDTH, SCREEN_HEIGHT);
    lv_display_set_buffers(disp, g_fb, NULL, sizeof(g_fb), LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(disp, portable_flush_cb);
    return disp;
}

static char * trim(char * s)
{
    while (*s && isspace((unsigned char)*s)) ++s;
    if (!*s) return s;
    char * e = s + strlen(s) - 1;
    while (e > s && isspace((unsigned char)*e)) *e-- = 0;
    return s;
}

static bool starts_with_ci(const char * s, const char * prefix)
{
    for (; *prefix; ++s, ++prefix) {
        if (!*s) return false;
        if (tolower((unsigned char)*s) != tolower((unsigned char)*prefix)) return false;
    }
    return true;
}

static mvp_cmd_t cmd_from_name(const char * name)
{
    if (!name) return MVP_CMD_NONE;
@CMD_FROM_NAME@
    return MVP_CMD_NONE;
}

static const char * const g_var_names[] = {
@VAR_NAMES@
};

static void dump_state(void)
{
    printf("STATE screen=%s", mvp_screen_name(mvp_current_screen()));
    for (int i = 0; i < (int)MVP_VAR_COUNT && i < (int)(sizeof(g_var_names) / sizeof(g_var_names[0])); ++i) {
        if (g_var_names[i])
            printf(" %s=%d", g_var_names[i], (int)mvp_get_var((mvp_var_t)i));
    }
    printf("\n");
    fflush(stdout);
}

/* Advance a synthetic LVGL tick — no wall clock, safe headless. */
static void pump(uint32_t ms)
{
    for (uint32_t t = 0; t < ms; t += 5) {
        g_tick_ms += 5;
        lv_timer_handler();
        mvp_tick(g_tick_ms);
    }
}

static int run_script(const char * path)
{
    FILE * f = fopen(path, "r");
    if (!f) {
        fprintf(stderr, "cannot open script: %s\n", path);
        return 2;
    }
    dump_state();
    char line[256];
    while (fgets(line, sizeof(line), f)) {
        char * p = trim(line);
        if (!*p || *p == '#') continue;
        if (starts_with_ci(p, "CMD ")) {
            mvp_cmd_t cmd = cmd_from_name(trim(p + 4));
            if (cmd == MVP_CMD_NONE) {
                fprintf(stderr, "unknown cmd: %s\n", p + 4);
                fclose(f);
                return 3;
            }
            mvp_send_cmd(cmd);
            pump(50);
            dump_state();
        }
    }
    fclose(f);
    return 0;
}

int main(int argc, char ** argv)
{
    const char * script = NULL;
    if (argc >= 2 && argv[1] && argv[1][0]) script = argv[1];
    if (!script) script = getenv("MVP_PORTABLE_SCRIPT");

    lv_init();
    lv_tick_set_cb(portable_tick_cb);
    if (!portable_display_init()) {
        fprintf(stderr, "display init failed\n");
        return 1;
    }
    mvp_init();
    pump(20);

    if (script)
        return run_script(script);

    pump(200);
    dump_state();
    return 0;
}
