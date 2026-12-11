/* Hosted port: Linux, Windows, macOS, WSL, QNX...
 * Uses the C library and one global mutex. Every symbol is weak, so a project
 * can override just one of them (e.g. a logging hook) without forking. */
#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif

#include "aiui/port.h"

#include <stdio.h>
#include <stdlib.h>

#if defined(_WIN32)
#include <windows.h>
static CRITICAL_SECTION g_cs;
static int g_cs_ready;
static void lock_init(void)
{
    if (!g_cs_ready) {
        InitializeCriticalSection(&g_cs);
        g_cs_ready = 1;
    }
}
#else
#include <pthread.h>
#include <time.h>
static pthread_mutex_t g_mtx = PTHREAD_MUTEX_INITIALIZER;
static void lock_init(void) {}
#endif

AIUI_WEAK void *aiui_port_alloc(size_t n)
{
    return malloc(n);
}

AIUI_WEAK void aiui_port_free(void *p)
{
    free(p);
}

AIUI_WEAK void aiui_port_lock(void)
{
#if defined(_WIN32)
    lock_init();
    EnterCriticalSection(&g_cs);
#else
    lock_init();
    pthread_mutex_lock(&g_mtx);
#endif
}

AIUI_WEAK void aiui_port_unlock(void)
{
#if defined(_WIN32)
    LeaveCriticalSection(&g_cs);
#else
    pthread_mutex_unlock(&g_mtx);
#endif
}

AIUI_WEAK void aiui_port_log(const char *text)
{
    if (text) fputs(text, stderr);
}

AIUI_WEAK uint32_t aiui_port_tick_ms(void)
{
#if defined(_WIN32)
    return (uint32_t)GetTickCount64();
#else
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;
    return (uint32_t)((uint64_t)ts.tv_sec * 1000u + (uint64_t)ts.tv_nsec / 1000000u);
#endif
}
