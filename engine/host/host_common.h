#ifndef HOST_COMMON_H
#define HOST_COMMON_H

#include <stdio.h>
#include <stdlib.h>
#include "lvgl.h"
#include "ui.h"
#include "port_sdl.h"
#include "app_presenter.h"
#include "app_nav.h"
#include "app_view_api.h"
#include "view_apply.h"
#include "app_view.h"
#if defined(__has_include)
#  if __has_include("app_io_table.h")
#    include "app_io_table.h"
#    define HOST_HAVE_IO_TABLE 1
#  endif
#  if __has_include("io_view.h")
#    include "io_view.h"
#    define HOST_HAVE_IO_VIEW 1
#  endif
#endif
/* Keep our own main(); do not let SDL.h rename it to SDL_main (WinMain trap on MinGW). */
#ifndef SDL_MAIN_HANDLED
#define SDL_MAIN_HANDLED
#endif
#include <SDL2/SDL.h>

static inline lv_display_t * host_boot(const char * title)
{
    lv_init();
    lv_display_t * disp = port_sdl_init(SCREEN_WIDTH, SCREEN_HEIGHT, title);
    if (!disp) return NULL;
    mvp_ui_init(); /* custom_init → presenter_init + nav_bootstrap + view_bind */
#ifdef HOST_HAVE_IO_TABLE
    app_io_init(); /* io.json declared defaults */
#endif
    view_apply(app_model_get());
#ifdef HOST_HAVE_IO_VIEW
    io_view_apply(mvp_view_ui(), app_model_get()); /* widget bindings, first paint */
#endif
    mvp_view_refresh(app_model_get()); /* generated display binds + user hook */
    return disp;
}

/* Apply a SET line: write the model field, then repaint.
 *
 * The Model must not know about the View, so the two steps are joined here -
 * the host owns the composition. Without the refresh a SET was invisible: in
 * this app only the demo timer used to call mvp_view_refresh() periodically,
 * so switching the bench simulation off froze the screen even though the model
 * was being updated correctly.
 *
 * Returns false when the field name is unknown. */
static inline bool host_set_field(const char * name, const char * raw)
{
    bool ok = false;
#ifdef HOST_HAVE_IO_TABLE
    ok = app_io_set_str_name(name, raw);
    if (!ok) ok = app_io_set_name(name, atof(raw));
#else
    (void)name;
    (void)raw;
#endif
    if (ok) {
        mvp_view_refresh(app_model_get()); /* bindings + the project's user hook */
    }
    return ok;
}

static inline void host_tick_ms(uint32_t ms)
{
    uint32_t start = lv_tick_get();
    while (lv_tick_elaps(start) < ms) {
        uint32_t delay = lv_timer_handler();
        nav_process_deletes(); /* async deletions fired inside the handler */
        if (delay == 0) delay = 1;
        if (delay > 20) delay = 20;
        SDL_Delay(delay);
    }
    nav_process_deletes();
}

#endif
