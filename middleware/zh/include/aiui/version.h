#ifndef AIUI_VERSION_H
#define AIUI_VERSION_H

#include "aiui/config.h"

AIUI_EXTERN_C_BEGIN

/* SDK 版本。语义化版本：主版本.次版本.补丁。 */
#define AIUI_VERSION_MAJOR 0
#define AIUI_VERSION_MINOR 2
#define AIUI_VERSION_PATCH 0
#define AIUI_VERSION_STRING "0.2.0"

/* 线上协议版本，由 src/protocol.c 写进每一帧的帧头。
 *
 * 只要帧的字段布局变了（加字段、改类型、改顺序），这个数字必须 +1。
 * 连接建立时双方交换 HELLO 帧比对：
 *   - proto_ver 不一致 -> 拒绝连接（连字节都解释不了）
 *   - contract_ver 不一致 -> 告警（字段含义可能变了，但帧还能解析）
 *
 * 为什么不复用 AIUI_VERSION_STRING：SDK 可以只改注释/内部实现而协议不变，
 * 两者不是一回事。 */
#define AIUI_PROTO_VERSION 1

const char *aiui_version_string(void);

AIUI_EXTERN_C_END

#endif /* AIUI_VERSION_H */
