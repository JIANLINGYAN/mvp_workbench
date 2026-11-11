#ifndef APP_TYPES_INTERNAL_H
#define APP_TYPES_INTERNAL_H

/* View-layer types only. Domain types live in app_types.h (pure C).
 * Anything that only needs screen ids / commands / edges must include
 * app_types.h, not this file.
 */
#include "lvgl.h"
#include "app_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Per-screen vtable filled by generated app_nav_table.c */
typedef struct {
    app_screen_id_t id;
    void (*init)(void);
    void (*destroy)(void);
    lv_obj_t ** (*root_ptr)(void);
    void (*zero_handles)(void);
} app_screen_desc_t;

extern const app_screen_desc_t app_screens[];
extern const int app_screen_count;
extern const app_screen_id_t app_bootstrap_screen;

#ifdef __cplusplus
}
#endif
#endif
