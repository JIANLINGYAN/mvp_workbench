#include "aiui/schema.h"

#include "aiui_util.h"

aiui_id aiui_subject_by_name(const char *name)
{
    const aiui_schema_t *s = aiui_schema();
    if (!name) return AIUI_ID_NONE;
    for (uint16_t i = 0; i < s->n_subjects; i++) {
        if (aiui_str_cmp(s->subjects[i].name, name) == 0) return (aiui_id)i;
    }
    return AIUI_ID_NONE;
}

aiui_id aiui_cmd_by_name(const char *name)
{
    const aiui_schema_t *s = aiui_schema();
    if (!name) return AIUI_ID_NONE;
    for (uint16_t i = 0; i < s->n_cmds; i++) {
        if (aiui_str_cmp(s->cmd_names[i], name) == 0) return (aiui_id)i;
    }
    return AIUI_ID_NONE;
}

aiui_id aiui_event_by_name(const char *name)
{
    const aiui_schema_t *s = aiui_schema();
    if (!name) return AIUI_ID_NONE;
    for (uint16_t i = 0; i < s->n_events; i++) {
        if (aiui_str_cmp(s->event_names[i], name) == 0) return (aiui_id)i;
    }
    return AIUI_ID_NONE;
}

const char *aiui_subject_name(aiui_id id)
{
    const aiui_schema_t *s = aiui_schema();
    return (id < s->n_subjects) ? s->subjects[id].name : "?";
}

const char *aiui_cmd_name(aiui_id id)
{
    const aiui_schema_t *s = aiui_schema();
    return (id < s->n_cmds) ? s->cmd_names[id] : "?";
}

const char *aiui_event_name(aiui_id id)
{
    const aiui_schema_t *s = aiui_schema();
    return (id < s->n_events) ? s->event_names[id] : "?";
}

uint16_t aiui_contract_version(void)
{
    return aiui_schema()->version;
}

int32_t aiui_clamp_i(aiui_id id, int32_t v)
{
    const aiui_schema_t *s = aiui_schema();
    if (id >= s->n_subjects) return v;
    const aiui_subject_desc *d = &s->subjects[id];
    if (d->type != AIUI_VAL_INT || d->max_i <= d->min_i) return v;
    if (v < d->min_i) v = d->min_i;
    if (v > d->max_i) v = d->max_i;
    return v;
}
