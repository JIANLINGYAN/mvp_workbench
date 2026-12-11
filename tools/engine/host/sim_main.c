/* Generic SDL simulator for the aiui middleware.
 *
 * The window and the input device are the only platform-specific parts. The
 * page (examples/KnobDash) and the middleware are linked unchanged, which is
 * the point: the same UI runs headless in CI (knobdash_sim demo) and in an SDL
 * window here.
 *
 * Keys:
 *   Left / Up      -> UP      (encoder turn)
 *   Right / Down   -> DOWN
 *   Enter / Space  -> PUSH
 *   Backspace      -> BACK
 *   S              -> snapshot the active screen to build/sim_shot.png
 *   Esc / Q        -> quit
 */
#include <SDL2/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "aiui.h"
#include "aiui/contract_gen.h"
#include "aiui/lvgl_view.h"
#include "app_rules.h"
#include "lvgl.h"
#include "png_write.h"
#include "port_sdl.h"
#include "ui_knobdash.h"

#define WIN_W 160
#define WIN_H 120

static aiui_view *g_view;

static void post_cmd(aiui_id id)
{
    aiui_post_cmd(id, 0);
    app_tick();
}

static void snapshot(const char *path)
{
    lv_obj_t *scr = aiui_view_active_screen(g_view);
    lv_draw_buf_t *buf = lv_snapshot_take(scr, LV_COLOR_FORMAT_ARGB8888);
    if (!buf) {
        fprintf(stderr, "snapshot failed\n");
        return;
    }
    char err[128] = { 0 };
    if (!mvp_png_write_rgba(path, (int)buf->header.w, (int)buf->header.h,
                            buf->data, (int)buf->header.stride, true,
                            err, sizeof(err))) {
        fprintf(stderr, "png write failed: %s\n", err);
    } else {
        printf("snapshot: %s\n", path);
    }
    lv_draw_buf_destroy(buf);
}

int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;

    lv_init();
    lv_display_t *disp = port_sdl_init(WIN_W, WIN_H, "KnobDash - aiui sim");
    if (!disp) return 1;

    aiui_bus_init();
    app_init();
    g_view = knobdash_ui_create_on(disp);
    if (!g_view) {
        fprintf(stderr, "could not create the view\n");
        return 1;
    }

    unsigned char prev[SDL_NUM_SCANCODES];
    memset(prev, 0, sizeof(prev));
    int running = 1;

    while (running) {
        SDL_Event ev;
        while (SDL_PollEvent(&ev)) {
            if (ev.type == SDL_QUIT) running = 0;
        }

        const Uint8 *keys = SDL_GetKeyboardState(NULL);
#define EDGE(sc) (keys[sc] && !prev[sc])
        if (EDGE(SDL_SCANCODE_ESCAPE) || EDGE(SDL_SCANCODE_Q)) running = 0;
        if (EDGE(SDL_SCANCODE_LEFT) || EDGE(SDL_SCANCODE_UP)) post_cmd(AIUI_CMD_UP);
        if (EDGE(SDL_SCANCODE_RIGHT) || EDGE(SDL_SCANCODE_DOWN)) post_cmd(AIUI_CMD_DOWN);
        if (EDGE(SDL_SCANCODE_RETURN) || EDGE(SDL_SCANCODE_SPACE)) post_cmd(AIUI_CMD_PUSH);
        if (EDGE(SDL_SCANCODE_BACKSPACE)) post_cmd(AIUI_CMD_BACK);
        if (EDGE(SDL_SCANCODE_S)) snapshot("build/sim_shot.png");
        memcpy(prev, keys, sizeof(prev));
#undef EDGE

        aiui_view_pump(g_view);
        SDL_Delay(5);
    }

    aiui_view_destroy(g_view);
    g_view = NULL;
    return 0;
}
