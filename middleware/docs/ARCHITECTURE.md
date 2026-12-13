> **状态（2026-12）**：本文件仍是运行时契约（subject / command / event、分层、线程、协议）的规范；
> 产品级的设计优先工作流、固定 HTML 原型与批准门禁见 `WORKFLOW.md` 与 `PROTO-SPEC.md`。
> 仓库组织：`middleware/`（组件）+ `test_examples/`（示例）+ `tools/`（本地工具链）；见 `REPO-LAYOUT.md`。

# 架构规范

> 本文件是规范性文档：任何页面、生成器、测试都必须遵守。
> SDK 用法见 `middleware/README.md`，移植见 `middleware/PORTING.md`。

## 1. 一句话

**M（业务）和 V（LVGL 页面）只通过「状态 + 事实」通信；LVGL 只属于 V。**

```
        ┌──────────── M / app（纯 C，无 LVGL）────────────┐
        │  模型状态   规则/状态机   user hooks            │
        └──────▲───────────────────────────┬──────────────┘
               │ cmd / event (V→M)         │ subject (M→V, latest-wins)
        ┌──────┴──── aiui bus ─────────────┴──────────────┐
        │  定长消息  环形队列  锁由端口层决定              │
        │  （跨进程时换成 aiui/protocol.h 的帧）           │
        └──────▲───────────────────────────┬──────────────┘
               │                           │
        ┌──────┴──────── V / LVGL（可独立跑）─────────────┐
        │  页面树（谁拥有：页面作者/AI）                   │
        │  绑定表：widget 属性 ⇄ subject；widget 事件 → cmd │
        │  瞬时状态：hover/pressed/scroll/anim（不上报）    │
        └──────────────────────────────────────────────────┘
```

## 2. 契约三要素

| 要素 | 方向 | 语义 | 传输保证 |
|---|---|---|---|
| **subject** | M → V | 权威状态的当前值 | latest-wins，可合并、可丢中间值 |
| **command** | V → M | 用户意图（按键、编码器、点击） | 有序，不可丢 |
| **event** | V → M | 需要业务判断的输入事实（值变化、页面就绪） | 有序，不可丢 |

规则：

1. **契约里不出现 widget id、坐标、颜色、字体**。
2. 瞬时 UI 状态不进契约；V 可以本地反应，但不能本地做业务决定。
3. 只有输入类字段允许双向（`AIUI_BIND_SLIDER` / `VALUE_EVENT`），其余单向。
4. 默认值、范围、名字只在 `contract.json` 里写一次，两端 include 同一份生成物。

## 3. 分层与依赖方向

```
port  ←  bus/protocol  ←  scenario  ←  app(M)
                      ←  lvgl_view ←  page(V)
```

- 允许：`app` → `aiui`；`page` → `aiui/lvgl_view` + `lvgl`。
- 禁止：`app` 出现 `lvgl.h` / `lv_obj_t` / 任何 `ui_*.h`。
- 禁止：`page` 出现业务判断（阈值、状态机、导航规则）。
- `lvgl_view` 只做机械映射：subject → 控件属性、控件事件 → 命令；不写业务。

## 4. 端口层（唯一外部依赖）

核心只调用：

```c
aiui_port_alloc / free / lock / unlock / log / tick_ms
```

- 单线程或同 task：lock/unlock 可为空。
- 多 task：互斥锁或关中断，由端口实现决定。
- 裸机：`src/port_bare.c` 提供静态池，bus/protocol 完全不用堆。
- 验证：`make -C middleware freestanding` 必须只留下 `aiui_*` 未定义符号。

## 5. 线程与执行模型

- LVGL **不是线程安全的**：所有 `lv_*` 只在 UI task。
- UI task 每帧：`aiui_view_pump()`（抽干状态 → 写 subject → `lv_timer_handler`）。
- 其他 task 只 `aiui_post_cmd/event`；bus 内部已包锁。
- 高频状态（旋钮/滑条）由 bus 合并；不要在 V 侧每帧全量刷新。
- 双向绑定的回声由两层挡住：V 侧 `applying` 标志 + bus 的 same-value 丢弃。

## 6. 跨进程 / 跨 MCU

- 帧格式见 `aiui/protocol.h`：`magic | ver | type | flags | seq | len | payload | crc16`。
- 显式小端、定长、CRC16-CCITT；与 CPU/编译器/结构体 padding 无关。
- 连接建立先交换 `HELLO`（proto_ver + contract_ver），不匹配就拒绝。
- 传输层（UART/TCP/pipe）只负责搬帧；状态帧可丢，命令帧需要时加 ack。

## 7. 边界：谁可以改什么

| 区域 | 归属 | 可以改 | 不可以 |
|---|---|---|---|
| `contract/contract.json` | 应用作者 | 增字段/命令/事件（改完重新生成） | 手改生成物 |
| `app_rules.c`（M） | 应用作者 | 规则、状态机、导航 | include LVGL |
| `ui_*.c`（V） | 页面作者 / AI | 布局、样式、动画、绑定表 | 写业务判断 |
| `middleware/` | SDK | 通过 PR | 引入 OS/libc 依赖 |

## 8. 测试矩阵

|  | 假 V | 真 V |
|---|---|---|
| **真 M** | `test-m`（毫秒级） | SDL 仿真 + 截图 |
| **录制流** | 契约断言 | `test-v` 回放 + 像素基线 |

必跑项（每次改页面）：编译 `-Werror`、每屏 create/show/destroy、每个绑定触发一次、
每个命令有来源、每个 subject 至少写一次。

## 9. 反模式

1. ❌ 把 `lv_obj_t*` 或 widget 名传进 M。
2. ❌ 在非 UI 线程调 `lv_*`。
3. ❌ 用"每帧全量 set 控件"代替绑定。
4. ❌ 状态里塞 UI 概念（`focus` 可以，`highlight_color` 不行）。
5. ❌ 契约没有版本号。
6. ❌ 让 AI 直接写 LVGL C 作为页面主路径（应写声明式页面 + 闭环校验）。
