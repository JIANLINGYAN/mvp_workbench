#ifndef AIUI_PROTOCOL_H
#define AIUI_PROTOCOL_H

#include "aiui/config.h"
#include "aiui/types.h"

#include <stddef.h>

AIUI_EXTERN_C_BEGIN

/*
 * 线上协议：同一串字节，在任何 CPU / OS / 编译器上含义相同。
 *
 *   +------+---------+------+-------+--------+--------+---------+-------+
 *   | 0xA5 | version | type | flags | seq LE | len LE | payload | crc16 |
 *   +------+---------+------+-------+--------+--------+---------+-------+
 *     1        1        1      1       2        2       len        2
 *
 * 三条硬规则：
 *   1. 多字节整数一律小端（little-endian），整数用补码；
 *   2. 字符串按 AIUI_STR_LEN 定长、NUL 补齐，接收端保证 NUL 结尾；
 *   3. 绝不 memcpy 结构体 —— 结构体的 padding 和字节序是编译器/CPU 相关的，
 *      直接拷结构体会在大端板子或不同编译器之间出错。
 *
 * 方向：
 *   M 侧编码 cmd/event 帧 -> UART/TCP/pipe -> V 侧
 *   V 侧编码 state 帧     -> UART/TCP/pipe -> M 侧
 *
 * 帧里为什么有 seq：给上层做丢包检测/重传/去重留钩子。本层只负责"原样搬"。
 */

#define AIUI_PROTO_MAGIC   0xA5u
#define AIUI_FRAME_HEADER  8u   /* magic+ver+type+flags+seq+len */
#define AIUI_FRAME_CRC     2u
#define AIUI_STATE_PAYLOAD (2u + 1u + 1u + AIUI_STR_LEN) /* id + type + 保留 + 值 */
#define AIUI_CMD_PAYLOAD   6u   /* id(2) + arg(4) */
#define AIUI_EVENT_PAYLOAD 6u
#define AIUI_HELLO_PAYLOAD 4u   /* proto_ver(2) + contract_ver(2) */
#define AIUI_FRAME_MAX     (AIUI_FRAME_HEADER + AIUI_STATE_PAYLOAD + AIUI_FRAME_CRC)

typedef enum {
    AIUI_FRAME_STATE = 1,
    AIUI_FRAME_CMD   = 2,
    AIUI_FRAME_EVENT = 3,
    AIUI_FRAME_HELLO = 4
} aiui_frame_type;

/* 解码后的一帧。type 决定 union 里哪个成员有效。 */
typedef struct {
    uint8_t  type;   /* aiui_frame_type */
    uint16_t seq;
    uint16_t proto_version;    /* 仅 AIUI_FRAME_HELLO 有效 */
    uint16_t contract_version; /* 仅 AIUI_FRAME_HELLO 有效 */
    union {
        aiui_state state;
        aiui_cmd   cmd;
        aiui_event event;
    } u;
} aiui_frame;

/* CRC16-CCITT（多项式 0x1021，初值 0xFFFF，不做反转）。
 * 覆盖"帧头 + 载荷"，不含最后的 CRC 自己。 */
uint16_t aiui_crc16(const uint8_t *data, size_t len);

/* 编码：返回写入的字节数；缓冲区不够返回 0。
 * 调用方保证 buf 至少 AIUI_FRAME_MAX 字节最省心。 */
size_t aiui_proto_encode_state(uint8_t *buf, size_t cap, const aiui_state *s, uint16_t seq);
size_t aiui_proto_encode_cmd(uint8_t *buf, size_t cap, const aiui_cmd *c, uint16_t seq);
size_t aiui_proto_encode_event(uint8_t *buf, size_t cap, const aiui_event *e, uint16_t seq);
size_t aiui_proto_encode_hello(uint8_t *buf, size_t cap, uint16_t proto_ver,
                               uint16_t contract_ver, uint16_t seq);

/* 解码"一整帧"：返回消耗的字节数；数据不完整/校验失败/版本不符返回 0。
 * 注意它不会重同步，流式接收请用下面的 aiui_parser_*。 */
size_t aiui_proto_decode(const uint8_t *buf, size_t len, aiui_frame *out);

/*
 * 流式解析器：一个字节一个字节喂，凑够一帧就吐出来。
 *
 * 返回值：
 *   1  成功解析一帧，*out 有效
 *   0  还缺字节，继续喂
 *  -1  丢掉了 1 个字节（magic 不对 / CRC 错 / 长度非法），继续喂即可
 *
 * 重同步策略：出错时只丢"第一个字节"，然后在新位置重新找 0xA5。
 * 这样即使串口中间插入垃圾数据，也能在不重启的情况下恢复。
 */
typedef struct {
    uint8_t  buf[AIUI_FRAME_MAX];
    uint16_t n;
} aiui_parser;

void aiui_parser_init(aiui_parser *p);
int  aiui_parser_feed(aiui_parser *p, uint8_t byte, aiui_frame *out);

AIUI_EXTERN_C_END

#endif /* AIUI_PROTOCOL_H */
