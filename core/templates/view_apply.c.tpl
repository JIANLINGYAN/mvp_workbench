${GEN_BANNER}
#include "view_apply.h"
#include "ui.h"
#include <stdio.h>

${USER_BEGIN}
/* Map model -> widgets here. Kept on regeneration once USER marker exists.
 *
 * The model->widget bindings that come from the design file are generated
 * into view_display.c and applied by the runtime; use this block for
 * anything the designer could not express. */
void view_apply(const app_model_t * m)
{
    if (!m) return;
    (void)m;
}
${USER_END}
