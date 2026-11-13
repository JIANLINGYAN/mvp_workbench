#include "app_presenter.h"
#include "app_view_api.h"
#include "mvp_log.h"
#include <stdio.h>

/* Presenter is PURE C: no lvgl.h, no ui.h, no mvp_objects.h, no lv_obj_t.
 * Navigation and view refresh go through pure-C interfaces, whose real
 * implementations live in app_nav.c / app_bridge.c (view layer). A headless
 * unit test links stubs instead.
 */
/* MVP_HEADLESS links the presenter against pure-C stubs for the headless
 * unit test, without pulling in the generated IO table. */
#if !defined(MVP_HEADLESS) && defined(__has_include)
#  if __has_include("app_io_table.h")
#    include "app_io_table.h"
#    define HAVE_IO_TABLE 1
#  endif
#endif

void presenter_init(void)
{
    app_model_init(NULL);
}

static const app_edge_t * find_edge(app_screen_id_t from, app_cmd_t cmd)
{
    for (int i = 0; i < app_edge_count; ++i) {
        const app_edge_t * e = &app_edges[i];
        if (e->from == from && e->cmd == cmd) return e;
    }
    return NULL;
}

bool presenter_resolve_edge(app_screen_id_t from, app_cmd_t cmd,
                            app_screen_id_t * out_to, nav_unload_policy_t * out_policy)
{
    const app_edge_t * e = find_edge(from, cmd);
    if (e) {
        if (out_to) *out_to = e->to;
        if (out_policy) *out_policy = e->policy;
        return true;
    }
    return false;
}

bool presenter_dispatch(app_cmd_t cmd)
{
    app_model_t * m = app_model_get();
    app_screen_id_t from = nav_current();

    /* A command outside the generated enum is genuinely unknown. The headless
     * presenter unit test relies on this being rejected. */
    if ((int)cmd <= (int)APP_CMD_NONE || (int)cmd >= (int)APP_CMD_COUNT) {
        MVP_LOG_ERROR("[presenter] REJECT unknown cmd=%d", (int)cmd);
        return false;
    }

    const app_edge_t * e = find_edge(from, cmd);

    if (!e) {
        /* A command is a domain event, not only a navigation trigger. When the
         * IR has no scheduling edge for it we still run the Model hook and
         * refresh the View - the UI reacts, it simply stays on this screen.
         * Real page scheduling is authored in the MVP architecture panel. */
        model_on_cmd(m, cmd, from, from);
        /* The Model may forward the command (e.g. "PUSH" on a menu row turns
         * into that row's own command). The Model never calls the Presenter:
         * it only asks, and the Presenter performs the dispatch. */
        if (m->pending_cmd != APP_CMD_NONE) {
            app_cmd_t next = m->pending_cmd;
            m->pending_cmd = APP_CMD_NONE;
            return presenter_dispatch(next);
        }
        MVP_LOG_TRACE("[presenter] %s --%s--> (stay, model only)",
               app_screen_name(from), app_cmd_name(cmd));
        mvp_view_refresh(m);
        return true;
    }

    app_screen_id_t to = APP_SCREEN_NONE;
    nav_unload_policy_t pol = NAV_UNLOAD_DEL;
    if (!presenter_resolve_edge(from, cmd, &to, &pol)) {
        MVP_LOG_ERROR("[presenter] REJECT cmd=%s from=%s",
               app_cmd_name(cmd), app_screen_name(from));
        return false;
    }

    model_on_cmd(m, cmd, from, to);

    MVP_LOG_TRACE("[presenter] %s --%s/%s--> %s",
           app_screen_name(from), app_cmd_name(cmd), nav_policy_name(pol),
           app_screen_name(to));

    if (!nav_goto(to, pol)) return false;
#ifdef HAVE_IO_TABLE
    if (e->param_key && e->param_key[0]) {
        /* navigation context: e.g. DEVICEA -> devicedetail carries device=A */
        app_io_set_str_name(e->param_key, e->param_val ? e->param_val : "");
    }
#endif
    mvp_view_refresh(m);
    return true;
}
