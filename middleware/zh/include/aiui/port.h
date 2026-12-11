#ifndef AIUI_PORT_H
#define AIUI_PORT_H

#include "aiui/config.h"

#include <stddef.h>
#include <stdint.h>

AIUI_EXTERN_C_BEGIN

/*
 * 端口层：中间件唯一接触"外部世界"的地方。
 *
 * 核心代码不直接调用 malloc / printf / 互斥锁 / 时钟，而是调用下面这几个
 * 函数。这样同一份核心可以跑在 Linux、Windows、FreeRTOS、Zephyr、裸机上。
 *
 * 三种提供方式（选一种链接即可）：
 *
 *   src/port_host.c   有 C 库的环境：malloc + 一个全局互斥锁
 *   src/port_bare.c   无 OS：空锁 + 静态池分配器
 *   你自己的文件      FreeRTOS / Zephyr / RT-Thread / AUTOSAR / 裸机……
 *
 * 在 GCC/Clang 下前两个实现是 __attribute__((weak)) 的：项目里定义一个
 * 同名函数就能静默替换，不需要改 SDK 源码（tests/test_bus.c 就靠这个
 * 验证锁真的被调用了）。
 *
 * 如果连函数调用都不想要，可以定义 AIUI_PORT_INLINE 指向一个头文件，
 * 用宏或 static inline 提供同样的名字，见 PORTING.md 的"内联端口"。
 */

#ifdef AIUI_PORT_INLINE
/* 零开销模式：不链接端口文件，而是包含一个头文件，
 * 由它把下面几个名字定义成宏或 static inline 函数。核心代码不变。 */
#include AIUI_PORT_INLINE
#else
/* 分配/释放。只有 LVGL 适配层和 stdio 剧本加载会用；
 * 总线与协议层完全不用堆。 */
void *aiui_port_alloc(size_t n);
void  aiui_port_free(void *p);

/* 临界区：包住一次总线操作。
 * 单线程（或 M/V 在同一个 task）时可以是空函数；
 * 多 task 时用互斥锁；命令来自中断时可以关中断。
 * 注意：实现必须成对调用，且不要在临界区里做耗时操作。 */
void  aiui_port_lock(void);
void  aiui_port_unlock(void);

/* 诊断日志。可以为空实现；中间件只在出错时调用它。 */
void  aiui_port_log(const char *text);

/* 单调递增的毫秒时钟；平台没有时钟就返回 0。
 * 只有演示/测试辅助会用到，核心总线从不调用。 */
uint32_t aiui_port_tick_ms(void);
#endif /* AIUI_PORT_INLINE */

AIUI_EXTERN_C_END

#endif /* AIUI_PORT_H */
