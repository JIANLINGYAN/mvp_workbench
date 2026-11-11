${GEN_BANNER}
#include "view_bind.h"
#include "app_view.h"
#include "view_overrides.h"
#include "ui.h"

/* Re-applied on every bootstrap / navigation because screen_init() rebuilds
 * the widget tree and re-registers the source tool's native handlers. */
void view_bind(aidogui_ui_t * ui)
{
    if (!ui) return;
    mvp_view_set_ui(ui);
    view_apply_overrides(ui);
    mvp_bound_reset();
${BIND_BLOCKS}
    mvp_finish_binds(ui);
}
