${GEN_BANNER}
#include "view_bind.h"
#include "mvp_view.h"
#include "ui_overrides.h"
#include "ui.h"

/* Re-applied on every bootstrap / navigation because screen_init() rebuilds
 * the widget tree and re-registers the source tool's native handlers. */
void view_bind(aidogui_ui_t * ui)
{
    if (!ui) return;
    mvp_view_set_ui(ui);
    ui_apply_overrides(ui);
    mvp_bound_reset();
${BIND_BLOCKS}
    mvp_finish_binds(ui);
}
