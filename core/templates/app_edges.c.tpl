${GEN_BANNER}
/* Edge table: pure C. Consumed by the presenter without any LVGL dependency. */
#include "app_types.h"
#include <stddef.h>

const app_edge_t app_edges[] = {
${EDGE_ROWS}
};

const int app_edge_count = (int)(sizeof(app_edges) / sizeof(app_edges[0]));
