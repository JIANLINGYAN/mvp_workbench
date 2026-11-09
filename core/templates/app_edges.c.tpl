${GEN_BANNER}
/* Edge table: pure C. Consumed by the presenter without any LVGL dependency. */
#include "mvp_domain.h"
#include <stddef.h>

const mvp_edge_t mvp_edges[] = {
${EDGE_ROWS}
};

const int mvp_edge_count = (int)(sizeof(mvp_edges) / sizeof(mvp_edges[0]));
