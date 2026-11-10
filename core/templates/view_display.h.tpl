${GEN_BANNER}
#ifndef MVP_VIEW_DISPLAY_H
#define MVP_VIEW_DISPLAY_H

#include "app_model.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Push the model fields into the widgets bound to them. */
void mvp_view_display_apply(const app_model_t * m);

#ifdef __cplusplus
}
#endif
#endif
