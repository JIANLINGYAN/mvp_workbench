${GEN_BANNER}
#ifndef APP_MODEL_H
#define APP_MODEL_H

#include <stdbool.h>
#include <stdint.h>
#include "app_cmd.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Model layer contract: PURE C. Never include lvgl.h / ui.h / aidogui_objects.h. */
typedef enum {
    APP_SCREEN_NONE = -1,
${SCREEN_ENUM}
    APP_SCREEN_COUNT
} app_screen_id_t;

typedef struct {
    app_screen_id_t screen;
#if defined(__has_include)
#  if __has_include("app_model_fields.h")
#    include "app_model_fields.h"
#  endif
#endif
    /* The Model may forward a command to the Presenter (e.g. "PUSH" on a
     * menu row becomes the row's own command). Cleared by the Presenter. */
    app_cmd_t pending_cmd;
} app_model_t;

void app_model_init(app_model_t * m);
app_model_t * app_model_get(void);

const char * app_screen_name(app_screen_id_t id);
app_screen_id_t app_screen_from_name(const char * name);

/* Called by presenter on every accepted edge. Implemented in the USER block. */
void model_on_cmd(app_model_t * m, app_cmd_t cmd,
                  app_screen_id_t from, app_screen_id_t to);
${MENU_DECLS}

#ifdef __cplusplus
}
#endif
#endif
