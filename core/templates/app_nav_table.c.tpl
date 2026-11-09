${GEN_BANNER}
/* Navigation vtable: the ONLY generated file that binds screens to LVGL roots.
 * Everything above this line in the dependency graph stays pure C. */
#include "mvp_types.h"
#include "ui.h"
#include <stdio.h>
#include <string.h>
${SCREEN_INCLUDES}

${ROOT_ACCESSORS}

const mvp_screen_desc_t mvp_screens[] = {
${SCREEN_ENTRIES}
};

const int mvp_screen_count = (int)(sizeof(mvp_screens) / sizeof(mvp_screens[0]));
const app_screen_id_t mvp_bootstrap_screen = ${BOOTSTRAP_SCREEN};
