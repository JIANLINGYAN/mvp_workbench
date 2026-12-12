#include "lvgl.h"
#include "aiui.h"
#include "aiui/contract_gen.h"
#include "ui_runtime.h"
#include "ui_screens.h"
#include "app.h"
#include <stdio.h>
#include <stdint.h>

lv_display_t *aiui_test_display(int w, int h);

static uint32_t rng = 0x12345678u;
static uint32_t next(void) { rng = rng * 1664525u + 1013904223u; return rng; }

int main(void)
{
    lv_display_t *disp = aiui_test_display(480, 480);
    aiui_app_init();
    aiui_ui_create(disp);
    const aiui_schema_t *s = aiui_schema();
    int ns = 0;
    aiui_project_screens(&ns);
    for (int i = 0; i < 10000; i++) {
        uint32_t r = next();
        switch (r & 3u) {
        case 0: aiui_post_cmd((aiui_id)(r % s->n_cmds), (int32_t)(r >> 8)); break;
        case 1: aiui_post_event((aiui_id)(r % s->n_events), (int32_t)(r >> 8)); break;
        case 2: if (ns > 1) aiui_view_set_screen(aiui_ui_view(), (int)(r % (uint32_t)ns)); break;
        default: aiui_pub_i((aiui_id)(r % s->n_subjects), (int32_t)(r >> 8)); break;
        }
        aiui_app_tick();
        aiui_ui_pump();
    }
    printf("fuzz ok, cmd_overflow=%u coalesced=%u\n", aiui_stat_cmd_overflow(), aiui_stat_coalesced());
    aiui_ui_destroy();
    return aiui_stat_cmd_overflow() == 0 ? 0 : 1;
}
