#ifndef AIUI_VERSION_H
#define AIUI_VERSION_H

#include "aiui/config.h"

AIUI_EXTERN_C_BEGIN

#define AIUI_VERSION_MAJOR 0
#define AIUI_VERSION_MINOR 3
#define AIUI_VERSION_PATCH 0
#define AIUI_VERSION_STRING "0.3.0"

/* Wire protocol version understood by src/protocol.c. Bump on any layout
 * change: a peer with a different value must refuse the link. */
#define AIUI_PROTO_VERSION 1

const char *aiui_version_string(void);

AIUI_EXTERN_C_END

#endif /* AIUI_VERSION_H */
