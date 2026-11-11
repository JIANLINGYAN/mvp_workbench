${GEN_BANNER}
#ifndef APP_ASSETS_H
#define APP_ASSETS_H

/* View layer (L4): declarations for the image and font assets imported from
 * the design file. The definitions live next to the generated LVGL tree
 * (ui/images/*.c, ui/fonts/*.c). LVGL's own fonts (lv_font_montserrat_20 ...)
 * are declared by lvgl.h and only need to be enabled in lv_conf.h. */

#include "lvgl.h"

#ifdef __cplusplus
extern "C" {
#endif

${IMAGE_DECLARATIONS}

${FONT_DECLARATIONS}

#ifdef __cplusplus
}
#endif
#endif
