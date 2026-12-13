#ifndef AIUI_REVIEW_PANEL_H
#define AIUI_REVIEW_PANEL_H

#include "lvgl.h"
#include "aiui.h"
#include "sim_app.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    REVIEW_KIND_COMMAND = 0,
    REVIEW_KIND_EVENT,
    REVIEW_KIND_SUBJECT,
    REVIEW_KIND_SCREEN,
} review_kind;

typedef enum {
    REVIEW_CONTROL_BUTTON = 0,
    REVIEW_CONTROL_SLIDER,
    REVIEW_CONTROL_SWITCH,
    REVIEW_CONTROL_NUMBER,
    REVIEW_CONTROL_SELECT,
} review_control_kind;

typedef struct {
    const char *id;
    const char *screen;
    const char *label;
    const char *hint;
    const char *group;
    const char *unit;
    const char *widget;
    int kind;              /* review_kind */
    int control;           /* review_control_kind */
    aiui_id target;        /* command/event/subject id, or screen index */
    int32_t min;
    int32_t max;
    int order;
    int primary;
    int danger;
} review_control_def;

typedef struct {
    const char *id;
    const char *label;
    int order;
} review_group_def;

typedef struct {
    const char *screen;
    const char *step;
    const char *expect;
    const char *control;
} review_step_def;

typedef struct {
    const char *title;
    const char *input_label;
    const char *report_hint;
    const review_control_def *controls;
    int n_controls;
    const review_group_def *groups;
    int n_groups;
    const review_step_def *steps;
    int n_steps;
} review_panel_def;

extern const review_panel_def REVIEW_PANEL;

/* Build the panel under parent.  app is the generated sim_app; it supplies
 * post_cmd/post_event/set_state/set_screen and the current state. */
void review_panel_create(lv_obj_t *parent, const sim_app_t *app);

/* Headless smoke test: build controls and exercise one command button. */
int review_panel_selftest(const sim_app_t *app);

/* Human decision.  Writes acceptance.json next to the executable/cwd. */
int review_panel_decision(int accept, const char *note);

#ifdef __cplusplus
}
#endif
#endif
