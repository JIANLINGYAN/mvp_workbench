/* @aiui seed: rules generated from the approved prototype; extend below. */
#include "app.h"
#include "app_model.h"
#include "aiui.h"
#include "aiui/contract_gen.h"

static app_model_t g_model;
static int32_t g_screen;

static void handle_cmd(const aiui_cmd *c)
{
    int32_t arg = c->arg;
    switch (c->id) {
    case AIUI_CMD_TEMP_UP: {
        (void)arg;
        g_model.target_c = aiui_clamp_i(AIUI_SUBJ_TARGET_C, g_model.target_c + (int32_t)(1));
        aiui_pub_i(AIUI_SUBJ_TARGET_C, g_model.target_c);
        break;
    }
    case AIUI_CMD_TEMP_DOWN: {
        (void)arg;
        g_model.target_c = aiui_clamp_i(AIUI_SUBJ_TARGET_C, g_model.target_c + (int32_t)(-1));
        aiui_pub_i(AIUI_SUBJ_TARGET_C, g_model.target_c);
        break;
    }
    case AIUI_CMD_GO_SETTINGS: {
        (void)arg;
        g_screen = 1;
        aiui_pub_i(AIUI_SUBJ_SCREEN, g_screen);
        break;
    }
    case AIUI_CMD_GO_HOME: {
        (void)arg;
        g_screen = 0;
        aiui_pub_i(AIUI_SUBJ_SCREEN, g_screen);
        break;
    }
    default: break;
    }
}

static void handle_event(const aiui_event *e)
{
    int32_t arg = e->arg;
    switch (e->id) {
    case AIUI_EV_TEMP_SET: {
        (void)arg;
        g_model.target_c = aiui_clamp_i(AIUI_SUBJ_TARGET_C, (int32_t)(arg));
        aiui_pub_i(AIUI_SUBJ_TARGET_C, g_model.target_c);
        break;
    }
    case AIUI_EV_BRIGHTNESS_SET: {
        (void)arg;
        g_model.brightness = aiui_clamp_i(AIUI_SUBJ_BRIGHTNESS, (int32_t)(arg));
        aiui_pub_i(AIUI_SUBJ_BRIGHTNESS, g_model.brightness);
        break;
    }
    case AIUI_EV_CHILD_LOCK_CHANGED: {
        (void)arg;
        g_model.child_lock = ((arg) != 0);
        aiui_pub_b(AIUI_SUBJ_CHILD_LOCK, g_model.child_lock);
        break;
    }
    case AIUI_EV_TEMP_SENSOR: {
        (void)arg;
        g_model.target_c = aiui_clamp_i(AIUI_SUBJ_TARGET_C, (int32_t)(arg));
        aiui_pub_i(AIUI_SUBJ_TARGET_C, g_model.target_c);
        break;
    }
    default: break;
    }
}

void aiui_app_init(void)
{
    aiui_bus_init();
    app_model_init(&g_model);
    g_screen = 0;
    aiui_pub_i(AIUI_SUBJ_SCREEN, g_screen);
    app_model_publish(&g_model);
}

void aiui_app_tick(void)
{
    aiui_cmd c;
    while (aiui_pop_cmd(&c)) handle_cmd(&c);
    aiui_event e;
    while (aiui_pop_event(&e)) handle_event(&e);
}
