/* @generated from the approved prototype - do not edit */
#ifndef AIUI_UI_SCREENS_H
#define AIUI_UI_SCREENS_H
#include "aiui/lvgl_view.h"

void aiui_screen_home_build(aiui_view *v);
void aiui_screen_settings_build(aiui_view *v);
const aiui_screen_def *aiui_project_screens(int *count);
const aiui_bind *aiui_project_binds(int *count);

#endif
