${GEN_BANNER}
#include "app_model.h"
#include "app_model_hooks.h"
#include <stddef.h>
#include <string.h>
#include <strings.h>

static app_model_t g_model;

void app_model_init(app_model_t * m)
{
    if (!m) m = &g_model;
    memset(m, 0, sizeof(*m));
    m->screen = ${BOOTSTRAP_SCREEN};
    m->pending_cmd = APP_CMD_NONE;
    if (m != &g_model) g_model = *m;
}

app_model_t * app_model_get(void)
{
    return &g_model;
}

const char * app_screen_name(app_screen_id_t id)
{
    switch (id) {
${SCREEN_NAME_CASES}
        default: return "NONE";
    }
}

app_screen_id_t app_screen_from_name(const char * name)
{
    if (!name) return APP_SCREEN_NONE;
${SCREEN_FROM_CASES}
    return APP_SCREEN_NONE;
}

${MENU_TABLES}

/* The project's own logic lives in projects/<name>/user/app_model_hooks.c.
 * This shell keeps the generated layer free of user code, so the skeleton
 * can be regenerated at any time. */
void model_on_cmd(app_model_t * m, app_cmd_t cmd,
                  app_screen_id_t from, app_screen_id_t to)
{
    model_on_cmd_user(m, cmd, from, to);
}
