/* Migrated from the MVP_USER block of mvp/view_apply.c.
 * The generator no longer touches this file. */
#include "view_apply.h"
#include "ui.h"
#include <stdio.h>

/* MVP_USER_BEGIN */
/* The confirmation popup is not a list: it has two buttons, and the selected
 * one is painted here (highlight #add1ec, dark text). */
static void nadir_paint_button(lv_obj_t * box, lv_obj_t * text, bool selected)
{
    if (box && lv_obj_is_valid(box)) {
        lv_obj_set_style_bg_color(box,
            selected ? lv_color_hex(0xADD1EC) : lv_color_hex(0x202830),
            LV_PART_MAIN);
        lv_obj_set_style_border_color(box,
            selected ? lv_color_hex(0xADD1EC) : lv_color_hex(0xFFFFFF),
            LV_PART_MAIN);
    }
    if (text && lv_obj_is_valid(text)) {
        lv_obj_set_style_text_color(text,
            selected ? lv_color_hex(0x202830) : lv_color_hex(0xFFFFFF),
            LV_PART_MAIN);
    }
}

void view_apply_user(const app_model_t * m)
{
    if (!m) return;
    if (m->screen != APP_SCREEN_POPUP_RESET) return;
    bool sel_yes = (m->popup_sel == 0);
    nadir_paint_button(aidogui_ui.popup_reset.popup_yes,
                       aidogui_ui.popup_reset.popup_yes_label, sel_yes);
    nadir_paint_button(aidogui_ui.popup_reset.popup_no,
                       aidogui_ui.popup_reset.popup_no_label, !sel_yes);
}
/* MVP_USER_END */
