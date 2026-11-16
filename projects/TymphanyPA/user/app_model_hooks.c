/* USER CODE - Tymphany PA model behaviour.
 *
 * What the generated skeleton cannot know:
 *
 *   - the arc pages (startup / channelVolume) use the knob as a level control,
 *   - a row whose reference action opens an overlay has to set the popup field,
 *   - BACK is a device key: it closes an overlay first and otherwise asks the
 *     Presenter for the NAV_BACK edge (the runtime menu must not swallow it).
 */
#include "app_model_hooks.h"
#include "ty_popup_tables.h"

/* Reference MASTER_DB table: index -> dB (0 dB at the nominal position). */
static const int TY_MASTER_DB[] = {
    -80, -77, -75, -72, -70, -67, -65, -62, -60, -57, -55, -52, -50,
    -47, -45, -42, -40, -37, -35, -32, -30, -27, -25, -22, -20, -17,
    -15, -12, -10, -7, -5, -2, 0
};
#define TY_MASTER_STEPS ((int)(sizeof(TY_MASTER_DB) / sizeof(TY_MASTER_DB[0])))

static int popup_for(app_screen_id_t screen, int focus)
{
    for (int i = 0; i < TY_POPUP_ROW_COUNT; ++i) {
        if (TY_POPUP_ROWS[i].screen == screen && TY_POPUP_ROWS[i].focus == focus) {
            return TY_POPUP_ROWS[i].popup;
        }
    }
    return 0;
}

static int focus_of(const app_model_t * m, app_screen_id_t screen)
{
    const mvp_menu_t * mu = mvp_menu_for(screen);
    if (!mu || mu->focus_field < 0) return 0;
    return (int)mvp_field_get(m, mu->focus_field);
}

static void db_sync(app_model_t * m)
{
    int idx = m->master_vol;
    if (idx < 0) idx = 0;
    if (idx >= TY_MASTER_STEPS) idx = TY_MASTER_STEPS - 1;
    m->master_vol = idx;
    m->master_db = TY_MASTER_DB[idx];
    m->ch_vol = idx;
}

void model_on_cmd_user(app_model_t * m, app_cmd_t cmd,
                       app_screen_id_t from, app_screen_id_t to)
{
    (void)to;

    /* An overlay owns the input while it is up (the page underneath stays
     * mounted, exactly like the reference). */
    if (m->popup) {
        if (cmd == APP_CMD_PUSH || cmd == APP_CMD_BACK) {
            m->popup = 0;
        } else if (cmd == APP_CMD_UP || cmd == APP_CMD_DOWN) {
            m->popup_yes = !m->popup_yes;
        }
        return;
    }

    /* Arc pages: the knob is the master / channel level. */
    if (from == APP_SCREEN_STARTUP || from == APP_SCREEN_CHANNELVOLUME) {
        if (cmd == APP_CMD_UP) {
            m->master_vol++;
            db_sync(m);
            return;
        }
        if (cmd == APP_CMD_DOWN) {
            m->master_vol--;
            db_sync(m);
            return;
        }
    }

    if (cmd == APP_CMD_PUSH) {
        int p = popup_for(from, focus_of(m, from));
        if (p) {
            m->popup = p;
            m->popup_yes = 1;
            return;
        }
    }

    /* The runtime menu consumes BACK to leave adjust mode; when it did not
     * (no adjust active) the hook forwards it to the screen's back edge. */
    if (cmd == APP_CMD_BACK) {
        m->pending_cmd = APP_CMD_NAV_BACK;
    }
}