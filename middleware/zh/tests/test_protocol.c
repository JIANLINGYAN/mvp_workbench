/*
 * 协议自检（v2）：字节布局、三种值类型往返、截断、CRC 拒绝、流式重同步。
 * 换平台（大端 CPU / 不同编译器）时先跑它。
 */

/* Wire format tests: byte layout, round-trip, resync, CRC rejection. */
#include <stdio.h>
#include <string.h>

#include "aiui/protocol.h"
#include "aiui/version.h"

static int failures;

#define CHECK(cond) do { \
    if (!(cond)) { printf("  FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); failures++; } \
} while (0)

/* 逐字节检查一帧命令的布局与 CRC 位置：这是跨平台字节一致的地基。 */
static void test_cmd_layout(void)
{
    uint8_t buf[AIUI_FRAME_MAX];
    aiui_cmd c = { .id = 0x0102, .arg = 0x11223344 };
    size_t n = aiui_proto_encode_cmd(buf, sizeof(buf), &c, 0x0007);

    CHECK(n == AIUI_FRAME_HEADER + AIUI_CMD_PAYLOAD + AIUI_FRAME_CRC);
    CHECK(buf[0] == 0xA5);
    CHECK(buf[1] == AIUI_PROTO_VERSION);
    CHECK(buf[2] == AIUI_FRAME_CMD);
    CHECK(buf[3] == 0);
    CHECK(buf[4] == 0x07 && buf[5] == 0x00);          /* seq LE */
    CHECK(buf[6] == 0x06 && buf[7] == 0x00);          /* len LE */
    CHECK(buf[8] == 0x02 && buf[9] == 0x01);          /* id LE */
    CHECK(buf[10] == 0x44 && buf[11] == 0x33 &&
          buf[12] == 0x22 && buf[13] == 0x11);        /* arg LE */
    uint16_t crc = (uint16_t)(buf[14] | (buf[15] << 8));
    CHECK(crc == aiui_crc16(buf, 14));

    aiui_frame f;
    CHECK(aiui_proto_decode(buf, n, &f) == n);
    CHECK(f.type == AIUI_FRAME_CMD);
    CHECK(f.seq == 7);
    CHECK(f.u.cmd.id == 0x0102);
    CHECK(f.u.cmd.arg == 0x11223344);
}

/* 三种值类型各往返一次（int 用负数验证补码；string 现在是指针，
 * 解码后指向 frame 自带的 strbuf）。 */
static void test_state_roundtrip(void)
{
    uint8_t buf[AIUI_FRAME_MAX];
    aiui_frame f;

    aiui_state s;
    memset(&s, 0, sizeof(s));
    s.id = 3;
    s.type = AIUI_VAL_INT;
    s.v.i = -42;
    size_t n = aiui_proto_encode_state(buf, sizeof(buf), &s, 1);
    CHECK(n > 0);
    CHECK(aiui_proto_decode(buf, n, &f) == n);
    CHECK(f.u.state.v.i == -42);

    s.type = AIUI_VAL_BOOL;
    s.v.b = true;
    n = aiui_proto_encode_state(buf, sizeof(buf), &s, 2);
    CHECK(aiui_proto_decode(buf, n, &f) == n);
    CHECK(f.u.state.v.b == true);

    s.type = AIUI_VAL_STR;
    s.v.s = "track-01";
    n = aiui_proto_encode_state(buf, sizeof(buf), &s, 3);
    CHECK(aiui_proto_decode(buf, n, &f) == n);
    CHECK(strcmp(f.u.state.v.s, "track-01") == 0);
}

/* 改坏载荷必须解码失败；截掉一个字节也必须失败（不能越界）。 */
static void test_crc_and_truncation(void)
{
    uint8_t buf[AIUI_FRAME_MAX];
    aiui_frame f;
    aiui_cmd c = { .id = 1, .arg = 2 };
    size_t n = aiui_proto_encode_cmd(buf, sizeof(buf), &c, 0);

    buf[9] ^= 0xFF; /* corrupt payload */
    CHECK(aiui_proto_decode(buf, n, &f) == 0);
    CHECK(aiui_proto_decode(buf, n - 1, &f) == 0);
}

/* 流式解析：垃圾前缀要被丢掉；逐字节喂一帧要解出一次；两帧背靠背要解出两次。 */
static void test_parser(void)
{
    uint8_t a[AIUI_FRAME_MAX], b[AIUI_FRAME_MAX];
    aiui_cmd c1 = { .id = 1, .arg = 10 };
    aiui_event e1 = { .id = 2, .arg = 20 };
    size_t na = aiui_proto_encode_cmd(a, sizeof(a), &c1, 1);
    size_t nb = aiui_proto_encode_event(b, sizeof(b), &e1, 2);

    aiui_parser p;
    aiui_frame f;
    aiui_parser_init(&p);

    /* garbage before the frame must be dropped, then the frame must come out */
    CHECK(aiui_parser_feed(&p, 0x00, &f) == -1);
    CHECK(aiui_parser_feed(&p, 0x13, &f) == -1);

    int got = 0;
    for (size_t i = 0; i < na; i++) {
        int r = aiui_parser_feed(&p, a[i], &f);
        if (r == 1) {
            got++;
            CHECK(f.type == AIUI_FRAME_CMD);
            CHECK(f.u.cmd.arg == 10);
        }
    }
    CHECK(got == 1);

    /* two frames back to back */
    for (size_t i = 0; i < na; i++) (void)aiui_parser_feed(&p, a[i], &f);
    for (size_t i = 0; i < nb; i++) {
        int r = aiui_parser_feed(&p, b[i], &f);
        if (r == 1) {
            got++;
            CHECK(f.type == AIUI_FRAME_EVENT);
            CHECK(f.u.event.arg == 20);
        }
    }
    CHECK(got == 2);
}

/* HELLO 帧携带协议版本和契约版本，握手用。 */
static void test_hello(void)
{
    uint8_t buf[AIUI_FRAME_MAX];
    aiui_frame f;
    size_t n = aiui_proto_encode_hello(buf, sizeof(buf), AIUI_PROTO_VERSION, 7, 0);
    CHECK(n > 0);
    CHECK(aiui_proto_decode(buf, n, &f) == n);
    CHECK(f.type == AIUI_FRAME_HELLO);
    CHECK(f.proto_version == AIUI_PROTO_VERSION);
    CHECK(f.contract_version == 7);
}

/* 跑完所有用例并输出一行 JSON 报告。 */
int main(void)
{
    test_cmd_layout();
    test_state_roundtrip();
    test_crc_and_truncation();
    test_parser();
    test_hello();

    printf("{\"suite\":\"protocol\",\"failures\":%d,\"pass\":%s}\n",
           failures, failures == 0 ? "true" : "false");
    return failures ? 1 : 0;
}
