#ifndef APP_PRESENTER_H
#define APP_PRESENTER_H

/* Presenter contract: PURE C. Deliberately does NOT include app_nav.h or
 * app_types_internal.h (those expose lv_obj_t). Headless unit tests compile this
 * against stub navigator / view-refresh implementations.
 */
#include <stdbool.h>
#include "app_types.h"
#include "app_nav_api.h"

#ifdef __cplusplus
extern "C" {
#endif

void presenter_init(void);

/* Formal path: command -> model hook -> navigator -> view refresh. */
bool presenter_dispatch(app_cmd_t cmd);

bool presenter_resolve_edge(app_screen_id_t from, app_cmd_t cmd,
                            app_screen_id_t * out_to, nav_unload_policy_t * out_policy);

#ifdef __cplusplus
}
#endif
#endif
