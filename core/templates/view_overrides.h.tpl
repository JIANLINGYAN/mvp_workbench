${GEN_BANNER}
#ifndef VIEW_OVERRIDES_H
#define VIEW_OVERRIDES_H

#include "aidogui_objects.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Apply workbench fine-tuning (project.json props vs source_props) to the
 * imported UI tree. The imported C sources are NEVER modified. */
void view_apply_overrides(aidogui_ui_t * ui);

#ifdef __cplusplus
}
#endif
#endif
