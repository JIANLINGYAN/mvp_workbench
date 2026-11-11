${GEN_BANNER}
/* Navigation vtable: the ONLY generated file that binds screens to LVGL roots.
 * Everything above this line in the dependency graph stays pure C. */
#include "app_types_internal.h"
#include "ui.h"
#include <stdio.h>
#include <string.h>
${SCREEN_INCLUDES}

${ROOT_ACCESSORS}

const app_screen_desc_t app_screens[] = {
${SCREEN_ENTRIES}
};

const int app_screen_count = (int)(sizeof(app_screens) / sizeof(app_screens[0]));
const app_screen_id_t app_bootstrap_screen = ${BOOTSTRAP_SCREEN};
