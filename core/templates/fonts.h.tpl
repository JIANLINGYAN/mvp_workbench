${GEN_BANNER}
#ifndef MVP_FONTS_H
#define MVP_FONTS_H

/* View layer (L4): declarations for fonts converted from the design file.
 * LVGL's own fonts (lv_font_montserrat_20 ...) are declared by lvgl.h and
 * only need to be enabled in lv_conf.h. */

#include "lvgl.h"

#ifdef __cplusplus
extern "C" {
#endif

${FONT_DECLARATIONS}

#ifdef __cplusplus
}
#endif
#endif
