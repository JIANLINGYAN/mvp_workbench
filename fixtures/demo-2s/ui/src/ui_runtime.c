/* @generated from the approved prototype - do not edit */
#include "ui_runtime.h"
#include "ui_screens.h"
#include "aiui/contract_gen.h"
#include <string.h>

static aiui_view *g_view;
static lv_obj_t *g_viewport;
static const struct { const char *name; int index; } SCREEN_INDEX[] = {{"home", 0}, {"settings", 1}};
static const int SCREEN_COUNT = 2;

aiui_view *aiui_ui_create(lv_display_t *disp)
{
    int ns = 0, nb = 0;
    const aiui_screen_def *screens = aiui_project_screens(&ns);
    const aiui_bind *binds = aiui_project_binds(&nb);
    aiui_view_cfg cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.width = 480; cfg.height = 480;
    cfg.screens = screens; cfg.n_screens = ns;
    cfg.binds = binds; cfg.n_binds = nb;
    cfg.screen_subject = AIUI_SUBJ_SCREEN;
    cfg.screen_ready_event = AIUI_EV_SCREEN_READY;
    cfg.display = disp;
    cfg.viewport = g_viewport;
    g_view = aiui_view_create(&cfg);
    return g_view;
}
aiui_view *aiui_ui_create_in(lv_display_t *disp, lv_obj_t *viewport)
{
    g_viewport = viewport;
    return aiui_ui_create(disp);
}
void aiui_ui_set_viewport(lv_obj_t *viewport) { g_viewport = viewport; }
void aiui_ui_destroy(void) { aiui_view_destroy(g_view); g_view = NULL; }
void aiui_ui_pump(void) { aiui_view_pump(g_view); }
const char *aiui_ui_text(const char *w) { return aiui_view_text(g_view, w); }
int32_t aiui_ui_value(const char *w) { return aiui_view_value(g_view, w); }
void aiui_ui_tap(const char *w) { aiui_view_tap(g_view, w); }
void aiui_ui_set_value(const char *w, int32_t v) { aiui_view_set_value(g_view, w, v); }
int aiui_ui_screen(void) { return aiui_view_screen_index(g_view); }
int aiui_ui_screen_index(const char *name)
{
    for (int i = 0; i < SCREEN_COUNT; i++) if (strcmp(SCREEN_INDEX[i].name, name) == 0) return SCREEN_INDEX[i].index;
    return -1;
}
int aiui_ui_hit_test(int x, int y, char *name, size_t cap) { return aiui_view_hit_test(g_view, x, y, name, cap); }
aiui_view *aiui_ui_view(void) { return g_view; }

static void be_init(void) { if (g_view) aiui_ui_destroy(); aiui_ui_create(NULL); }
static void be_pump(void) { aiui_ui_pump(); }
static const char *be_text(const char *w) { return aiui_ui_text(w); }
static int32_t be_value(const char *w) { return aiui_ui_value(w); }
static void be_tap(const char *w) { aiui_ui_tap(w); }
static void be_set(const char *w, int32_t v) { aiui_ui_set_value(w, v); }
static int be_screen(void) { return aiui_ui_screen(); }
static int be_screen_index(const char *name) { return aiui_ui_screen_index(name); }
const aiui_backend *aiui_ui_backend(void)
{
    static const aiui_backend b = {
        "generated", be_init, be_pump, be_text, be_value, be_tap, be_set, be_screen, be_screen_index
    };
    return &b;
}
