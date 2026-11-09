/* Headless presenter unit test.
 *
 * Compiles domain + model + presenter with NO LVGL, NO ui.h, NO SDL and NO
 * imported UI tree. This is the executable proof of the strict one-way
 * dependency rule in ARCHITECTURE.md section 2.
 */
#include "app_presenter.h"
#include "app_cmd.h"
#include "app_model.h"
#include "mvp_domain.h"
#include <stdio.h>

extern int g_nav_calls;
extern int g_refresh_calls;
extern app_screen_id_t g_stub_current;
extern app_screen_id_t g_last_to;
extern nav_unload_policy_t g_last_policy;
extern void stub_reset(void);

static int g_failures = 0;

static void check(bool cond, const char * what)
{
    if (!cond) {
        printf("FAIL: %s\n", what);
        g_failures++;
    } else {
        printf("PASS: %s\n", what);
    }
}

int main(void)
{
    presenter_init();
    check(app_model_get() != NULL, "model initialised");

    if (mvp_edge_count <= 0) {
        printf("SKIP: project has no edges\n");
        return 0;
    }

    const mvp_edge_t * e = &mvp_edges[0];
    g_stub_current = e->from;
    stub_reset();

    bool ok = presenter_dispatch(e->cmd);
    check(ok, "known command accepted");
    check(g_nav_calls == 1, "navigator called exactly once");
    check(g_last_to == e->to, "navigated to the IR edge target");
    check(g_last_policy == e->policy, "unload policy taken from IR edge");
    check(g_refresh_calls == 1, "view refresh called exactly once");
    check(g_stub_current == e->to, "navigator state advanced to target");

    stub_reset();
    ok = presenter_dispatch((app_cmd_t)((int)APP_CMD_COUNT + 99));
    check(!ok, "unknown command rejected");
    check(g_nav_calls == 0, "no navigation on rejected command");
    check(g_refresh_calls == 0, "no view refresh on rejected command");

    check(nav_policy_name(NAV_UNLOAD_HIDE) != NULL, "domain policy helper linked");
    check(nav_policy_from_name("HIDE") == NAV_UNLOAD_HIDE, "policy parsing works");

    if (g_failures) {
        printf("RESULT: %d FAILED\n", g_failures);
        return 1;
    }
    puts("RESULT: ALL PASS (presenter compiled with zero LVGL dependency)");
    return 0;
}
