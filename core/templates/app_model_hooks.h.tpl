${GEN_BANNER}
#ifndef APP_MODEL_HOOKS_H
#define APP_MODEL_HOOKS_H

/* Model layer contract for the PROJECT's own code.
 *
 * The implementation lives in projects/<name>/user/app_model_hooks.c -
 * the generator creates it once and never touches it again. That file is the
 * single place where "what does a command do to the model" is written.
 */

#include "app_model.h"

#ifdef __cplusplus
extern "C" {
#endif

void model_on_cmd_user(app_model_t * m, app_cmd_t cmd,
                       app_screen_id_t from, app_screen_id_t to);

#ifdef __cplusplus
}
#endif
#endif
