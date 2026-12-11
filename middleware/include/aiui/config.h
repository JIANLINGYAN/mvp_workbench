#ifndef AIUI_CONFIG_H
#define AIUI_CONFIG_H

/*
 * Compile-time configuration.
 *
 * Override any of these from the build system (-DAIUI_MAX_SUBJECTS=32) or by
 * pointing AIUI_CONFIG_FILE at a project header:
 *
 *     -DAIUI_CONFIG_FILE='"my_aiui_config.h"'
 *
 * Everything in the core is sized by these macros, so the RAM cost is known
 * at compile time: there is no malloc in the bus.
 */

#ifdef AIUI_CONFIG_FILE
#include AIUI_CONFIG_FILE
#endif

/* --- sizes ------------------------------------------------------------ */

#ifndef AIUI_MAX_SUBJECTS
#define AIUI_MAX_SUBJECTS 64
#endif

#ifndef AIUI_MAX_SCREENS
#define AIUI_MAX_SCREENS 8
#endif

#ifndef AIUI_MAX_WIDGETS
#define AIUI_MAX_WIDGETS 96
#endif

/* Bytes kept per string subject, including the NUL. */
#ifndef AIUI_STR_LEN
#define AIUI_STR_LEN 24
#endif

/* Command / event ring depth. Must be a power of two >= 2. */
#ifndef AIUI_CMD_RING
#define AIUI_CMD_RING 32
#endif

#ifndef AIUI_EV_RING
#define AIUI_EV_RING 32
#endif

/* --- features --------------------------------------------------------- */

/* 1 = build the stdio helpers (file loader, stdout report). */
#ifndef AIUI_WITH_STDIO
#define AIUI_WITH_STDIO 1
#endif

/* 1 = the caller links a port implementation (src/port_host.c or its own). */
#ifndef AIUI_WITH_PORT
#define AIUI_WITH_PORT 1
#endif

/* --- compiler helpers ------------------------------------------------- */

#if defined(__GNUC__) || defined(__clang__)
#define AIUI_INLINE static inline __attribute__((always_inline))
#define AIUI_PACKED __attribute__((packed))
#define AIUI_WEAK   __attribute__((weak))
#elif defined(_MSC_VER)
#define AIUI_INLINE static __inline
#define AIUI_PACKED
#define AIUI_WEAK
#else
#define AIUI_INLINE static inline
#define AIUI_PACKED
#define AIUI_WEAK
#endif

#ifdef __cplusplus
#define AIUI_EXTERN_C_BEGIN extern "C" {
#define AIUI_EXTERN_C_END   }
#else
#define AIUI_EXTERN_C_BEGIN
#define AIUI_EXTERN_C_END
#endif

#endif /* AIUI_CONFIG_H */
