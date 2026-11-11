/* Migrated from the MVP_USER block of mvp/app_model.c.
 * The generator no longer touches this file. */
#include "app_model.h"
#include <stddef.h>
#include <string.h>
#include <strings.h>

/* MVP_USER_BEGIN */
/* NADIR-9 MINI menu behaviour.
 *
 * The IR carries the MENUS (which rows, which field, what every row does);
 * this block carries the RULES of the device:
 *   UP / DOWN  walk the list (or change the value while adjusting)
 *   PUSH       open a sub screen / enter adjust mode / confirm the popup
 *   BACK       leave adjust mode, go up one level (the IR holds the edges)
 */

static void nadir_clamp_scroll(app_model_t * m, const mvp_menu_t * mu, int focus)
{
    int total = mu->item_count;
    int visible = mu->visible_rows > 0 ? mu->visible_rows : 4;
    int scroll = (int)mvp_field_get(m, mu->scroll_field);
    if (focus < scroll) scroll = focus;
    if (focus >= scroll + visible) scroll = focus - visible + 1;
    if (scroll < 0) scroll = 0;
    if (scroll > total - visible) scroll = total - visible;
    if (scroll < 0) scroll = 0;
    mvp_field_set(m, mu->scroll_field, scroll);
}

static void nadir_step(app_model_t * m, int dir)
{
    const mvp_menu_t * mu = mvp_menu_for(m->screen);
    if (!mu || mu->item_count <= 0) return;
    int focus = (int)mvp_field_get(m, mu->focus_field);
    if (focus < 0) focus = 0;
    if (focus > mu->item_count - 1) focus = mu->item_count - 1;

    if (m->adjusting) {
        const mvp_menu_item_t * it = &mu->items[focus];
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

    /* UP moves up (the index decreases), DOWN moves down. */
    int next = focus - dir;
    if (next < 0) next = 0;
    if (next > mu->item_count - 1) next = mu->item_count - 1;
    if (next == focus) return;
    mvp_field_set(m, mu->focus_field, next);
    nadir_clamp_scroll(m, mu, next);
}

static void nadir_factory_reset(app_model_t * m)
{
    for (int s = 0; s < mvp_menu_count; ++s) {
        const mvp_menu_t * mu = &mvp_menus[s];
        for (int i = 0; i < mu->item_count; ++i) {
            const mvp_menu_item_t * it = &mu->items[i];
            if (it->field >= 0) {
                mvp_field_set(m, it->field, mvp_fields[it->field].init);
            }
        }
    }
}

void model_on_cmd_user(app_model_t * m, app_cmd_t cmd,
                  app_screen_id_t from, app_screen_id_t to)
{
    (void)from; (void)to;
    if (!m) return;

    switch (cmd) {
    case APP_CMD_UP:
        if (m->screen == APP_SCREEN_POPUP_RESET) { m->popup_sel = 0; break; }
        nadir_step(m, +1);
        break;

    case APP_CMD_DOWN:
        if (m->screen == APP_SCREEN_POPUP_RESET) { m->popup_sel = 1; break; }
        nadir_step(m, -1);
        break;

    case APP_CMD_PUSH: {
        if (m->screen == APP_SCREEN_POPUP_RESET) {
            m->pending_cmd = m->popup_sel ? APP_CMD_CANCEL : APP_CMD_RESET;
            break;
        }
        const mvp_menu_t * mu = mvp_menu_for(m->screen);
        if (!mu || mu->item_count <= 0) break;
        int focus = (int)mvp_field_get(m, mu->focus_field);
        if (focus < 0) focus = 0;
        if (focus > mu->item_count - 1) focus = mu->item_count - 1;
        const mvp_menu_item_t * it = &mu->items[focus];
        if (m->adjusting) { m->adjusting = 0; break; }
        if (it->kind == MVP_ITEM_NAV) { m->pending_cmd = it->cmd; break; }
        if (it->kind == MVP_ITEM_TOGGLE || it->kind == MVP_ITEM_VALUE) {
            m->adjusting = 1;
        }
        break;
    }

    case APP_CMD_BACK:
        m->adjusting = 0;
        break;

    case APP_CMD_RESET:
        nadir_factory_reset(m);
        break;

    default:
        break;
    }
}
/* MVP_USER_END */
