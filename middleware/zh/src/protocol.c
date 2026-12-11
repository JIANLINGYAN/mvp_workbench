#include "aiui/protocol.h"

#include "aiui/version.h"
#include "aiui_util.h"

/*
 * 线上协议实现。
 *
 * 设计目标只有一个：**同一串字节，在任何机器上含义相同**。
 * 所以这里不 memcpy 结构体，全部用显式的 put_u16/put_u32 按小端拼字节；
 * 接收端也逐字节还原。大端 CPU、不同编译器、不同 padding 都不会影响结果。
 */

/* ---- 小端读写 --------------------------------------------------------- */

/* 把 16 位写成小端：低字节在前。 */
static void put_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
}

/* 从小端读 16 位。先转 uint16_t 再移位，避免整型提升出意外。 */
static uint16_t get_u16(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

/* 32 位同理。有符号数按补码直接转 uint32_t 传输，接收端再转回来。 */
static void put_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static uint32_t get_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

/* ---- CRC -------------------------------------------------------------- */

/*
 * CRC16-CCITT：多项式 0x1021，初值 0xFFFF，逐位计算（不查表）。
 *
 * 选它是因为实现只有几行、不需要 512 字节的表，适合小 MCU。
 * 每帧最大 38 字节，逐位算的开销可以忽略。
 */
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

/* 每种帧的载荷长度是固定的。接收端用它做第一道校验：
 * 长度对不上说明要么 type 错了，要么两端协议版本不一致。 */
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

/* ---- 编码 ------------------------------------------------------------- */

/*
 * 所有编码函数的公共部分：填帧头 + 拷载荷 + 算 CRC。
 *
 * 帧头 8 字节：
 *   [0] magic  0xA5
 *   [1] 协议版本
 *   [2] 帧类型
 *   [3] flags（保留，当前恒 0；将来可以放"需要 ack"之类）
 *   [4..5] seq，小端
 *   [6..7] 载荷长度，小端
 *
 * CRC 覆盖"帧头 + 载荷"，放在最后两字节。
 */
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

/*
 * 编码一条状态帧。
 *
 * 载荷固定 28 字节：
 *   [0..1] subject id
 *   [2]    值类型
 *   [3]    保留（对齐用，也方便将来扩展）
 *   [4..]  值：int 用 4 字节；bool 用 1 字节；string 用 AIUI_STR_LEN 字节
 *
 * 为什么 string 也固定长度：解码端不需要"先读长度再分配"，协议更简单，
 * 代价是短字符串会浪费一点带宽。对 24 字节的字段名/短文本完全可接受。
 */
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
    case AIUI_VAL_STR:  aiui_str_copy((char *)&p[4], s->v.s, AIUI_STR_LEN); break;
    default: return 0;
    }
    return encode(buf, cap, AIUI_FRAME_STATE, seq, p, sizeof(p));
}

/* 编码一条命令帧：id(2) + arg(4)。 */
size_t aiui_proto_encode_cmd(uint8_t *buf, size_t cap, const aiui_cmd *c, uint16_t seq)
{
    uint8_t p[AIUI_CMD_PAYLOAD];
    if (!c) return 0;
    put_u16(&p[0], c->id);
    put_u32(&p[2], (uint32_t)c->arg);
    return encode(buf, cap, AIUI_FRAME_CMD, seq, p, sizeof(p));
}

/* 编码一条事件帧：结构同命令。 */
size_t aiui_proto_encode_event(uint8_t *buf, size_t cap, const aiui_event *e, uint16_t seq)
{
    uint8_t p[AIUI_EVENT_PAYLOAD];
    if (!e) return 0;
    put_u16(&p[0], e->id);
    put_u32(&p[2], (uint32_t)e->arg);
    return encode(buf, cap, AIUI_FRAME_EVENT, seq, p, sizeof(p));
}

/*
 * HELLO 帧：连接建立时双方先交换这个。
 * 载荷 4 字节 = 协议版本 + 契约版本。
 * 上层据此决定：版本不同是拒绝连接，还是只告警。
 */
size_t aiui_proto_encode_hello(uint8_t *buf, size_t cap, uint16_t proto_ver,
                               uint16_t contract_ver, uint16_t seq)
{
    uint8_t p[AIUI_HELLO_PAYLOAD];
    put_u16(&p[0], proto_ver);
    put_u16(&p[2], contract_ver);
    return encode(buf, cap, AIUI_FRAME_HELLO, seq, p, sizeof(p));
}

/* ---- 解码 ------------------------------------------------------------- */

/*
 * 解码一整帧。
 *
 * 校验顺序（便宜的先做）：
 *   1. 长度够不够放帧头+CRC
 *   2. magic 对不对
 *   3. 协议版本对不对
 *   4. 载荷长度和 type 是否匹配
 *   5. 整帧长度够不够
 *   6. CRC 对不对
 *   7. 按 type 还原 union
 *
 * 任何一步失败都返回 0，并且不修改 *out（调用方可以安全地忽略）。
 * 注意：这个函数不会重同步；流式数据请用 aiui_parser_feed。
 */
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
            /* 逐字节拷贝，遇到 NUL 提前结束；最后一个字节强制 NUL，
             * 保证即使对端发来满长度字符串也不会越界/不终止。 */
            char *dst = out->u.state.v.s;
            for (size_t i = 0; i + 1 < AIUI_STR_LEN; i++) {
                dst[i] = (char)p[4 + i];
                if (dst[i] == '\0') break;
            }
            dst[AIUI_STR_LEN - 1] = '\0';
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

/* ---- 流式解析 --------------------------------------------------------- */

void aiui_parser_init(aiui_parser *p)
{
    if (p) p->n = 0;
}

/* 丢掉缓冲区第一个字节，把后面的前移。
 * 这是"重同步"的最小动作：只丢一个字节，然后重新找 magic。 */
static void drop_first(aiui_parser *p)
{
    if (p->n <= 1) {
        p->n = 0;
        return;
    }
    for (uint16_t i = 1; i < p->n; i++) p->buf[i - 1] = p->buf[i];
    p->n--;
}

/*
 * 喂一个字节。
 *
 * 状态机非常朴素：缓冲区第一个字节必须是 magic；不是就丢一个再试。
 * 这样即使串口上混入日志文本、或者上一帧丢了几个字节，也能自动恢复。
 *
 * 返回：1=解出一帧，0=还缺数据，-1=丢了字节（调用方继续喂即可）。
 */
int aiui_parser_feed(aiui_parser *p, uint8_t byte, aiui_frame *out)
{
    if (!p) return -1;
    /* 空缓冲区时，不是 magic 的字节直接扔，省一次拷贝。 */
    if (p->n == 0 && byte != AIUI_PROTO_MAGIC) return -1;

    /* 防御：正常不会走到这里（长度非法会被提前丢掉），
     * 但万一状态坏了，丢一个字节重新开始，避免数组越界。 */
    if (p->n >= AIUI_FRAME_MAX) drop_first(p);
    p->buf[p->n++] = byte;

    /* 缓冲区头不是 magic：丢一个字节，下一轮继续找。 */
    if (p->buf[0] != AIUI_PROTO_MAGIC) {
        drop_first(p);
        return -1;
    }
    if (p->n < AIUI_FRAME_HEADER) return 0;

    uint8_t type = p->buf[2];
    uint16_t plen = get_u16(&p->buf[6]);
    if (plen != payload_len(type)) {
        /* 长度非法：说明这个 0xA5 只是巧合，丢掉重找。 */
        drop_first(p);
        return -1;
    }
    size_t total = AIUI_FRAME_HEADER + plen + AIUI_FRAME_CRC;
    if (p->n < total) return 0;

    size_t used = aiui_proto_decode(p->buf, p->n, out);
    if (used == 0) {
        /* CRC 错：丢一个字节重同步。 */
        drop_first(p);
        return -1;
    }
    /* 成功：把这一帧从缓冲区移走，保留后面可能已经收到的下一帧字节。 */
    for (uint16_t i = (uint16_t)used; i < p->n; i++) p->buf[i - (uint16_t)used] = p->buf[i];
    p->n = (uint16_t)(p->n - used);
    return 1;
}
