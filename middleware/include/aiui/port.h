#ifndef AIUI_PORT_H
#define AIUI_PORT_H

#include "aiui/config.h"

#include <stddef.h>
#include <stdint.h>

AIUI_EXTERN_C_BEGIN

/*
 * The only place the middleware touches the outside world.
 *
 * The core never calls malloc, printf, mutex or clock directly. It calls these
 * five functions. You provide them by linking one of:
 *
 *   src/port_host.c   hosted C library (Linux, Windows, macOS, WSL, QNX...)
 *   src/port_bare.c   no OS: no-op lock/log + a static pool allocator
 *   your own file     FreeRTOS, Zephyr, RT-Thread, AUTOSAR, bare metal...
 *
 * On GCC/Clang the hosted and bare implementations are weak, so a strong
 * definition in your project silently replaces them without editing the SDK.
 *
 * Set AIUI_WITH_PORT=0 if every call site is replaced by a macro instead
 * (see PORTING.md, "inline port").
 */

#ifdef AIUI_PORT_INLINE
/* Optional zero-overhead mode: instead of linking a port file, point
 * AIUI_PORT_INLINE at a header that defines the five names as macros or
 * static inline functions. The core is unchanged. */
#include AIUI_PORT_INLINE
#else
void *aiui_port_alloc(size_t n);
void  aiui_port_free(void *p);

/* Critical section around one bus operation. No-op when single threaded. */
void  aiui_port_lock(void);
void  aiui_port_unlock(void);

/* Optional: called for internal diagnostics. May be a no-op. */
void  aiui_port_log(const char *text);

/* Optional: monotonic milliseconds, 0 if the platform has no clock.
 * Used only by the demo helpers, never by the core bus. */
uint32_t aiui_port_tick_ms(void);
#endif /* AIUI_PORT_INLINE */

AIUI_EXTERN_C_END

#endif /* AIUI_PORT_H */
