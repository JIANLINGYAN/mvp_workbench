/* USER CODE - the generator creates this file once and never touches it again.
 *
 * KnobDash model logic: the part of the reference demo that is neither a
 * generated binding nor generic menu behaviour.
 *
 * Entering SETTINGS always restarts at the first row (the reference resets
 * focus + editing when ENTER opens the page), and leaving the page drops the
 * editing state, so a half-edited row never survives a page change.
 */
#include "app_model_hooks.h"

void model_on_cmd_user(app_model_t * m, app_cmd_t cmd,
                       app_screen_id_t from, app_screen_id_t to)
{
    (void)cmd;

    if (to == APP_SCREEN_SETTINGS && from != APP_SCREEN_SETTINGS) {
        m->focus_settings = 0;
        m->adjust_settings = 0;
    }
    if (to != APP_SCREEN_SETTINGS) {
        m->adjust_settings = 0;
    }
}
