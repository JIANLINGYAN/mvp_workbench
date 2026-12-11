/*
 * 有 OS 的端口实现：Linux / Windows / macOS / WSL / QNX……
 *
 * 只做四件事：
 *   - 分配/释放：直接用 C 库 malloc/free
 *   - 加锁：一个全局互斥锁（Windows 用 CRITICAL_SECTION，其它用 pthread）
 *   - 日志：写 stderr
 *   - 时钟：单调毫秒
 *
 * 所有函数都是 weak 的：项目里定义同名函数就能替换掉其中任意一个，
 * 不需要改 SDK 源码。
 */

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
/* Windows 的 CRITICAL_SECTION 需要先初始化；
 * pthread 用静态初始化器，这里留空。 */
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
/* Windows 的 CRITICAL_SECTION 需要先初始化；
 * pthread 用静态初始化器，这里留空。 */
static void lock_init(void) {}
#endif

/* 直接用 C 库堆。 */
AIUI_WEAK void *aiui_port_alloc(size_t n)
{
    return malloc(n);
}

/* 对应 free。 */
AIUI_WEAK void aiui_port_free(void *p)
{
    free(p);
}

/* 进入临界区。Windows 首次调用时惰性初始化。 */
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

/* 离开临界区。 */
AIUI_WEAK void aiui_port_unlock(void)
{
#if defined(_WIN32)
    LeaveCriticalSection(&g_cs);
#else
    pthread_mutex_unlock(&g_mtx);
#endif
}

/* 诊断日志走 stderr：stdout 留给报告/数据，别混在一起。 */
AIUI_WEAK void aiui_port_log(const char *text)
{
    if (text) fputs(text, stderr);
}

/* 单调毫秒时钟。
 * Windows 用 GetTickCount64（开机毫秒数），POSIX 用 CLOCK_MONOTONIC
 * （不受系统时间调整影响）。 */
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
