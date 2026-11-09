#ifndef MVP_DOMAIN_H
#define MVP_DOMAIN_H

/* Domain layer: PURE C. No lvgl.h, no ui.h, no aidogui_objects.h, no lv_obj_t.
 * Model, Presenter and headless unit tests include only this header.
 */
#include <stdbool.h>
#include "app_model.h"
#include "app_cmd.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    NAV_UNLOAD_DEL = 0,
    NAV_UNLOAD_HIDE = 1
} nav_unload_policy_t;

typedef struct {
    app_screen_id_t from;
    app_cmd_t cmd;
    app_screen_id_t to;
    nav_unload_policy_t policy;
    /* Optional navigation context, e.g. device=A on a shared detail page. */
    const char *param_key;
    const char *param_val;
} mvp_edge_t;

/* Defined by generated app_edges.c (pure C, no LVGL). */
extern const mvp_edge_t mvp_edges[];
extern const int mvp_edge_count;

nav_unload_policy_t nav_policy_from_name(const char * name);
const char * nav_policy_name(nav_unload_policy_t p);

#ifdef __cplusplus
}
#endif
#endif
