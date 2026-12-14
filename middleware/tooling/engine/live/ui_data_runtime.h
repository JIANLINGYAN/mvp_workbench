#ifndef AIUI_LIVE_UI_DATA_RUNTIME_H
#define AIUI_LIVE_UI_DATA_RUNTIME_H

/*
 * Data-driven live runtime: the generated ui_runtime.h surface, but the widget
 * tree comes from a ``ui.bin`` file loaded through the C loader (ui_data.h)
 * instead of compiled-in ui_screens.c.  Used by the sandbox simulator created
 * by ``middleware/generator/aiui/live.py``.
 *
 * Hot reload (UI-BIN v1, LVGL 9.5.0):
 *   - read the new bin, ``aiui_ui_reload()`` swaps the db (old db is freed);
 *   - the old aiui_view is destroyed and a new one is created from the new db
 *     (lvgl_view keeps widget/observer state in the view, so it cannot survive
 *     a db swap);
 *   - the current screen is preserved by *name* (index fallback) and subject
 *     values are re-published from the M-side cache so widget state survives;
 *   - on a bad bin the old db/view are untouched and the last good UI stays.
 *
 * One active view per process (same limitation as lvgl_view/ui_data).
 */

#include "aiui/lvgl_view.h"
#include "aiui/ui_data.h"
#include "lvgl.h"

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ui.bin path.  Default: $AIUI_LIVE_UI_BIN, else "ui.bin" next to the cwd. */
void        aiui_ui_set_bin_path(const char *path);
const char *aiui_ui_bin_path(void);

/* Same surface as the generated ui_runtime.h (data-driven backend). */
aiui_view *aiui_ui_create(lv_display_t *disp);
void       aiui_ui_destroy(void);
void       aiui_ui_pump(void);
const char *aiui_ui_text(const char *widget);
int32_t    aiui_ui_value(const char *widget);
void       aiui_ui_tap(const char *widget);
void       aiui_ui_set_value(const char *widget, int32_t value);
int        aiui_ui_screen(void);
int        aiui_ui_screen_by_name(const char *name);
int        aiui_ui_set_screen(int index);
int        aiui_ui_hit_test(int x, int y, char *name, size_t cap);
aiui_view *aiui_ui_view(void);
const aiui_ui_db *aiui_ui_data(void);

/* Hot reload from aiui_ui_bin_path().  On success returns 0 and writes a JSON
 * object into ``info``: {"ok":true,"ms":N,"count":N,"screen":N,
 * "screens":N,"subjects":N}.  On failure returns -1 and the previous UI stays
 * loaded/visible; ``info`` carries {"ok":false,"code":N,"message":"..."}. */
int aiui_ui_reload_from_file(char *info, size_t cap);

/* Sim-side metrics of the last reload. */
void aiui_ui_reload_metrics(uint32_t *count, uint32_t *last_ms, int *ok);

#ifdef __cplusplus
}
#endif

#endif /* AIUI_LIVE_UI_DATA_RUNTIME_H */
