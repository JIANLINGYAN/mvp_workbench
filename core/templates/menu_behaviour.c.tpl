${GEN_BANNER}
#include "app_model.h"
#include <stddef.h>

/* Generic embedded-menu behaviour, derived from the IR screen menus.
 *
 * This is the rule set every list screen shares, so it does NOT belong in the
 * project's own code:
 *
 *   UP / DOWN   move the focus (and keep it inside the visible window), or
 *               change the value / flip the toggle of the focused row while
 *               the menu is in adjust mode
 *   PUSH        leave adjust mode, open the sub screen of a "nav" row, enter
 *               adjust mode on a "toggle" / "value" row
 *   BACK        leave adjust mode
 *
 * The command ids come from the menu spec (up_command / down_command /
 * push_command / back_command), so a device that names its keys differently
 * only has to say so in the IR. A command that is not declared in the project
 * maps to APP_CMD_NONE, which never matches.
 *
 * mvp_menu_handle() returns true when it consumed the command. The generated
 * model shell then skips the project hook, so the two never double-handle a
 * key press.
 */

static void mvp_menu_clamp_scroll(app_model_t * m, const mvp_menu_t * mu,
                                  int focus)
{
    if (mu->scroll_field < 0) return;
    int total = mu->item_count;
    int visible = mu->visible_rows > 0 ? mu->visible_rows : 1;
    int scroll = (int)mvp_field_get(m, mu->scroll_field);
    if (focus < scroll) scroll = focus;
    if (focus >= scroll + visible) scroll = focus - visible + 1;
    if (scroll < 0) scroll = 0;
    if (scroll > total - visible) scroll = total - visible;
    if (scroll < 0) scroll = 0;
    mvp_field_set(m, mu->scroll_field, scroll);
}

static int mvp_menu_focus(const app_model_t * m, const mvp_menu_t * mu)
{
    if (mu->focus_field < 0) return 0;
    int focus = (int)mvp_field_get(m, mu->focus_field);
    if (focus < 0) focus = 0;
    if (focus > mu->item_count - 1) focus = mu->item_count - 1;
    return focus;
}

static bool mvp_menu_adjusting(const app_model_t * m, const mvp_menu_t * mu)
{
    if (mu->adjust_field < 0) return false;
    return mvp_field_get(m, mu->adjust_field) != 0.0;
}

static void mvp_menu_step(app_model_t * m, const mvp_menu_t * mu, int dir)
{
    if (mu->item_count <= 0) return;
    int focus = mvp_menu_focus(m, mu);

    if (mvp_menu_adjusting(m, mu)) {
        const mvp_menu_item_t * it = &mu->items[focus];
        if (it->field < 0) return;
        if (it->kind == MVP_ITEM_VALUE) {
            double v = mvp_field_get(m, it->field);
            double nv = v + (double)it->step * dir;
            if (nv < it->min) nv = it->min;
            if (nv > it->max) nv = it->max;
            mvp_field_set(m, it->field, nv);
        } else if (it->kind == MVP_ITEM_TOGGLE) {
            mvp_field_set(m, it->field, dir > 0 ? 1 : 0);
        }
        return;
    }

    /* UP moves the focus up (the index decreases), DOWN moves it down. */
    int next = focus - dir;
    if (next < 0) next = 0;
    if (next > mu->item_count - 1) next = mu->item_count - 1;
    if (next == focus) return;
    mvp_field_set(m, mu->focus_field, next);
    mvp_menu_clamp_scroll(m, mu, next);
}

static void mvp_menu_push(app_model_t * m, const mvp_menu_t * mu)
{
    if (mu->item_count <= 0) return;
    int focus = mvp_menu_focus(m, mu);
    const mvp_menu_item_t * it = &mu->items[focus];

    if (mvp_menu_adjusting(m, mu)) {
        mvp_field_set(m, mu->adjust_field, 0);
        return;
    }
    if (it->kind == MVP_ITEM_NAV) {
        /* Ask the Presenter for the row's command. The Model never navigates
         * itself: it sets pending_cmd and the Presenter dispatches it. */
        if (it->cmd != APP_CMD_NONE) m->pending_cmd = it->cmd;
        return;
    }
    if (it->kind == MVP_ITEM_TOGGLE || it->kind == MVP_ITEM_VALUE) {
        if (mu->adjust_field >= 0) {
            mvp_field_set(m, mu->adjust_field, 1);
        } else if (it->kind == MVP_ITEM_TOGGLE && it->field >= 0) {
            /* No adjust field declared: a toggle flips immediately. */
            mvp_field_set(m, it->field,
                          mvp_field_get(m, it->field) != 0.0 ? 0 : 1);
        }
    }
}

bool mvp_menu_handle(app_model_t * m, app_cmd_t cmd)
{
    if (!m) return false;
    const mvp_menu_t * mu = mvp_menu_for(m->screen);
    if (!mu) return false;

    if (mu->up_cmd != APP_CMD_NONE && cmd == mu->up_cmd) {
        mvp_menu_step(m, mu, +1);
        return true;
    }
    if (mu->down_cmd != APP_CMD_NONE && cmd == mu->down_cmd) {
        mvp_menu_step(m, mu, -1);
        return true;
    }
    if (mu->push_cmd != APP_CMD_NONE && cmd == mu->push_cmd) {
        /* A "plain" row has no menu action: do NOT consume the command, so the
         * project hook still sees it. That is how a row opens an overlay or any
         * other product-specific behaviour without becoming a screen. */
        if (mvp_menu_focus(m, mu) >= 0 &&
            mvp_menu_focus(m, mu) < mu->item_count &&
            mu->items[mvp_menu_focus(m, mu)].kind == MVP_ITEM_PLAIN) {
            return false;
        }
        mvp_menu_push(m, mu);
        return true;
    }
    if (mu->back_cmd != APP_CMD_NONE && cmd == mu->back_cmd) {
        if (mu->adjust_field >= 0) mvp_field_set(m, mu->adjust_field, 0);
        return true;
    }
    return false;
}

void mvp_menu_reset_all(app_model_t * m)
{
    if (!m) return;
    for (int s = 0; s < mvp_menu_count; ++s) {
        const mvp_menu_t * mu = &mvp_menus[s];
        for (int i = 0; i < mu->item_count; ++i) {
            int f = mu->items[i].field;
            if (f >= 0) mvp_field_set(m, f, mvp_fields[f].init);
        }
    }
}
