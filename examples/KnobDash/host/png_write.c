/**
 * Minimal PNG writer (8-bit RGBA, stored deflate blocks) for the simulator.
 *
 * Why stored blocks: the workbench must not grow a zlib/libpng dependency just
 * to save a screenshot. A stored-block zlib stream is bigger on disk
 * (~4 bytes/pixel + 5 bytes per 64 KiB block) but needs no compression code,
 * and the pixel diff is computed from the decoded pixels anyway.
 *
 * Reference: RFC 2083 (PNG), RFC 1950 (zlib), RFC 1951 (deflate).
 */

#include "png_write.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---- CRC-32 (PNG chunk checksum) ---------------------------------------- */

static uint32_t g_crc_table[256];
static int g_crc_ready = 0;

static void crc_init(void)
{
    if (g_crc_ready) return;
    for (uint32_t n = 0; n < 256; ++n) {
        uint32_t c = n;
        for (int k = 0; k < 8; ++k) {
            c = (c & 1) ? (0xEDB88320u ^ (c >> 1)) : (c >> 1);
        }
        g_crc_table[n] = c;
    }
    g_crc_ready = 1;
}

static uint32_t crc32_update(uint32_t crc, const uint8_t * data, size_t len)
{
    crc_init();
    crc ^= 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc = g_crc_table[(crc ^ data[i]) & 0xFFu] ^ (crc >> 8);
    }
    return crc ^ 0xFFFFFFFFu;
}

/* ---- Adler-32 (zlib stream checksum) ------------------------------------ */

static uint32_t adler32_update(uint32_t adler, const uint8_t * data, size_t len)
{
    uint32_t a = adler & 0xFFFFu;
    uint32_t b = (adler >> 16) & 0xFFFFu;
    for (size_t i = 0; i < len; ++i) {
        a = (a + data[i]) % 65521u;
        b = (b + a) % 65521u;
    }
    return (b << 16) | a;
}

/* ---- byte buffer -------------------------------------------------------- */

typedef struct {
    uint8_t * data;
    size_t len;
    size_t cap;
} buf_t;

static bool buf_reserve(buf_t * b, size_t extra)
{
    if (b->len + extra <= b->cap) return true;
    size_t want = b->cap ? b->cap : 4096;
    while (want < b->len + extra) want *= 2;
    uint8_t * next = (uint8_t *)realloc(b->data, want);
    if (!next) return false;
    b->data = next;
    b->cap = want;
    return true;
}

static bool buf_put(buf_t * b, const void * src, size_t n)
{
    if (!buf_reserve(b, n)) return false;
    memcpy(b->data + b->len, src, n);
    b->len += n;
    return true;
}

static bool buf_u32be(buf_t * b, uint32_t v)
{
    uint8_t out[4] = {
        (uint8_t)(v >> 24), (uint8_t)(v >> 16), (uint8_t)(v >> 8), (uint8_t)v
    };
    return buf_put(b, out, 4);
}

static void buf_free(buf_t * b)
{
    free(b->data);
    b->data = NULL;
    b->len = b->cap = 0;
}

/* ---- chunks ------------------------------------------------------------- */

static bool put_chunk(FILE * f, const char * type, const uint8_t * data, size_t len)
{
    uint8_t head[8];
    uint32_t n = (uint32_t)len;
    head[0] = (uint8_t)(n >> 24);
    head[1] = (uint8_t)(n >> 16);
    head[2] = (uint8_t)(n >> 8);
    head[3] = (uint8_t)n;
    memcpy(head + 4, type, 4);
    if (fwrite(head, 1, 8, f) != 8) return false;

    uint32_t crc = crc32_update(0, (const uint8_t *)type, 4);
    if (len) {
        crc = crc32_update(crc, data, len);
        if (fwrite(data, 1, len, f) != len) return false;
    }
    uint8_t tail[4] = {
        (uint8_t)(crc >> 24), (uint8_t)(crc >> 16), (uint8_t)(crc >> 8), (uint8_t)crc
    };
    return fwrite(tail, 1, 4, f) == 4;
}

/* ---- public ------------------------------------------------------------- */

bool mvp_png_write_rgba(const char * path, int w, int h,
                        const uint8_t * src, int src_stride, bool bgra,
                        char * err, unsigned errsz)
{
    if (!path || !src || w <= 0 || h <= 0) {
        snprintf(err, errsz, "invalid png arguments");
        return false;
    }

    /* Raw scanlines: filter byte 0 + RGBA. */
    size_t row_bytes = (size_t)w * 4u;
    size_t raw_len = (size_t)h * (row_bytes + 1u);
    uint8_t * raw = (uint8_t *)malloc(raw_len);
    if (!raw) {
        snprintf(err, errsz, "out of memory (%u bytes)", (unsigned)raw_len);
        return false;
    }
    for (int y = 0; y < h; ++y) {
        const uint8_t * s = src + (size_t)y * (size_t)src_stride;
        uint8_t * d = raw + (size_t)y * (row_bytes + 1u);
        *d++ = 0; /* filter: none */
        if (bgra) {
            for (int x = 0; x < w; ++x) {
                d[0] = s[2]; /* R <- B,G,R,A */
                d[1] = s[1];
                d[2] = s[0];
                d[3] = s[3];
                s += 4;
                d += 4;
            }
        } else {
            memcpy(d, s, row_bytes);
        }
    }

    /* zlib wrapper: 0x78 0x01 then stored deflate blocks. */
    buf_t z = {0};
    bool ok = buf_put(&z, "\x78\x01", 2);
    size_t offset = 0;
    while (ok && offset < raw_len) {
        size_t chunk = raw_len - offset;
        if (chunk > 65535u) chunk = 65535u;
        bool final = (offset + chunk) >= raw_len;
        uint8_t head[5];
        head[0] = final ? 1 : 0; /* BFINAL, BTYPE=00 */
        head[1] = (uint8_t)(chunk & 0xFF);
        head[2] = (uint8_t)((chunk >> 8) & 0xFF);
        head[3] = (uint8_t)(~chunk & 0xFF);
        head[4] = (uint8_t)((~chunk >> 8) & 0xFF);
        ok = buf_put(&z, head, 5) && buf_put(&z, raw + offset, chunk);
        offset += chunk;
    }
    if (ok) {
        ok = buf_u32be(&z, adler32_update(1, raw, raw_len));
    }
    free(raw);
    if (!ok) {
        buf_free(&z);
        snprintf(err, errsz, "out of memory while encoding");
        return false;
    }

    FILE * f = fopen(path, "wb");
    if (!f) {
        buf_free(&z);
        snprintf(err, errsz, "cannot create %s", path);
        return false;
    }

    uint8_t ihdr[13];
    ihdr[0] = (uint8_t)(w >> 24); ihdr[1] = (uint8_t)(w >> 16);
    ihdr[2] = (uint8_t)(w >> 8);  ihdr[3] = (uint8_t)w;
    ihdr[4] = (uint8_t)(h >> 24); ihdr[5] = (uint8_t)(h >> 16);
    ihdr[6] = (uint8_t)(h >> 8);  ihdr[7] = (uint8_t)h;
    ihdr[8] = 8;  /* bit depth */
    ihdr[9] = 6;  /* colour type: RGBA */
    ihdr[10] = 0; /* compression */
    ihdr[11] = 0; /* filter */
    ihdr[12] = 0; /* interlace */

    static const uint8_t sig[8] = {0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A};
    bool wrote = fwrite(sig, 1, 8, f) == 8
        && put_chunk(f, "IHDR", ihdr, sizeof(ihdr))
        && put_chunk(f, "IDAT", z.data, z.len)
        && put_chunk(f, "IEND", NULL, 0);
    buf_free(&z);
    if (fclose(f) != 0) wrote = false;
    if (!wrote) {
        snprintf(err, errsz, "write failed: %s", path);
        return false;
    }
    return true;
}