/* Native human acceptance app: device on the left, IO panel on the right.
 *
 * One SDL window, one LVGL display.  The generated device screens are parented
 * into the left viewport; the right side is the interaction-derived panel.
 */
#include <SDL2/SDL.h>
#include <stdio.h>
#include <string.h>

#include "lvgl.h"
#include "aiui.h"
#include "port_sdl.h"
#include "png_write.h"
#include "review_panel.h"
#include "sim_app.h"
#include "ui_runtime.h"

#define PANEL_WIDTH 360
#define REVIEW_MARGIN 12
#define REVIEW_BOTTOM_MARGIN 32
#define REVIEW_MIN_HEIGHT 600

static const sim_app_t *APP;
static int running = 1;

static int quit_watch(void *userdata, SDL_Event *event)
{
    (void)userdata;
    if (event->type == SDL_QUIT) running = 0;
    return 1;
}

int main(int argc, char **argv)
{
    int selftest = 0;
    const char *shot = NULL;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--selftest") == 0) selftest = 1;
        else if (strcmp(argv[i], "--shot") == 0 && i + 1 < argc) shot = argv[++i];
    }
    APP = sim_app();
    if (!APP) {
        fprintf(stderr, "sim_app() returned NULL\n");
        return 1;
    }

    lv_init();
    /* Do not lock the window to the device size: a native review window must
     * be resizable, and the panel needs vertical scrolling for long forms. */
    int width = APP->width + PANEL_WIDTH + REVIEW_MARGIN * 3;
    int height = (APP->height > REVIEW_MIN_HEIGHT ? APP->height : REVIEW_MIN_HEIGHT)
                 + REVIEW_MARGIN + REVIEW_BOTTOM_MARGIN;
    lv_display_t *disp = port_sdl_init(width, height, APP->title);
    if (!disp) return 1;
    port_sdl_set_resizeable(disp, true);
    port_sdl_set_min_size(disp, APP->width + PANEL_WIDTH / 2, 320);
    SDL_AddEventWatch(quit_watch, NULL);

    lv_obj_t *screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x0B0A08), 0);
    lv_obj_set_style_bg_opa(screen, 255, 0);
    lv_obj_set_flex_flow(screen, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(screen, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START);
    lv_obj_set_style_pad_top(screen, REVIEW_MARGIN, 0);
    lv_obj_set_style_pad_left(screen, REVIEW_MARGIN, 0);
    lv_obj_set_style_pad_right(screen, REVIEW_MARGIN, 0);
    lv_obj_set_style_pad_bottom(screen, REVIEW_BOTTOM_MARGIN, 0);
    lv_obj_set_style_pad_column(screen, REVIEW_MARGIN, 0);
    lv_obj_add_flag(screen, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_scrollbar_mode(screen, LV_SCROLLBAR_MODE_AUTO);

    lv_obj_t *device = lv_obj_create(screen);
    lv_obj_remove_flag(device, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_size(device, APP->width, APP->height);
    lv_obj_set_style_bg_color(device, lv_color_hex(0x000000), 0);
    lv_obj_set_style_bg_opa(device, 255, 0);
    lv_obj_set_style_border_width(device, 0, 0);
    lv_obj_set_style_radius(device, 0, 0);
    lv_obj_set_style_pad_all(device, 0, 0);

    lv_obj_t *panel = lv_obj_create(screen);
    lv_obj_set_width(panel, PANEL_WIDTH);
    lv_obj_set_height(panel, LV_PCT(100));
    lv_obj_set_style_border_width(panel, 0, 0);
    lv_obj_set_style_border_side(panel, LV_BORDER_SIDE_LEFT, 0);
    lv_obj_set_style_border_width(panel, 1, 0);
    lv_obj_set_style_border_color(panel, lv_color_hex(0x332D24), 0);
    lv_obj_set_style_radius(panel, 0, 0);
    lv_obj_set_style_pad_all(panel, 0, 0);

    aiui_ui_set_viewport(device);
    if (!APP->init) {
        fprintf(stderr, "sim_app has no init\n");
        return 1;
    }
    APP->init(disp);
    review_panel_create(panel, APP);
    if (shot) {
        lv_refr_now(disp);
        lv_obj_t *scr = lv_screen_active();
        lv_draw_buf_t *buf = lv_snapshot_take(scr, LV_COLOR_FORMAT_ARGB8888);
        if (!buf) return 1;
        char err[128] = { 0 };
        bool ok = mvp_png_write_rgba(shot, (int)buf->header.w, (int)buf->header.h,
                                     buf->data, (int)buf->header.stride, true, err, sizeof(err));
        lv_draw_buf_destroy(buf);
        printf("review shot: %s\n", ok ? shot : err);
        return ok ? 0 : 1;
    }

    if (selftest) {
        int rc = review_panel_selftest(APP);
        printf("review selftest: %s\n", rc == 0 ? "ok" : "failed");
        return rc;
    }

    while (running) {
        if (APP->tick) APP->tick();
        else lv_timer_handler();
        SDL_Delay(5);
    }
    SDL_DelEventWatch(quit_watch, NULL);
    return 0;
}
