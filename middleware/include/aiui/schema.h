#ifndef AIUI_SCHEMA_H
#define AIUI_SCHEMA_H

#include "aiui/types.h"

/* The contract, at runtime. Generated per project by tools/gen_contract.py
 * into contract_gen.c, which implements aiui_schema().
 *
 * The middleware itself has no project-specific type: it only sees names and
 * numbers, so one compiled libaiui.a works for every project. */

typedef struct {
    const char   *name;
    aiui_val_type type;
    int32_t       init_i;
    int32_t       min_i;
    int32_t       max_i;
    const char   *init_s;
} aiui_subject_desc;

typedef struct {
    uint16_t                  version;
    uint16_t                  n_subjects;
    const aiui_subject_desc  *subjects;
    uint16_t                  n_cmds;
    const char *const        *cmd_names;
    uint16_t                  n_events;
    const char *const        *event_names;
} aiui_schema_t;

/* Implemented by the generated contract_gen.c. */
const aiui_schema_t *aiui_schema(void);

/* Name lookups: return AIUI_ID_NONE when not found. */

aiui_id aiui_subject_by_name(const char *name);
aiui_id aiui_cmd_by_name(const char *name);
aiui_id aiui_event_by_name(const char *name);

const char *aiui_subject_name(aiui_id id);
const char *aiui_cmd_name(aiui_id id);
const char *aiui_event_name(aiui_id id);

/* Range clamping from the contract, so M and V never disagree about limits. */
int32_t aiui_clamp_i(aiui_id id, int32_t v);

/* Version stamped into contract.json; compared during the hello handshake. */
uint16_t aiui_contract_version(void);

#endif /* AIUI_SCHEMA_H */
