${GEN_BANNER}
#include "mvp_app.h"

#include "ui.h"
#include "app_presenter.h"
#include "app_nav_api.h"
#include "app_view_api.h"
#include "app_model.h"

#if defined(__has_include)
#  if __has_include("app_io_table.h")
#    include "app_io_table.h"
#    define MVP_APP_HAVE_IO 1
#  endif
#endif

/* Numeric layout of mvp_* enums matches app_* enums / mvp_fields[] indices. */

void mvp_init(void)
{
    /* Requires: lv_init() done and a default display already registered. */
    aidogui_init(); /* custom_init -> presenter_init + nav_bootstrap + view_bind */
#ifdef MVP_APP_HAVE_IO
    app_io_init();
#endif
    mvp_view_refresh(app_model_get());
}

void mvp_tick(uint32_t now_ms)
{
    (void)now_ms;
    nav_process_deletes();
}

bool mvp_send_cmd(mvp_cmd_t cmd)
{
    return presenter_dispatch((app_cmd_t)cmd);
}

void mvp_set_var(mvp_var_t var, int32_t value)
{
    int idx = (int)var;
    if (idx < 0 || idx >= mvp_field_count) return;
    mvp_field_set(app_model_get(), idx, (double)value);
    mvp_view_refresh(app_model_get());
}

int32_t mvp_get_var(mvp_var_t var)
{
    int idx = (int)var;
    if (idx < 0 || idx >= mvp_field_count) return 0;
    return (int32_t)mvp_field_get(app_model_get(), idx);
}

const char * mvp_screen_name(mvp_screen_t screen)
{
    return app_screen_name((app_screen_id_t)screen);
}

mvp_screen_t mvp_current_screen(void)
{
    return (mvp_screen_t)nav_current();
}
