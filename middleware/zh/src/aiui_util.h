#ifndef AIUI_UTIL_H
#define AIUI_UTIL_H

/*
 * 内部小工具：核心代码不允许 include <string.h>。
 *
 * 原因很实际：有些嵌入式 C 库只提供精简版 libc，甚至完全没有；
 * 而且不同工具链的 memcpy 可能带架构优化/重定位，在裸机启动早期不可用。
 * 这里用最朴素的字节循环实现，编译器一般会把它优化成一条内联指令，
 * 同时保证"核心库对外零 libc 符号"（make freestanding 会验证这一点）。
 *
 * 所有函数都带 NULL 保护，调用方不用到处判空。
 */

#include "aiui/config.h"

#include <stddef.h>
#include <stdint.h>

/* 逐字节拷贝。不处理重叠区域（本框架没有这种用法）。 */
AIUI_INLINE void aiui_mem_copy(void *dst, const void *src, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    while (n--) *d++ = *s++;
}

/* 清零。用于初始化结构体，避免 padding 里带垃圾（协议编码虽然不拷结构体，
 * 但比较/调试时干净一点更省心）。 */
AIUI_INLINE void aiui_mem_zero(void *dst, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    while (n--) *d++ = 0;
}

/* 按无符号字节比较，返回 <0 / 0 / >0。 */
AIUI_INLINE int aiui_mem_cmp(const void *a, const void *b, size_t n)
{
    const uint8_t *x = (const uint8_t *)a;
    const uint8_t *y = (const uint8_t *)b;
    while (n--) {
        if (*x != *y) return (int)*x - (int)*y;
        x++;
        y++;
    }
    return 0;
}

/* strlen，NULL 当空串处理。 */
AIUI_INLINE size_t aiui_str_len(const char *s)
{
    size_t n = 0;
    if (!s) return 0;
    while (s[n]) n++;
    return n;
}

/* strcmp，NULL 当空串处理；比较的是无符号字节，避免有符号 char 的坑。 */
AIUI_INLINE int aiui_str_cmp(const char *a, const char *b)
{
    if (!a) a = "";
    if (!b) b = "";
    while (*a && *a == *b) { a++; b++; }
    return (int)(uint8_t)*a - (int)(uint8_t)*b;
}

/* 有界拷贝：最多写 n-1 个字符，并且一定以 '\0' 结尾。
 * 这是字符串 subject 的截断规则——超长不报错，直接截断，保证后续
 * strcmp / 协议编码都不会越界。 */
AIUI_INLINE void aiui_str_copy(char *dst, const char *src, size_t n)
{
    size_t i = 0;
    if (!dst || n == 0) return;
    if (src) {
        while (i + 1 < n && src[i]) {
            dst[i] = src[i];
            i++;
        }
    }
    dst[i] = '\0';
}

#endif /* AIUI_UTIL_H */
