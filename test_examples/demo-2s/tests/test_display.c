#include "lvgl.h"
#include <stdlib.h>

static void aiui_test_flush(lv_display_t *d, const lv_area_t *a, uint8_t *px) { (void)a; (void)px; lv_display_flush_ready(d); }
lv_display_t *aiui_test_display(int w, int h)
{
    lv_init();
    lv_display_t *d = lv_display_create(w, h);
    uint32_t *buf = malloc((size_t)w * h * 4);
    lv_display_set_buffers(d, buf, NULL, (uint32_t)(w * h * 4), LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(d, aiui_test_flush);
    return d;
}
