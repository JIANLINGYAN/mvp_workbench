${GEN_BANNER}
#include "view_apply.h"
#include "app_view_hooks.h"
#include "ui.h"
#include <stdio.h>

/* The project's own view logic lives in projects/<name>/user/app_view_hooks.c.
 * This shell keeps the generated layer free of user code, so the skeleton
 * can be regenerated at any time. */
void view_apply(const app_model_t * m)
{
    view_apply_user(m);
}
