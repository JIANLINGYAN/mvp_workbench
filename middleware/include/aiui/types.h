#ifndef AIUI_TYPES_H
#define AIUI_TYPES_H

#include "aiui/config.h"

#include <stdint.h>

#ifndef __cplusplus
#include <stdbool.h>
#endif

AIUI_EXTERN_C_BEGIN

/*
 * Fixed-size wire types. No pointers, no padding-sensitive fields, no LVGL:
 * these are the only structs that cross the M <-> V boundary.
 *
 * They are also what aiui_proto_encode()/decode() serialize, so an M built
 * with MSVC on Windows and a V built with GCC on FreeRTOS agree byte for byte.
 */

typedef uint16_t aiui_id;

#define AIUI_ID_NONE ((aiui_id)0xFFFFu)

typedef enum {
    AIUI_VAL_INT  = 0,
    AIUI_VAL_BOOL = 1,
    AIUI_VAL_STR  = 2
} aiui_val_type;

/* M -> V: the current value of one subject. */
typedef struct {
    aiui_id       id;
    aiui_val_type type;
    union {
        int32_t i;
        bool    b;
        char    s[AIUI_STR_LEN];
    } v;
} aiui_state;

/* V -> M: user intent. Ordered, must not be dropped. */
typedef struct {
    aiui_id id;
    int32_t arg;
} aiui_cmd;

/* V -> M: an input fact that needs a business decision. Ordered. */
typedef struct {
    aiui_id id;
    int32_t arg;
} aiui_event;

AIUI_EXTERN_C_END

#endif /* AIUI_TYPES_H */
