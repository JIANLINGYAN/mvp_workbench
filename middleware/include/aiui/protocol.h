#ifndef AIUI_PROTOCOL_H
#define AIUI_PROTOCOL_H

#include "aiui/config.h"
#include "aiui/types.h"

#include <stddef.h>

AIUI_EXTERN_C_BEGIN

/*
 * Portable wire format: the same bytes on any CPU, OS and compiler.
 *
 *   +------+---------+------+-------+--------+--------+---------+-------+
 *   | 0xA5 | version | type | flags | seq LE | len LE | payload | crc16 |
 *   +------+---------+------+-------+--------+--------+---------+-------+
 *     1        1        1      1       2        2       len        2
 *
 * All multi-byte fields are little-endian, integers are two's complement,
 * strings are NUL padded to AIUI_STR_LEN. No struct is memcpy'd, so padding
 * and endianness of the host never leak into the link.
 *
 * Usage:
 *   M side: encode cmd/event frames -> UART/TCP/pipe -> V side
 *   V side: encode state frames     -> UART/TCP/pipe -> M side
 */

#define AIUI_PROTO_MAGIC   0xA5u
#define AIUI_FRAME_HEADER  8u
#define AIUI_FRAME_CRC     2u
#define AIUI_STATE_PAYLOAD (2u + 1u + 1u + AIUI_STR_LEN)
#define AIUI_CMD_PAYLOAD   6u
#define AIUI_EVENT_PAYLOAD 6u
#define AIUI_HELLO_PAYLOAD 4u
#define AIUI_FRAME_MAX     (AIUI_FRAME_HEADER + AIUI_STATE_PAYLOAD + AIUI_FRAME_CRC)

typedef enum {
    AIUI_FRAME_STATE = 1,
    AIUI_FRAME_CMD   = 2,
    AIUI_FRAME_EVENT = 3,
    AIUI_FRAME_HELLO = 4
} aiui_frame_type;

typedef struct {
    uint8_t  type;   /* aiui_frame_type */
    uint16_t seq;
    uint16_t proto_version;    /* AIUI_FRAME_HELLO only */
    uint16_t contract_version; /* AIUI_FRAME_HELLO only */
    union {
        aiui_state state;
        aiui_cmd   cmd;
        aiui_event event;
    } u;
    /* 解码字符串的落点：out->u.state.v.s 会指向这里。
     * aiui_state 本身只借用指针，所以解码必须由调用方提供一块缓冲；
     * 这块就在 frame 里，随 frame（通常是栈变量）一起存活。 */
    char strbuf[AIUI_STR_LEN];
} aiui_frame;

uint16_t aiui_crc16(const uint8_t *data, size_t len);

/* Return the number of bytes written, 0 when the buffer is too small. */
size_t aiui_proto_encode_state(uint8_t *buf, size_t cap, const aiui_state *s, uint16_t seq);
size_t aiui_proto_encode_cmd(uint8_t *buf, size_t cap, const aiui_cmd *c, uint16_t seq);
size_t aiui_proto_encode_event(uint8_t *buf, size_t cap, const aiui_event *e, uint16_t seq);
size_t aiui_proto_encode_hello(uint8_t *buf, size_t cap, uint16_t proto_ver,
                               uint16_t contract_ver, uint16_t seq);

/* Decode one complete frame. Returns bytes consumed, 0 when invalid/short. */
size_t aiui_proto_decode(const uint8_t *buf, size_t len, aiui_frame *out);

/* Incremental parser: feed bytes from a stream, get frames out.
 *  1 = a frame was decoded into *out
 *  0 = need more bytes
 * -1 = a byte was dropped (bad magic/CRC/oversize); keep feeding */
typedef struct {
    uint8_t  buf[AIUI_FRAME_MAX];
    uint16_t n;
} aiui_parser;

void aiui_parser_init(aiui_parser *p);
int  aiui_parser_feed(aiui_parser *p, uint8_t byte, aiui_frame *out);

AIUI_EXTERN_C_END

#endif /* AIUI_PROTOCOL_H */
