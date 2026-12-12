#include "aiui/schema.h"
#include "aiui/contract_gen.h"
#include <assert.h>
#include <string.h>
#include <stdio.h>

int main(void)
{
    const aiui_schema_t *s = aiui_schema();
    assert(s->n_subjects == AIUI_SUBJ_COUNT);
    assert(s->n_cmds == AIUI_CMD_COUNT);
    assert(s->n_events == AIUI_EV_COUNT);
    assert(strcmp(aiui_subject_name(AIUI_SUBJ_SCREEN), "SCREEN") == 0);
    assert(strcmp(aiui_event_name(AIUI_EV_SCREEN_READY), "SCREEN_READY") == 0);
    assert(strcmp(aiui_subject_name(AIUI_SUBJ_TARGET_C), "target_c") == 0);
    assert(strcmp(aiui_subject_name(AIUI_SUBJ_MODE), "mode") == 0);
    assert(strcmp(aiui_subject_name(AIUI_SUBJ_STATUS), "status") == 0);
    assert(strcmp(aiui_subject_name(AIUI_SUBJ_BRIGHTNESS), "brightness") == 0);
    assert(strcmp(aiui_subject_name(AIUI_SUBJ_CHILD_LOCK), "child_lock") == 0);
    assert(strcmp(aiui_cmd_name(AIUI_CMD_TEMP_UP), "TEMP_UP") == 0);
    assert(strcmp(aiui_cmd_name(AIUI_CMD_TEMP_DOWN), "TEMP_DOWN") == 0);
    assert(strcmp(aiui_cmd_name(AIUI_CMD_GO_SETTINGS), "GO_SETTINGS") == 0);
    assert(strcmp(aiui_cmd_name(AIUI_CMD_GO_HOME), "GO_HOME") == 0);
    assert(strcmp(aiui_event_name(AIUI_EV_TEMP_SET), "TEMP_SET") == 0);
    assert(strcmp(aiui_event_name(AIUI_EV_BRIGHTNESS_SET), "BRIGHTNESS_SET") == 0);
    assert(strcmp(aiui_event_name(AIUI_EV_CHILD_LOCK_CHANGED), "CHILD_LOCK_CHANGED") == 0);
    assert(strcmp(aiui_event_name(AIUI_EV_TEMP_SENSOR), "TEMP_SENSOR") == 0);
    assert(aiui_clamp_i(AIUI_SUBJ_TARGET_C, 31) == 30);
    assert(aiui_clamp_i(AIUI_SUBJ_TARGET_C, 9) == 10);
    assert(aiui_clamp_i(AIUI_SUBJ_BRIGHTNESS, 101) == 100);
    assert(aiui_clamp_i(AIUI_SUBJ_BRIGHTNESS, -1) == 0);
    puts("contract OK");
    return 0;
}
