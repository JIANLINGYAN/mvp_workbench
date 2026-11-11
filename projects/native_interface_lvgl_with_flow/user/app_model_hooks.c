/* Migrated from the MVP_USER block of mvp/app_model.c.
 * The generator no longer touches this file. */
#include "app_model_hooks.h"

/* MVP_USER_BEGIN */
/* Edit model side-effects here. The generator never overwrites this block.
 *
 * model_on_cmd runs on EVERY accepted command (before navigation), so it is
 * the single place where a command turns into Model state. The View layer
 * then mirrors that state into widgets (see view_apply.c).
 */
#include <stdio.h>
#include <stdlib.h>

void model_on_cmd_user(app_model_t * m, app_cmd_t cmd,
                  app_screen_id_t from, app_screen_id_t to)
{
    (void)from; (void)to;
    if (!m) return;

    switch (cmd) {
    case APP_CMD_LOGIN:
        snprintf(m->greeting_str, sizeof(m->greeting_str),
                 "Hello, user %d", m->selected_user_index);
        break;
    case APP_CMD_INC_COUNTER: {
        int v = atoi(m->counter_info);
        snprintf(m->counter_info, sizeof(m->counter_info), "%d", v + 1);
        break;
    }
    case APP_CMD_DEC_COUNTER: {
        int v = atoi(m->counter_info);
        snprintf(m->counter_info, sizeof(m->counter_info), "%d", v - 1);
        break;
    }
    default:
        break;
    }
}
/* MVP_USER_END */
