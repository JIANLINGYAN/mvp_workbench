#ifndef APP_NAV_API_H
#define APP_NAV_API_H

/* Pure-C navigation interface. The presenter depends on THIS, not on
 * app_nav.h (which exposes lv_obj_t and belongs to the view layer).
 * Headless tests link a stub implementation of these four functions.
 */
#include <stdbool.h>
#include "mvp_domain.h"

#ifdef __cplusplus
extern "C" {
#endif

void nav_bootstrap(void);
bool nav_goto(app_screen_id_t to, nav_unload_policy_t policy_for_prev);
void nav_process_deletes(void);
app_screen_id_t nav_current(void);

#ifdef __cplusplus
}
#endif
#endif
