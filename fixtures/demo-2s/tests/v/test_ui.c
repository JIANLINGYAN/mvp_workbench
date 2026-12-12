#include "lvgl.h"
#include "aiui.h"
#include "aiui/contract_gen.h"
#include "ui_runtime.h"
#include "ui_screens.h"
#include "app.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

lv_display_t *aiui_test_display(int w, int h);

int main(void)
{
    lv_display_t *disp = aiui_test_display(480, 480);
    aiui_app_init();
    aiui_ui_create(disp);
    int ns = 0, nb = 0;
    const aiui_screen_def *screens = aiui_project_screens(&ns);
    const aiui_bind *binds = aiui_project_binds(&nb);
    for (int s = 0; s < ns; s++) {
        aiui_view_set_screen(aiui_ui_view(), s);
        aiui_ui_pump();
        for (int i = 0; i < nb; i++) {
            const aiui_bind *b = &binds[i];
            if (b->screen && b->screen[0] && strcmp(b->screen, screens[s].name) != 0) continue;
            if (b->kind == AIUI_BIND_CLICK_CMD) {
                aiui_ui_tap(b->widget);
                aiui_cmd c;
                while (aiui_pop_cmd(&c)) { }
            } else if (b->kind == AIUI_BIND_VALUE_EVENT || b->kind == AIUI_BIND_VALUE_CMD) {
                aiui_ui_set_value(b->widget, 1);
                aiui_event e;
                while (aiui_pop_event(&e)) { }
            }
        }
    }
    lv_mem_monitor_t before, after;
    lv_mem_monitor(&before);
    for (int i = 0; i < 200; i++) { aiui_view_set_screen(aiui_ui_view(), i % ns); aiui_ui_pump(); }
    lv_mem_monitor(&after);
    printf("screens=%d binds=%d heap free before=%u after=%u\n", ns, nb, (unsigned)before.free_size, (unsigned)after.free_size);
    assert(after.free_size + 4096 >= before.free_size);
    aiui_ui_destroy();
    puts("ui OK");
    return 0;
}
