${GEN_BANNER}
#ifndef APP_CMD_H
#define APP_CMD_H

#ifdef __cplusplus
extern "C" {
#endif

/* Command vocabulary - pure C, no LVGL. Generated from project.json. */
typedef enum {
    APP_CMD_NONE = 0,
${CMD_ENUM}
    APP_CMD_COUNT
} app_cmd_t;

const char * app_cmd_name(app_cmd_t cmd);
app_cmd_t app_cmd_from_name(const char * name);

#ifdef __cplusplus
}
#endif
#endif
