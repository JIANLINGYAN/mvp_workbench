#include "custom.h"
#include "../ui.h"
#include "view_bind.h"
#include "app_presenter.h"
#include "app_nav.h"

/* MVP_USER_BEGIN */
/* AIDOGUI re-export should not wipe this file — import script restores it.
 * Boot MVP: model → nav bootstrap → bind presenter cmds (neutralize CHANGE_SCREEN). */
void custom_init(aidogui_ui_t * ui)
{
    presenter_init();
    nav_bootstrap();
    view_bind(ui);
}
/* MVP_USER_END */
