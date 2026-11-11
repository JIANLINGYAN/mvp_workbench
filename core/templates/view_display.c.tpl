${GEN_BANNER}
/* View layer (L4): model field -> widget property.
 *
 * Generated from the IR's displayBinds (which the EEZ adapter derives from
 * the designer's expressions) and from the IR's screen menus (the scroll /
 * focus / highlight rules of a list). User code lives in view_apply.c; the
 * runtime calls both through mvp_view_refresh().
 */
#include "view_display.h"
#include "ui.h"
#include <stdio.h>

void mvp_view_display_apply(const app_model_t * m)
{
    if (!m) return;
${DISPLAY_BIND_BLOCKS}
${MENU_BLOCKS}
}
