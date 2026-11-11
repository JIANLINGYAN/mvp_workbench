${GEN_BANNER}
#ifndef APP_VIEW_HOOKS_H
#define APP_VIEW_HOOKS_H

/* View layer contract for the PROJECT's own code.
 *
 * The implementation lives in projects/<name>/user/app_view_hooks.c - the
 * generator creates it once and never touches it again.
 *
 * Model -> widget bindings that come from the design file are generated into
 * view_display.c and applied by the runtime; use this hook for anything the
 * designer could not express.
 */

#include "app_model.h"

#ifdef __cplusplus
extern "C" {
#endif

void view_apply_user(const app_model_t * m);

#ifdef __cplusplus
}
#endif
#endif
