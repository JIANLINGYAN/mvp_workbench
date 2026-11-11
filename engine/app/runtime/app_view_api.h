#ifndef APP_VIEW_API_H
#define APP_VIEW_API_H

/* Pure-C view-refresh interface. Implemented by app_bridge.c (view layer),
 * stubbed in headless presenter tests. */
#include "app_model.h"

#ifdef __cplusplus
extern "C" {
#endif

void mvp_view_refresh(const app_model_t * m);

#ifdef __cplusplus
}
#endif
#endif
