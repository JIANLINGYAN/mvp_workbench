#ifndef AIUI_UTIL_H
#define AIUI_UTIL_H

/* Internal helpers: the core must not include <string.h>, because some
 * embedded C libraries ship a reduced one or none at all. These are tiny
 * enough for the compiler to inline into a loop memcpy/memcmp. */

#include "aiui/config.h"

#include <stddef.h>
#include <stdint.h>

AIUI_INLINE void aiui_mem_copy(void *dst, const void *src, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    while (n--) *d++ = *s++;
}

AIUI_INLINE void aiui_mem_zero(void *dst, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    while (n--) *d++ = 0;
}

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

AIUI_INLINE size_t aiui_str_len(const char *s)
{
    size_t n = 0;
    if (!s) return 0;
    while (s[n]) n++;
    return n;
}

AIUI_INLINE int aiui_str_cmp(const char *a, const char *b)
{
    if (!a) a = "";
    if (!b) b = "";
    while (*a && *a == *b) { a++; b++; }
    return (int)(uint8_t)*a - (int)(uint8_t)*b;
}

/* Copy at most n-1 bytes and always NUL terminate. */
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
