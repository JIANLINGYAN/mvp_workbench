/* Pure-C stubs for the headless presenter test. No LVGL, no UI tree. */
#include "app_nav_api.h"
#include "mvp_view_api.h"

app_screen_id_t g_stub_current = APP_SCREEN_NONE;
int g_nav_calls = 0;
int g_refresh_calls = 0;
app_screen_id_t g_last_to = APP_SCREEN_NONE;
nav_unload_policy_t g_last_policy = NAV_UNLOAD_DEL;

void stub_reset(void)
{
    g_nav_calls = 0;
    g_refresh_calls = 0;
    g_last_to = APP_SCREEN_NONE;
    g_last_policy = NAV_UNLOAD_DEL;
}

app_screen_id_t nav_current(void) { return g_stub_current; }

bool nav_goto(app_screen_id_t to, nav_unload_policy_t policy_for_prev)
{
    g_nav_calls++;
    g_last_to = to;
    g_last_policy = policy_for_prev;
    g_stub_current = to;
    return true;
}

void mvp_view_refresh(const app_model_t * m)
{
    (void)m;
    g_refresh_calls++;
}

/* Declared in app_nav_api.h; the presenter never calls them, but keep the
 * link complete for other consumers of the same stub object. */
void nav_bootstrap(void) { }
void nav_process_deletes(void) { }
