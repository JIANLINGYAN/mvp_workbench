${GEN_BANNER}
#ifndef MVP_APP_H
#define MVP_APP_H

/* Public integration API for this MVP component.
 * Include from pure-C board code - no lvgl.h required.
 * Implementation: mvp_app.c (touches LVGL / ui / runtime).
 *
 * Integration recipe:
 *   1. Add mvp/ + ui/ + runtime/ + user/ to your build (see INTEGRATION.md)
 *   2. After lv_init() + your display/indev registration, call mvp_init()
 *   3. From your LVGL timer loop, call mvp_tick(now_ms)
 *   4. Map hardware events: mvp_send_cmd(MVP_CMD_UP) etc.
 *   5. Sync product state: mvp_set_var / mvp_get_var
 *
 * Details and the wire-up checklist live in mvp_config.h.
 */

#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    MVP_CMD_NONE = 0,
${MVP_CMD_ENUM}
    MVP_CMD_COUNT
} mvp_cmd_t;

typedef enum {
    MVP_SCREEN_NONE = -1,
${MVP_SCREEN_ENUM}
    MVP_SCREEN_COUNT
} mvp_screen_t;

typedef enum {
${VAR_ENUM}
    MVP_VAR_COUNT
} mvp_var_t;

/* Create screens, bind widgets, apply IO defaults, go to bootstrap. */
void mvp_init(void);

/* Call from your LVGL timer loop. Safe as a no-op when unused today;
 * currently drains deferred nav deletes. */
void mvp_tick(uint32_t now_ms);

/* Encoder / key / product event -> presenter. */
bool mvp_send_cmd(mvp_cmd_t cmd);

/* Runtime model field access (int32; floats are truncated on get/set). */
void mvp_set_var(mvp_var_t var, int32_t value);
int32_t mvp_get_var(mvp_var_t var);

const char * mvp_screen_name(mvp_screen_t screen);
mvp_screen_t mvp_current_screen(void);

#ifdef __cplusplus
}
#endif
#endif
