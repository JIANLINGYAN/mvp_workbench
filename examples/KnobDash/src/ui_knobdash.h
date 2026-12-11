#ifndef UI_KNOBDASH_H
#define UI_KNOBDASH_H

#include "aiui/lvgl_view.h"

/* Headless (NULL) or on a display owned by the caller (SDL, fbdev...). */
aiui_view *knobdash_ui_create_on(lv_display_t *display);
aiui_view *knobdash_ui_create(void);

#endif /* UI_KNOBDASH_H */
