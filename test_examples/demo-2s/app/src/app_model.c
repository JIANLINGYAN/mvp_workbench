/* @generated from the approved prototype's contract - do not edit */
#include "app_model.h"
#include "aiui.h"
#include "aiui/contract_gen.h"

void app_model_init(app_model_t *m)
{
    m->target_c = 21;
    m->mode = 0;
    m->status = "Comfort mode";
    m->brightness = 70;
    m->child_lock = false;
}

void app_model_publish(const app_model_t *m)
{
    aiui_pub_i(AIUI_SUBJ_TARGET_C, m->target_c);
    aiui_pub_i(AIUI_SUBJ_MODE, m->mode);
    aiui_pub_s(AIUI_SUBJ_STATUS, m->status);
    aiui_pub_i(AIUI_SUBJ_BRIGHTNESS, m->brightness);
    aiui_pub_b(AIUI_SUBJ_CHILD_LOCK, m->child_lock);
}
