${GEN_BANNER}
#include "app_cmd.h"
#include "mvp_str.h"

const char * app_cmd_name(app_cmd_t cmd)
{
    switch (cmd) {
${CMD_NAME_CASES}
        default: return "NONE";
    }
}

app_cmd_t app_cmd_from_name(const char * name)
{
    if (!name) return APP_CMD_NONE;
${CMD_FROM_CASES}
    return APP_CMD_NONE;
}
