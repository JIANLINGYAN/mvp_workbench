/*
 * 线上协议实现（中文阅读版）。
 *
 * 目标：同一串字节，在任何 CPU / 编译器上都含义相同。
 * 所以这里绝不 memcpy 结构体，全部按字节手工拼/拆，多字节整数一律小端。
 *
 * v2 变化：字符串从"内联 24 字节"改成"指针 + 解码落到 frame 自带缓冲"，
 * 于是 aiui_state 从 32 B 降到 12 B（32 位目标）。协议线上仍是定长 24 字节。
 */

#include "aiui/protocol.h"

#include "aiui/version.h"
#include "aiui_util.h"

/* 写 16 位小端（低字节在前）。 */
static void put_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
}

/* 读 16 位小端。 */
static uint16_t get_u16(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

/* 写 32 位小端。有符号数按补码转成 uint32 传输。 */
static void put_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

/* 读 32 位小端。 */
static uint32_t get_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

/* CRC16-CCITT（0x1021，初值 0xFFFF），逐位计算，不查表。
 * 一帧最大 38 字节，开销可忽略。 */
uint16_t aiui_crc16(const uint8_t *data, size_t len)
{
    uint16_t crc = 0xFFFFu;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++) {
            if (crc & 0x8000u) crc = (uint16_t)((crc << 1) ^ 0x1021u);
            else crc = (uint16_t)(crc << 1);
        }
    }
    return crc;
}

/* 每种帧的固定载荷长度。接收端用它做第一道校验。 */
static size_t payload_len(uint8_t type)
{
    switch (type) {
    case AIUI_FRAME_STATE: return AIUI_STATE_PAYLOAD;
    case AIUI_FRAME_CMD:   return AIUI_CMD_PAYLOAD;
    case AIUI_FRAME_EVENT: return AIUI_EVENT_PAYLOAD;
    case AIUI_FRAME_HELLO: return AIUI_HELLO_PAYLOAD;
    default: return 0;
    }
}

/* 公共编码：填帧头（8 B）+ 载荷 + CRC（2 B）。 */
static size_t encode(uint8_t *buf, size_t cap, uint8_t type, uint16_t seq,
                     const uint8_t *payload, size_t payload_n)
{
    size_t total = AIUI_FRAME_HEADER + payload_n + AIUI_FRAME_CRC;
    if (!buf || cap < total || !payload) return 0;

    buf[0] = AIUI_PROTO_MAGIC;
    buf[1] = (uint8_t)AIUI_PROTO_VERSION;
    buf[2] = type;
    buf[3] = 0;
    put_u16(&buf[4], seq);
    put_u16(&buf[6], (uint16_t)payload_n);
    aiui_mem_copy(&buf[AIUI_FRAME_HEADER], payload, payload_n);
    put_u16(&buf[AIUI_FRAME_HEADER + payload_n],
            aiui_crc16(buf, AIUI_FRAME_HEADER + payload_n));
    return total;
}

/* 编码状态帧：id(2) + type(1) + 保留(1) + 值。
 * int 用 4 B，bool 用 1 B，string 拷 AIUI_STR_LEN 字节（从指针读）。 */
size_t aiui_proto_encode_state(uint8_t *buf, size_t cap, const aiui_state *s, uint16_t seq)
{
    uint8_t p[AIUI_STATE_PAYLOAD];
    if (!s) return 0;
    aiui_mem_zero(p, sizeof(p));
    put_u16(&p[0], s->id);
    p[2] = (uint8_t)s->type;
    p[3] = 0;
    switch (s->type) {
    case AIUI_VAL_INT:  put_u32(&p[4], (uint32_t)s->v.i); break;
    case AIUI_VAL_BOOL: p[4] = s->v.b ? 1u : 0u; break;
    case AIUI_VAL_STR:
        if (!s->v.s) return 0;
        aiui_str_copy((char *)&p[4], s->v.s, AIUI_STR_LEN);
        break;
    default: return 0;
    }
    return encode(buf, cap, AIUI_FRAME_STATE, seq, p, sizeof(p));
}

/* 编码命令帧：id(2) + arg(4)。 */
size_t aiui_proto_encode_cmd(uint8_t *buf, size_t cap, const aiui_cmd *c, uint16_t seq)
{
    uint8_t p[AIUI_CMD_PAYLOAD];
    if (!c) return 0;
    put_u16(&p[0], c->id);
    put_u32(&p[2], (uint32_t)c->arg);
    return encode(buf, cap, AIUI_FRAME_CMD, seq, p, sizeof(p));
}

/* 编码事件帧：id(2) + arg(4)。 */
size_t aiui_proto_encode_event(uint8_t *buf, size_t cap, const aiui_event *e, uint16_t seq)
{
    uint8_t p[AIUI_EVENT_PAYLOAD];
    if (!e) return 0;
    put_u16(&p[0], e->id);
    put_u32(&p[2], (uint32_t)e->arg);
    return encode(buf, cap, AIUI_FRAME_EVENT, seq, p, sizeof(p));
}

/* HELLO 帧：协议版本 + 契约版本，握手用。 */
size_t aiui_proto_encode_hello(uint8_t *buf, size_t cap, uint16_t proto_ver,
                               uint16_t contract_ver, uint16_t seq)
{
    uint8_t p[AIUI_HELLO_PAYLOAD];
    put_u16(&p[0], proto_ver);
    put_u16(&p[2], contract_ver);
    return encode(buf, cap, AIUI_FRAME_HELLO, seq, p, sizeof(p));
}

/* 解码一整帧，按"便宜的先做"的顺序校验：
 * 长度 -> magic -> 版本 -> 载荷长度 -> 整帧长度 -> CRC -> 还原 union。
 * 字符串解码进 frame 自带的 strbuf，state.v.s 指向它。 */
size_t aiui_proto_decode(const uint8_t *buf, size_t len, aiui_frame *out)
{
    if (!buf || !out || len < AIUI_FRAME_HEADER + AIUI_FRAME_CRC) return 0;
    if (buf[0] != AIUI_PROTO_MAGIC) return 0;
    if (buf[1] != (uint8_t)AIUI_PROTO_VERSION) return 0;

    uint8_t type = buf[2];
    uint16_t seq = get_u16(&buf[4]);
    uint16_t plen = get_u16(&buf[6]);
    if (plen != payload_len(type)) return 0;

    size_t total = AIUI_FRAME_HEADER + plen + AIUI_FRAME_CRC;
    if (len < total) return 0;
    uint16_t want = get_u16(&buf[AIUI_FRAME_HEADER + plen]);
    if (aiui_crc16(buf, AIUI_FRAME_HEADER + plen) != want) return 0;

    const uint8_t *p = &buf[AIUI_FRAME_HEADER];
    aiui_mem_zero(out, sizeof(*out));
    out->type = type;
    out->seq = seq;

    switch (type) {
    case AIUI_FRAME_STATE:
        out->u.state.id = get_u16(&p[0]);
        out->u.state.type = (aiui_val_type)p[2];
        switch (out->u.state.type) {
        case AIUI_VAL_INT:  out->u.state.v.i = (int32_t)get_u32(&p[4]); break;
        case AIUI_VAL_BOOL: out->u.state.v.b = p[4] != 0; break;
        case AIUI_VAL_STR: {
            /* 逐字节拷进 frame 自带的 strbuf，遇到 NUL 提前结束；
             * 最后一个字节强制 NUL，保证对端发来满长度字符串也安全。
             * 解出来的状态只借用这个指针，frame 生命周期内有效。 */
            char *dst = out->strbuf;
            for (size_t i = 0; i + 1 < AIUI_STR_LEN; i++) {
                dst[i] = (char)p[4 + i];
                if (dst[i] == '\0') break;
            }
            dst[AIUI_STR_LEN - 1] = '\0';
            out->u.state.v.s = dst;
            break;
        }
        default: return 0;
        }
        break;

    case AIUI_FRAME_CMD:
        out->u.cmd.id = get_u16(&p[0]);
        out->u.cmd.arg = (int32_t)get_u32(&p[2]);
        break;

    case AIUI_FRAME_EVENT:
        out->u.event.id = get_u16(&p[0]);
        out->u.event.arg = (int32_t)get_u32(&p[2]);
        break;

    case AIUI_FRAME_HELLO:
        out->proto_version = get_u16(&p[0]);
        out->contract_version = get_u16(&p[2]);
        break;

    default:
        return 0;
    }
    return total;
}

/* 初始化流式解析器。 */
void aiui_parser_init(aiui_parser *p)
{
    if (p) p->n = 0;
}

/* 丢掉缓冲区第一个字节并前移（重同步的最小动作）。 */
static void drop_first(aiui_parser *p)
{
    if (p->n <= 1) {
        p->n = 0;
        return;
    }
    for (uint16_t i = 1; i < p->n; i++) p->buf[i - 1] = p->buf[i];
    p->n--;
}

/* 喂一个字节：1=解出一帧，0=还缺数据，-1=丢了字节。
 * 缓冲头必须是 magic，否则丢一个字节重新找。 */
int aiui_parser_feed(aiui_parser *p, uint8_t byte, aiui_frame *out)
{
    if (!p) return -1;
    if (p->n == 0 && byte != AIUI_PROTO_MAGIC) return -1;

    if (p->n >= AIUI_FRAME_MAX) drop_first(p);
    p->buf[p->n++] = byte;

    /* resync on a bad magic at the head */
    if (p->buf[0] != AIUI_PROTO_MAGIC) {
        drop_first(p);
        return -1;
    }
    if (p->n < AIUI_FRAME_HEADER) return 0;

    uint8_t type = p->buf[2];
    uint16_t plen = get_u16(&p->buf[6]);
    if (plen != payload_len(type)) {
        drop_first(p);
        return -1;
    }
    size_t total = AIUI_FRAME_HEADER + plen + AIUI_FRAME_CRC;
    if (p->n < total) return 0;

    size_t used = aiui_proto_decode(p->buf, p->n, out);
    if (used == 0) {
        drop_first(p);
        return -1;
    }
    /* consume the frame, keep any trailing bytes */
    for (uint16_t i = (uint16_t)used; i < p->n; i++) p->buf[i - (uint16_t)used] = p->buf[i];
    p->n = (uint16_t)(p->n - used);
    return 1;
}
