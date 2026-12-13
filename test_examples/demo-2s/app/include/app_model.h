/* @generated from the approved prototype's contract - do not edit */
#ifndef AIUI_APP_MODEL_H
#define AIUI_APP_MODEL_H
#include <stdint.h>
#include <stdbool.h>
#include "aiui/config.h"

typedef struct {
    int32_t target_c;
    int32_t mode;
    const char *status;
    int32_t brightness;
    bool child_lock;
} app_model_t;

void app_model_init(app_model_t *m);
void app_model_publish(const app_model_t *m);

#endif
