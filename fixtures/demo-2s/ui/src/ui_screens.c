/* @generated from the approved prototype - do not edit */
#include "ui_screens.h"
#include "aiui/contract_gen.h"
#include "ui_assets_gen.h"
#include "ui_fonts_gen.h"

static const char *const MAP_MODE_TEXT[] = {"Heat", "Cool", "Auto"};

static const aiui_screen_def SCREENS[] = {{"home", aiui_screen_home_build}, {"settings", aiui_screen_settings_build}};

static const aiui_bind BINDS[] = {
    {"home", "temp_slider", AIUI_BIND_SLIDER, AIUI_SUBJ_TARGET_C, NULL, NULL, 0},
    {"home", "temp_slider", AIUI_BIND_VALUE_EVENT, AIUI_EV_TEMP_SET, NULL, NULL, 0},
    {"home", "btn_settings", AIUI_BIND_CLICK_CMD, AIUI_CMD_GO_SETTINGS, NULL, NULL, 0},
    {"home", "btn_plus", AIUI_BIND_CLICK_CMD, AIUI_CMD_TEMP_UP, NULL, NULL, 0},
    {"home", "btn_minus", AIUI_BIND_CLICK_CMD, AIUI_CMD_TEMP_DOWN, NULL, NULL, 0},
    {"home", "mode_text", AIUI_BIND_TEXT_MAP, AIUI_SUBJ_MODE, NULL, MAP_MODE_TEXT, 3},
    {"home", "temp_value", AIUI_BIND_TEXT_INT, AIUI_SUBJ_TARGET_C, "%d°C", NULL, 0},
    {"home", "status_text", AIUI_BIND_TEXT, AIUI_SUBJ_STATUS, NULL, NULL, 0},
    {"settings", "btn_home", AIUI_BIND_CLICK_CMD, AIUI_CMD_GO_HOME, NULL, NULL, 0},
    {"settings", "child_lock_switch", AIUI_BIND_CHECKED, AIUI_SUBJ_CHILD_LOCK, NULL, NULL, 0},
    {"settings", "child_lock_switch", AIUI_BIND_VALUE_EVENT, AIUI_EV_CHILD_LOCK_CHANGED, NULL, NULL, 0},
    {"settings", "brightness_slider", AIUI_BIND_SLIDER, AIUI_SUBJ_BRIGHTNESS, NULL, NULL, 0},
    {"settings", "brightness_slider", AIUI_BIND_VALUE_EVENT, AIUI_EV_BRIGHTNESS_SET, NULL, NULL, 0},
    {"settings", "brightness_value", AIUI_BIND_TEXT_INT, AIUI_SUBJ_BRIGHTNESS, "%d%%", NULL, 0},
    {"settings", "btn_back", AIUI_BIND_CLICK_CMD, AIUI_CMD_GO_HOME, NULL, NULL, 0},
};

const aiui_screen_def *aiui_project_screens(int *count) { if (count) *count = 2; return SCREENS; }
const aiui_bind *aiui_project_binds(int *count) { if (count) *count = 15; return BINDS; }
