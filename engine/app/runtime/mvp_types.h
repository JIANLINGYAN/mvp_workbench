#ifndef MVP_TYPES_H
#define MVP_TYPES_H

/* View-layer types only. Domain types live in mvp_domain.h (pure C).
 * Anything that only needs screen ids / commands / edges must include
 * mvp_domain.h, not this file.
 */
#include "lvgl.h"
#include "mvp_domain.h"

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
} mvp_screen_desc_t;

extern const mvp_screen_desc_t mvp_screens[];
extern const int mvp_screen_count;
extern const app_screen_id_t mvp_bootstrap_screen;

#ifdef __cplusplus
}
#endif
#endif
