${GEN_BANNER}
/* Generated from project.json UI fine-tuning. Empty when nothing was edited. */
#include "view_overrides.h"
#include "ui.h"

void view_apply_overrides(aidogui_ui_t * ui)
{
    if (!ui) return;
${OVERRIDE_BLOCKS}
}
