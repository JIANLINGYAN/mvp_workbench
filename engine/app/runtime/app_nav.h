#ifndef APP_NAV_H
#define APP_NAV_H

/* Full navigation API: pure-C part (app_nav_api.h) + LVGL-specific queries.
 * View / host layer only. The presenter must include app_nav_api.h instead.
 */
#include <stdbool.h>
#include "lvgl.h"
#include "app_types_internal.h"
#include "app_nav_api.h"

#ifdef __cplusplus
extern "C" {
#endif

lv_obj_t * nav_current_root(void);
const app_screen_desc_t * nav_current_desc(void);
bool nav_is_alive(app_screen_id_t id);
bool nav_obj_valid(app_screen_id_t id);

void * nav_last_deleted_obj(void);
app_screen_id_t nav_last_deleted_screen(void);

#ifdef __cplusplus
}
#endif
#endif
