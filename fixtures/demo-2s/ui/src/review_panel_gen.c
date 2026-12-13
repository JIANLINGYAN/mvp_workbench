/* @generated from panel.json - do not edit */
#include "review_panel.h"
#include "aiui/contract_gen.h"

static const review_control_def CONTROLS[] = {
    {.id="home.btn_minus.TEMP_DOWN", .screen="home", .label="Cooler", .hint="Tap: 21 -> 20 C", .group="temp", .unit="", .widget="btn_minus", .kind=REVIEW_KIND_COMMAND, .control=REVIEW_CONTROL_BUTTON, .target=AIUI_CMD_TEMP_DOWN, .min=0, .max=0, .order=20, .primary=1, .danger=0},
    {.id="home.btn_plus.TEMP_UP", .screen="home", .label="Warmer", .hint="Tap: 21 -> 22 C", .group="temp", .unit="", .widget="btn_plus", .kind=REVIEW_KIND_COMMAND, .control=REVIEW_CONTROL_BUTTON, .target=AIUI_CMD_TEMP_UP, .min=0, .max=0, .order=10, .primary=1, .danger=0},
    {.id="home.btn_settings.GO_SETTINGS", .screen="home", .label="Open settings", .hint="Settings -> GO_SETTINGS", .group="navigation", .unit="", .widget="btn_settings", .kind=REVIEW_KIND_COMMAND, .control=REVIEW_CONTROL_BUTTON, .target=AIUI_CMD_GO_SETTINGS, .min=0, .max=0, .order=10, .primary=0, .danger=0},
    {.id="home.temp_slider", .screen="home", .label="Target temperature", .hint="Target c 10..30", .group="temp", .unit="°C", .widget="temp_slider", .kind=REVIEW_KIND_SUBJECT, .control=REVIEW_CONTROL_SLIDER, .target=AIUI_SUBJ_TARGET_C, .min=10, .max=30, .order=30, .primary=0, .danger=0},
    {.id="settings.btn_back.GO_HOME", .screen="settings", .label="Back", .hint="Back -> GO_HOME", .group="navigation", .unit="", .widget="btn_back", .kind=REVIEW_KIND_COMMAND, .control=REVIEW_CONTROL_BUTTON, .target=AIUI_CMD_GO_HOME, .min=0, .max=0, .order=10, .primary=0, .danger=0},
    {.id="settings.brightness_slider", .screen="settings", .label="Brightness", .hint="Brightness 0..100", .group="controls", .unit="%", .widget="brightness_slider", .kind=REVIEW_KIND_SUBJECT, .control=REVIEW_CONTROL_SLIDER, .target=AIUI_SUBJ_BRIGHTNESS, .min=0, .max=100, .order=10, .primary=1, .danger=0},
    {.id="settings.child_lock_switch", .screen="settings", .label="Child lock", .hint="", .group="controls", .unit="", .widget="child_lock_switch", .kind=REVIEW_KIND_SUBJECT, .control=REVIEW_CONTROL_SWITCH, .target=AIUI_SUBJ_CHILD_LOCK, .min=0, .max=0, .order=20, .primary=1, .danger=0},
    {.id="settings.btn_home.GO_HOME", .screen="settings", .label="Home", .hint="Home -> GO_HOME", .group="navigation", .unit="", .widget="btn_home", .kind=REVIEW_KIND_COMMAND, .control=REVIEW_CONTROL_BUTTON, .target=AIUI_CMD_GO_HOME, .min=0, .max=0, .order=10, .primary=0, .danger=0},
    {.id="global.evt.TEMP_SENSOR", .screen="global", .label="TEMP SENSOR", .hint="inject TEMP_SENSOR", .group="simulate", .unit="", .widget="", .kind=REVIEW_KIND_EVENT, .control=REVIEW_CONTROL_NUMBER, .target=AIUI_EV_TEMP_SENSOR, .min=0, .max=0, .order=1, .primary=0, .danger=0},
    {.id="global.subj.mode", .screen="global", .label="Mode", .hint="", .group="simulate", .unit="", .widget="", .kind=REVIEW_KIND_SUBJECT, .control=REVIEW_CONTROL_SELECT, .target=AIUI_SUBJ_MODE, .min=0, .max=100, .order=2, .primary=0, .danger=0},
    {.id="global.subj.status", .screen="global", .label="Status", .hint="", .group="simulate", .unit="", .widget="", .kind=REVIEW_KIND_SUBJECT, .control=REVIEW_CONTROL_NUMBER, .target=AIUI_SUBJ_STATUS, .min=0, .max=100, .order=3, .primary=0, .danger=0},
    {.id="screen.home", .screen="home", .label="Home", .hint="", .group="screens", .unit="", .widget="", .kind=REVIEW_KIND_SCREEN, .control=REVIEW_CONTROL_BUTTON, .target=0, .min=0, .max=0, .order=0, .primary=0, .danger=0},
    {.id="screen.settings", .screen="settings", .label="Settings", .hint="", .group="screens", .unit="", .widget="", .kind=REVIEW_KIND_SCREEN, .control=REVIEW_CONTROL_BUTTON, .target=1, .min=0, .max=0, .order=0, .primary=0, .danger=0},
};

static const review_group_def GROUPS[] = {
    {.id="screens", .label="Screens", .order=0},
    {.id="actions", .label="Actions", .order=10},
    {.id="temp", .label="Temperature", .order=10},
    {.id="navigation", .label="Navigation", .order=20},
    {.id="controls", .label="Settings", .order=30},
    {.id="simulate", .label="Simulate", .order=90},
};

static const review_step_def STEPS[] = {
    {.screen="", .step="触发 “Warmer”", .expect="Target temperature = 22°C", .control="TEMP_UP"},
    {.screen="", .step="触发 “Warmer”", .expect="Target temperature = 23°C", .control="TEMP_UP"},
    {.screen="", .step="触发 “Cooler”", .expect="Target temperature = 22°C；Temp value = 22°C", .control="TEMP_DOWN"},
    {.screen="", .step="注入 “TEMP SENSOR”（参数 18）", .expect="Target temperature = 18°C；Temp value = 18°C", .control="TEMP_SENSOR"},
    {.screen="", .step="把 “Target temperature” 设为 25", .expect="Target temperature = 25°C；Temp value = 25°C", .control="temp_slider"},
    {.screen="", .step="触发 “Open settings”", .expect="屏幕 = settings", .control="GO_SETTINGS"},
    {.screen="", .step="触发 “Home”", .expect="屏幕 = home", .control="GO_HOME"},
    {.screen="", .step="触发 “Open settings”", .expect="", .control="GO_SETTINGS"},
    {.screen="", .step="把 “Brightness” 设为 40", .expect="Brightness = 40%；Brightness value = 40%", .control="brightness_slider"},
    {.screen="", .step="点击 “Child lock”", .expect="Child lock = True；Child lock = 1", .control="child_lock_switch"},
    {.screen="", .step="注入 “TEMP SENSOR”（参数 10）", .expect="", .control="TEMP_SENSOR"},
    {.screen="", .step="触发 “Cooler”", .expect="Target temperature = 10°C", .control="TEMP_DOWN"},
};

const review_panel_def REVIEW_PANEL = {
    .title="AURA Mini",
    .input_label="touch (tap) - mouse simulates finger",
    .report_hint="Open report.html for the full report; this is simulator acceptance.",
    .controls=CONTROLS, .n_controls=(int)(sizeof(CONTROLS)/sizeof(CONTROLS[0])),
    .groups=GROUPS, .n_groups=(int)(sizeof(GROUPS)/sizeof(GROUPS[0])),
    .steps=STEPS, .n_steps=(int)(sizeof(STEPS)/sizeof(STEPS[0])),
};
