/* GENERATED from contract.json - do not edit */
#include "aiui/contract_gen.h"

static const aiui_subject_desc SUBJECTS[] = {
    { "target_c", AIUI_VAL_INT, 21, 10, 30, "", 0 },
    { "mode", AIUI_VAL_INT, 0, 0, 0, "", 0 },
    { "status", AIUI_VAL_STR, 0, 0, 0, "Comfort mode", 0 },
    { "brightness", AIUI_VAL_INT, 70, 0, 100, "", 0 },
    { "child_lock", AIUI_VAL_BOOL, 0, 0, 0, "", 0 },
    { "SCREEN", AIUI_VAL_INT, 0, 0, 1, "", 0 },
};

static const char *const CMDS[] = {
    "TEMP_UP",
    "TEMP_DOWN",
    "GO_SETTINGS",
    "GO_HOME",
};

static const char *const EVENTS[] = {
    "TEMP_SET",
    "BRIGHTNESS_SET",
    "CHILD_LOCK_CHANGED",
    "TEMP_SENSOR",
    "SCREEN_READY",
};

static const aiui_schema_t SCHEMA = {
    .version = 2,
    .n_subjects = 6,
    .subjects = SUBJECTS,
    .n_cmds = 4,
    .cmd_names = CMDS,
    .n_events = 5,
    .event_names = EVENTS,
};

const aiui_schema_t *aiui_schema(void) { return &SCHEMA; }
