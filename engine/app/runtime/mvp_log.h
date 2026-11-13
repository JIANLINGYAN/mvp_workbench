/*
 * MVP runtime diagnostics.
 *
 * Firmware must not link printf/puts just to trace navigation, so logging is
 * OFF by default and compiles to nothing. Enable it per build:
 *
 *     -DMVP_LOG_LEVEL=1        errors only
 *     -DMVP_LOG_LEVEL=2        + navigation / command traces (the useful one)
 *
 * A board can also redirect the sink (RTT, UART, a ring buffer) by defining
 * MVP_LOG_SINK before including this header, or by defining MVP_LOG_LEVEL=0
 * and implementing mvp_log_emit() itself.
 *
 * Deliberately dependency-free: no stdio unless a level > 0 is compiled in.
 */
#ifndef MVP_LOG_H
#define MVP_LOG_H

#ifdef __cplusplus
extern "C" {
#endif

/* 0 = silent (default), 1 = errors, 2 = + flow traces */
#ifndef MVP_LOG_LEVEL
#  ifdef MVP_LOG_ENABLE
#    define MVP_LOG_LEVEL 2
#  else
#    define MVP_LOG_LEVEL 0
#  endif
#endif

#if MVP_LOG_LEVEL > 0

/* The sink. Board ports override this with their own implementation. */
#ifndef MVP_LOG_SINK
#  define MVP_LOG_SINK mvp_log_default_sink
#endif

void mvp_log_default_sink(const char * text);

#if MVP_LOG_LEVEL >= 2
#  define MVP_LOG_TRACE(...) mvp_log_emit(__VA_ARGS__)
#else
#  define MVP_LOG_TRACE(...) ((void)0)
#endif

#define MVP_LOG_ERROR(...) mvp_log_emit(__VA_ARGS__)

void mvp_log_emit(const char * fmt, ...);

#else /* MVP_LOG_LEVEL == 0: everything compiles to nothing */

#define MVP_LOG_TRACE(...) ((void)0)
#define MVP_LOG_ERROR(...) ((void)0)
#define mvp_log_emit(...) ((void)0)

#endif

#ifdef __cplusplus
}
#endif
#endif /* MVP_LOG_H */
