${GEN_BANNER}
#ifndef MVP_CONFIG_H
#define MVP_CONFIG_H

/* Data-only config surface generated from project.json.
 * Firmware engineers edit VALUES here (or override via mvp_set_var at runtime);
 * do not rewrite the generator output by hand for structure changes — change the IR.
 *
 * Include mvp_app.h for the runtime API. This header is the wire-up checklist.
 */

#include <stdint.h>
#include "mvp_app.h"

#ifdef __cplusplus
extern "C" {
#endif

/* --------------------------------------------------------------------------
 * WHAT YOU MUST WIRE
 * --------------------------------------------------------------------------
 * 1. Build: compile mvp/ + ui/ + runtime/ + user/ against your LVGL 9.x tree.
 * 2. Boot:  lv_init() -> register display/indev -> mvp_init() -> loop
 *           { lv_timer_handler(); mvp_tick(now_ms); }
 * 3. Events: map hardware to mvp_send_cmd(...), e.g. encoder CW -> MVP_CMD_UP.
 * 4. Vars:   push product telemetry with mvp_set_var(MVP_VAR_*, value).
 * 5. Boot screen: bootstrap is ${BOOTSTRAP_NAME} (MVP_SCREEN_${BOOTSTRAP_NAME}).
 *    To change boot, edit the IR bootstrap flag and regenerate — do not patch C.
 * 6. Runtime-only (not generated as static tables): LVGL animations / timers
 *    you add in user hooks or the board app. Generated code has no ticking
 *    animations beyond what mvp_tick reserves.
 */

/* ---- Demo code switch --------------------------------------------------
 * The example ships bench animation (a drifting speed, a wall clock, a
 * software dimmer) so the ui moves on the desk. On a real device those parts
 * are replaced by the product's own signals, so the upper computer (the IO
 * console) can turn them off and rebuild: the project then runs only on
 * externally supplied values.
 *
 * MVP_DEMO_SIMULATION 1 = the bench simulation is compiled in
 *                    0 = only externally supplied values (rebuild required)
 * ---------------------------------------------------------------------- */
#ifndef MVP_DEMO_SIMULATION
#define MVP_DEMO_SIMULATION ${DEMO_SIMULATION}
#endif

/* ---- Commands (human label + enum) ------------------------------------ */
${CMD_LABELS}

/* Widget -> command bindings (who fires what). Empty when IR has none —
 * then the product wires hardware directly via mvp_send_cmd. */
${BIND_TABLE}

/* ---- Model fields (C type, init, display bindings) -------------------- */
${FIELD_TABLE}

/* Display bindings: field -> widget + format (informational #defines). */
${DISPLAY_BIND_TABLE}

/* ---- Screens ---------------------------------------------------------- */
${SCREEN_TABLE}
#define MVP_BOOTSTRAP_SCREEN MVP_SCREEN_${BOOTSTRAP_NAME}

/* Navigation edges (from, on, to) — author in IR; listed here for the board. */
${FLOW_TABLE}

#ifdef __cplusplus
}
#endif
#endif
