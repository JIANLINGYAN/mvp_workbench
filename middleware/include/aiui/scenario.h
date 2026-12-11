#ifndef AIUI_SCENARIO_H
#define AIUI_SCENARIO_H

#include "aiui/backend.h"
#include "aiui/config.h"
#include "aiui/types.h"

#include <stddef.h>

AIUI_EXTERN_C_BEGIN

/* One JSONL scenario drives both sides. Each runner ignores the lines that
 * are not addressed to it, so a single file is the shared truth:
 *
 *   {"dir":"cmd","cmd":"PUSH"}                       M: command in
 *   {"dir":"event","event":"TICK","arg":16}          M: event in
 *   {"dir":"expect_state","subj":"speed","v":42}     M: assert published state
 *
 *   {"dir":"m2v","subj":"speed","v":42}              V: state in
 *   {"dir":"tap","widget":"btn_ok"}                  V: press
 *   {"dir":"set","widget":"sld_vol","v":9}           V: drag
 *   {"dir":"expect_widget","widget":"lbl_speed","text":"42"}
 *   {"dir":"expect_event","event":"VALUE_CHANGED"}
 *
 * The core runners work on a memory buffer: no FILE, no malloc, no printf.
 * The optional stdio layer in src/scenario_stdio.c reads a file and prints
 * the report to stdout.
 */

typedef struct {
    void (*out)(void *ctx, const char *text);
    void *ctx;
} aiui_report;

typedef struct {
    void (*init)(void);   /* reset model, publish initial state */
    void (*tick)(void);   /* drain cmds/events, run rules, publish */
} aiui_app_hooks;

/* Return the number of failed checks. */
int aiui_run_m_buffer(const char *jsonl, size_t len,
                      const aiui_app_hooks *hooks, const aiui_report *rep);
int aiui_run_v_buffer(const char *jsonl, size_t len,
                      const aiui_backend *be, const aiui_report *rep);

#if AIUI_WITH_STDIO
int aiui_run_m_file(const char *path, const aiui_app_hooks *hooks, const aiui_report *rep);
int aiui_run_v_file(const char *path, const aiui_backend *be, const aiui_report *rep);
void aiui_report_stdout(void *ctx, const char *text);
#endif

AIUI_EXTERN_C_END

#endif /* AIUI_SCENARIO_H */
