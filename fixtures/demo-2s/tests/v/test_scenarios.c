#include "aiui/scenario.h"
#include "ui_runtime.h"
#include "app.h"
#include <stdio.h>
#include <string.h>

static void emit(void *ctx, const char *text) { (void)ctx; fputs(text, stdout); }

static const char SM_TEMP_BUTTONS[] = "{\"dir\":\"cmd\",\"cmd\":\"TEMP_UP\"}\n{\"dir\":\"expect_state\",\"subj\":\"target_c\",\"v\":22}\n{\"dir\":\"cmd\",\"cmd\":\"TEMP_UP\"}\n{\"dir\":\"expect_state\",\"subj\":\"target_c\",\"v\":23}\n{\"dir\":\"cmd\",\"cmd\":\"TEMP_DOWN\"}\n{\"dir\":\"expect_state\",\"subj\":\"target_c\",\"v\":22}";
static const char SM_SENSOR[] = "{\"dir\":\"event\",\"event\":\"TEMP_SENSOR\",\"arg\":18}\n{\"dir\":\"expect_state\",\"subj\":\"target_c\",\"v\":18}";
static const char SV_SLIDER[] = "{\"dir\":\"set\",\"widget\":\"temp_slider\",\"v\":25}\n{\"dir\":\"expect_widget\",\"widget\":\"temp_value\",\"text\":\"25°C\"}";
static const char SV_NAV[] = "{\"dir\":\"m2v\",\"subj\":\"SCREEN\",\"v\":1}\n{\"dir\":\"expect_screen\",\"screen\":\"settings\"}\n{\"dir\":\"m2v\",\"subj\":\"SCREEN\",\"v\":0}\n{\"dir\":\"expect_screen\",\"screen\":\"home\"}";
static const char SM_NAV[] = "{\"dir\":\"cmd\",\"cmd\":\"GO_SETTINGS\"}\n{\"dir\":\"expect_state\",\"subj\":\"SCREEN\",\"v\":1}\n{\"dir\":\"cmd\",\"cmd\":\"GO_HOME\"}\n{\"dir\":\"expect_state\",\"subj\":\"SCREEN\",\"v\":0}";
static const char SV_SETTINGS_CONTROLS[] = "{\"dir\":\"m2v\",\"subj\":\"SCREEN\",\"v\":1}\n{\"dir\":\"set\",\"widget\":\"brightness_slider\",\"v\":40}\n{\"dir\":\"expect_widget\",\"widget\":\"brightness_value\",\"text\":\"40%\"}\n{\"dir\":\"tap\",\"widget\":\"child_lock_switch\"}\n{\"dir\":\"expect_widget\",\"widget\":\"child_lock_switch\",\"v\":1}";
static const char SM_CLAMP[] = "{\"dir\":\"event\",\"event\":\"TEMP_SENSOR\",\"arg\":10}\n{\"dir\":\"cmd\",\"cmd\":\"TEMP_DOWN\"}\n{\"dir\":\"expect_state\",\"subj\":\"target_c\",\"v\":10}";

int main(void)
{
    aiui_report rep = { emit, NULL };
    aiui_app_hooks hooks = { aiui_app_init, aiui_app_tick };
    const aiui_backend *be = aiui_ui_backend();
    int failures = 0;
    printf("--- m/%s ---\n", "temp_buttons");
    failures += aiui_run_m_buffer(SM_TEMP_BUTTONS, sizeof(SM_TEMP_BUTTONS) - 1, &hooks, &rep);
    printf("--- m/%s ---\n", "sensor");
    failures += aiui_run_m_buffer(SM_SENSOR, sizeof(SM_SENSOR) - 1, &hooks, &rep);
    printf("--- v/%s ---\n", "slider");
    failures += aiui_run_v_buffer(SV_SLIDER, sizeof(SV_SLIDER) - 1, be, &rep);
    printf("--- v/%s ---\n", "nav");
    failures += aiui_run_v_buffer(SV_NAV, sizeof(SV_NAV) - 1, be, &rep);
    printf("--- m/%s ---\n", "nav");
    failures += aiui_run_m_buffer(SM_NAV, sizeof(SM_NAV) - 1, &hooks, &rep);
    printf("--- v/%s ---\n", "settings_controls");
    failures += aiui_run_v_buffer(SV_SETTINGS_CONTROLS, sizeof(SV_SETTINGS_CONTROLS) - 1, be, &rep);
    printf("--- m/%s ---\n", "clamp");
    failures += aiui_run_m_buffer(SM_CLAMP, sizeof(SM_CLAMP) - 1, &hooks, &rep);
    printf("scenario failures: %d\n", failures);
    return failures ? 1 : 0;
}
