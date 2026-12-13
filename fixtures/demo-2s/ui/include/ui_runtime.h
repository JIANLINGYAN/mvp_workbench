/* @generated from the approved prototype - do not edit */
#ifndef AIUI_UI_RUNTIME_H
#define AIUI_UI_RUNTIME_H
#include "lvgl.h"
#include "aiui/lvgl_view.h"
#include "aiui/backend.h"

aiui_view *aiui_ui_create(lv_display_t *disp);
aiui_view *aiui_ui_create_in(lv_display_t *disp, lv_obj_t *viewport);
void aiui_ui_set_viewport(lv_obj_t *viewport);
void aiui_ui_destroy(void);
void aiui_ui_pump(void);
const char *aiui_ui_text(const char *widget);
int32_t aiui_ui_value(const char *widget);
void aiui_ui_tap(const char *widget);
void aiui_ui_set_value(const char *widget, int32_t value);
int aiui_ui_screen(void);
int aiui_ui_screen_index(const char *name);
int aiui_ui_hit_test(int x, int y, char *name, size_t cap);
aiui_view *aiui_ui_view(void);
const aiui_backend *aiui_ui_backend(void);

#endif
