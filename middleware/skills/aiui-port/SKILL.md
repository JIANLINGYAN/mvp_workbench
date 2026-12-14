---
name: aiui-port
description: Move an aiui-generated MVP from the PC simulator to a target device (FreeRTOS/Zephyr/RT-Thread/bare metal), wiring the same subjects/commands/events over UART/TCP. Use after aiui verify is green on the legacy generated-C path.
---

# aiui port：设备端只接消息

> 当前里程碑：port 针对 **legacy HTML → 生成 C** 工程（`aiui verify` 绿后）。
> live 路径尚无固件 C codegen（`firmware codegen pending`）；`ui.bin` + C loader
> 是未来 data-driven 固件路径的交接物，但本里程碑不提供 `aiui port` 流程。

## 边界

- M/P 与 V 只通过 subject / cmd / event 通信；设备侧不要 include LVGL 到 model。
- UI task 每帧调用 `aiui_view_pump()`；其他 task 只 `aiui_post_cmd/event`。
- 跨进程/跨 MCU：用 `middleware/include/aiui/protocol.h` 的帧（magic/ver/type/seq/len/crc16）。
- 传输层（UART/TCP/pipe）只搬字节，不解析控件。

## 步骤

1. `aiui verify` 绿；把 `contract/gen/aiui`、`ui/`、`app/`、`middleware/` 加进设备工程。
2. 实现 5 个端口函数：alloc/free/lock/unlock/log/tick；或链接 `port_bare.c`。
3. 在 UI task 里初始化 `aiui_view_create` + 每帧 `aiui_view_pump`。
4. 在业务 task 里跑 `aiui_app_tick`（或把 presenter 接到你的状态机）。
5. 传输：启动 HELLO（proto_ver/contract_ver），再收/发帧；状态可丢，命令/事件不可丢。
6. 用同一份场景（`tests/scenarios/gen`）在设备上回放；对不上先查契约版本/字符串生命周期。
7. 记录：RAM/Flash/帧耗时/栈，和 `budget.json` 对比。

## 检查

- [ ] model 侧没有 `lvgl.h` / `lv_obj_t*`；
- [ ] 非 UI task 不调用 `lv_*`；
- [ ] 字符串 subject 的指针活到被消费；
- [ ] 屏幕切换先建后删；
- [ ] `SCREEN_READY` 有处理者（或明确不需要）；
- [ ] 命令队列溢出计数为 0。
