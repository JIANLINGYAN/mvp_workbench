/*
 * Portable string helpers for generated MVP code.
 *
 * strcasecmp() lives in <strings.h>, a POSIX header that several MCU
 * toolchains (newlib-nano builds, some ARM/AURIX SDKs) either omit or ship
 * without the symbol. The generated code only ever needs a case-insensitive
 * equality test against literals, so it carries its own three-line version
 * and links nothing extra.
 */
#ifndef MVP_STR_H
#define MVP_STR_H

#ifdef __cplusplus
extern "C" {
#endif

/** Case-insensitive equality of ASCII identifiers; NULL-safe. */
int mvp_streq_icase(const char * a, const char * b);

#ifdef __cplusplus
}
#endif
#endif /* MVP_STR_H */
