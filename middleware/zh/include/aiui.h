#ifndef AIUI_H
#define AIUI_H

/*
 * aiui —— 面向嵌入式 UI 的小型 MVP 中间件（中文注释阅读版）。
 *
 * 这个目录是正式版 middleware/ 的「逐字注释副本」：
 *   - 代码与 middleware/ 完全一致，只多了中文注释；
 *   - 不参与任何构建、安装、测试；
 *   - 读完后如果发现理解偏差，以 middleware/ 的代码为准。
 *
 * 建议阅读顺序（从"数据长什么样"到"怎么跑起来"）：
 *
 *   1. aiui/types.h      状态/命令/事件三个结构体 —— 整个框架的词汇表
 *   2. aiui/schema.h     契约在运行时的样子：字段名、类型、范围、默认值
 *   3. aiui/config.h     编译期尺寸与特性开关（RAM 预算都在这里）
 *   4. aiui/bus.h        唯一的接缝：状态单向、命令/事件反向
 *   5. aiui/port.h       唯一的外部依赖：分配、加锁、日志、时钟
 *   6. aiui/protocol.h   跨进程/跨 MCU 的字节级帧格式
 *   7. aiui/backend.h    V 侧对测试暴露的最小接口
 *   8. aiui/scenario.h   一份 JSONL 剧本，M/V 两端各跑一遍
 *   9. aiui/lvgl_view.h  可选：把 subject 绑到 LVGL 控件
 *
 * 源码对应关系：
 *   src/bus.c          —— 状态合并 + 环形队列（核心，无 libc）
 *   src/schema.c       —— 名字查找、范围收敛
 *   src/protocol.c     —— 编码/解码/CRC/流式重同步
 *   src/scenario.c     —— 剧本解析 + 两端 runner（无 stdio）
 *   src/scenario_stdio.c —— 可选：读文件 + 往 stdout 打报告
 *   src/port_host.c    —— Linux/Windows/macOS 的端口实现
 *   src/port_bare.c    —— 裸机端口：静态池 + 空锁
 *   src/lvgl_view.c    —— LVGL 适配层：subject ⇄ 控件
 *   src/aiui_util.h    —— 内部字符串/内存小工具（避免依赖 libc）
 *
 * 一句话记住整个设计：
 *   M 只发布"状态值"，V 自己决定"哪个控件读哪个状态"；
 *   所以契约里没有 widget id，页面可以整体重写而业务不动。
 */

#include "aiui/backend.h"
#include "aiui/bus.h"
#include "aiui/config.h"
#include "aiui/port.h"
#include "aiui/protocol.h"
#include "aiui/scenario.h"
#include "aiui/schema.h"
#include "aiui/types.h"
#include "aiui/version.h"

#endif /* AIUI_H */
