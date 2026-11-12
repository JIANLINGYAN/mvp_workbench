#include "custom.h"
#include "../ui.h"
#include "view_bind.h"
#include "app_presenter.h"
#include "app_nav.h"

/* MVP_USER_BEGIN */
/* AIDOGUI re-export must not wipe this file - the import script restores it.
 * Boot MVP: model -> nav bootstrap -> bind presenter commands. */
void custom_init(aidogui_ui_t * ui)
{
    presenter_init();
    nav_bootstrap();
    view_bind(ui);
}
/* MVP_USER_END */
