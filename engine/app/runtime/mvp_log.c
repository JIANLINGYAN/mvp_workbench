/* MVP runtime diagnostics: implementation.
 *
 * Only compiled when MVP_LOG_LEVEL > 0, so a release firmware links neither
 * vsnprintf nor the character-formatting code. The default sink writes to
 * stderr on hosted builds; a board replaces it via MVP_LOG_SINK.
 */
#include "mvp_log.h"

#if MVP_LOG_LEVEL > 0

#include <stdarg.h>
#include <stdio.h>

void mvp_log_default_sink(const char * text)
{
    fputs(text, stderr);
    fputc('\n', stderr);
}

void mvp_log_emit(const char * fmt, ...)
{
    char buffer[192];
    va_list args;
    va_start(args, fmt);
    vsnprintf(buffer, sizeof(buffer), fmt, args);
    va_end(args);
    MVP_LOG_SINK(buffer);
}

#endif /* MVP_LOG_LEVEL > 0 */
