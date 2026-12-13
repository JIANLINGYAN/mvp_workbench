#include <SDL2/SDL.h>
#include "lvgl.h"
#include "aiui.h"
#include "aiui/contract_gen.h"
#include "aiui/lvgl_view.h"
#include "app.h"
#include "ui_runtime.h"
#include "port_sdl.h"
#include <stdio.h>
#include <stdlib.h>

static void push_mouse(uint32_t wid, uint32_t type, int x, int y)
{
    SDL_Event ev;
    SDL_zero(ev);
    ev.type = type;
    ev.button.windowID = wid;
    ev.button.which = 0;
    ev.button.button = SDL_BUTTON_LEFT;
    ev.button.state = (type == SDL_MOUSEBUTTONDOWN) ? SDL_PRESSED : SDL_RELEASED;
    ev.button.clicks = 1;
    ev.button.x = x;
    ev.button.y = y;
    ev.motion.x = x;
    ev.motion.y = y;
    SDL_PushEvent(&ev);
}

int main(void)
{
    SDL_setenv("SDL_VIDEODRIVER", "dummy", 1);
    lv_init();
    lv_display_t *disp = port_sdl_init(480, 480, "input-test");
    if (!disp) { printf("no display\n"); return 1; }
    aiui_app_init();
    aiui_ui_create(disp);
    aiui_app_tick();
    aiui_ui_pump();
    lv_obj_t *btn = aiui_view_obj(aiui_ui_view(), "btn_plus");
    if (!btn) { printf("btn_plus missing\n"); return 1; }
    lv_area_t a; lv_obj_get_coords(btn, &a);
    int x = (int)((a.x1 + a.x2) / 2), y = (int)((a.y1 + a.y2) / 2);
    SDL_Window *win = lv_sdl_window_get_window(disp);
    uint32_t wid = SDL_GetWindowID(win);
    aiui_state st; aiui_latest(AIUI_SUBJ_TARGET_C, &st); int before = st.v.i;
    push_mouse(wid, SDL_MOUSEBUTTONDOWN, x, y);
    SDL_Delay(15);
    aiui_app_tick(); aiui_ui_pump();
    push_mouse(wid, SDL_MOUSEBUTTONUP, x, y);
    SDL_Delay(15);
    for (int i = 0; i < 20; i++) { aiui_app_tick(); aiui_ui_pump(); SDL_Delay(5); }
    aiui_latest(AIUI_SUBJ_TARGET_C, &st); int after = st.v.i;
    printf("input: btn_plus %d,%d before=%d after=%d\n", x, y, before, after);
    return after == before + 1 ? 0 : 1;
}
