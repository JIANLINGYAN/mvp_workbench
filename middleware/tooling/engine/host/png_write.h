#ifndef MVP_PNG_WRITE_H
#define MVP_PNG_WRITE_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * Write an 8-bit RGBA PNG with a stored (uncompressed) deflate stream.
 *
 * No zlib, no libpng: the host ships as a self-contained simulator and the
 * only thing it needs is a pixel-exact file the Python kernel can read. The
 * stored-block encoder is ~80 lines and produces a valid PNG that any decoder
 * (including stdlib `zlib` in Python) accepts.
 *
 * `src` holds `h` rows of `stride` bytes. `bgra` swaps B and R while copying:
 * LVGL stores LV_COLOR_FORMAT_ARGB8888 as B,G,R,A in memory on little-endian,
 * while PNG wants R,G,B,A.
 *
 * Returns false and fills `err` when the file cannot be written.
 */
bool mvp_png_write_rgba(const char * path, int w, int h,
                        const uint8_t * src, int src_stride, bool bgra,
                        char * err, unsigned errsz);

#ifdef __cplusplus
}
#endif

#endif