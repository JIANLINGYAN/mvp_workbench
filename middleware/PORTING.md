# 移植指南（Porting）

这个 SDK 的目标：**同一份源码，在 Linux / Windows / FreeRTOS / Zephyr / RT-Thread /
裸机上编译出的行为完全一致**。做法是把"外面世界"压缩成 5 个函数，其余全是纯 C99。

已经验证过的硬指标（不是口号）：

```bash
gcc -std=c99 -ffreestanding -fno-builtin -DAIUI_WITH_STDIO=0 -Iinclude -c src/{bus,schema,scenario,protocol}.c
nm -u *.o | sort -u
#   U aiui_*          <- 只有 SDK 自己的符号
#   U aiui_port_*     <- 只有端口层
# 没有任何 libc 符号（没有 memcpy / malloc / printf / strlen）
```

---

## 1. 端口层：5 个函数

```c
void     *aiui_port_alloc(size_t n);
void      aiui_port_free(void *p);
void      aiui_port_lock(void);
void      aiui_port_unlock(void);
void      aiui_port_log(const char *text);     /* 可为空 */
uint32_t  aiui_port_tick_ms(void);             /* 可为 0；core 不调用 */
```

| 文件 | 用途 |
|---|---|
| `src/port_host.c` | Linux / Windows / macOS / WSL：malloc + 全局互斥锁 + 日志 + 单调时钟 |
| `src/port_bare.c` | 无 OS：静态池分配器 + 空锁 + 空日志 |
| 你自己的 `port_xxx.c` | FreeRTOS / Zephyr / RT-Thread / AUTOSAR / 裸机 |

`port_host.c` 和 `port_bare.c` 在 GCC/Clang 下都是 `__attribute__((weak))`，
所以你只要在自己的工程里定义一个同名函数，就能**不改 SDK** 覆盖掉它
（`tests/test_bus.c` 就是这么验证锁是否被调用的）。

---

## 2. FreeRTOS

```c
/* port_freertos.c */
#include "aiui/port.h"
#include "FreeRTOS.h"
#include "task.h"
#include "semphr.h"

static SemaphoreHandle_t g_mtx;

void *aiui_port_alloc(size_t n) { return pvPortMalloc(n); }
void  aiui_port_free(void *p)   { vPortFree(p); }

void aiui_port_lock(void)
{
    if (!g_mtx) g_mtx = xSemaphoreCreateMutex();
    xSemaphoreTake(g_mtx, portMAX_DELAY);
}
void aiui_port_unlock(void) { xSemaphoreGive(g_mtx); }

void aiui_port_log(const char *t) { if (t) vLoggingPrintf("%s", t); }
uint32_t aiui_port_tick_ms(void)  { return (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS); }
```

- 如果 M 与 V 在**同一个 task**，把 lock/unlock 换成空函数即可（省 2 次调用）。
- 如果 V 在中断里发命令，用 `xSemaphoreGiveFromISR` + `portYIELD_FROM_ISR`，
  或改用 `taskENTER_CRITICAL()`（短临界区，注意别在里面做重活）。

## 3. Zephyr

```c
#include "aiui/port.h"
#include <zephyr/kernel.h>

K_MUTEX_DEFINE(g_aiui_mtx);

void *aiui_port_alloc(size_t n) { return k_malloc(n); }
void  aiui_port_free(void *p)   { k_free(p); }
void  aiui_port_lock(void)      { k_mutex_lock(&g_aiui_mtx, K_FOREVER); }
void  aiui_port_unlock(void)    { k_mutex_unlock(&g_aiui_mtx); }
void  aiui_port_log(const char *t) { if (t) printk("%s", t); }
uint32_t aiui_port_tick_ms(void) { return k_uptime_get_32(); }
```

## 4. 裸机（无 OS、无堆）

`src/port_bare.c` 已经给了静态池实现，直接编进去即可：

```
AIUI_BARE_POOL_SIZE  默认 4096 字节
AIUI_BARE_ALIGN      默认 8
```

只有 `aiui_view_create()` / `scenario_stdio` 会用到 alloc；**bus / protocol 一行 malloc 都没有**，
所以纯逻辑侧可以完全不用堆。

单线程、关中断场景下 lock/unlock 是空的。如果命令来自中断：

```c
void aiui_port_lock(void)   { __disable_irq(); }
void aiui_port_unlock(void) { __enable_irq(); }
```

（注意嵌套：真实的项目里用保存/恢复 PRIMASK 的写法，别直接 enable。）

## 5. 内联端口（零开销）

不想多一层函数调用时，用头文件替换：

```c
/* my_port.h */
#define aiui_port_lock()   taskENTER_CRITICAL()
#define aiui_port_unlock() taskEXIT_CRITICAL()
#define aiui_port_log(t)   ((void)0)
#define aiui_port_alloc(n) pvPortMalloc(n)
#define aiui_port_free(p)  vPortFree(p)
#define aiui_port_tick_ms() 0u
```

构建时加：

```
-DAIUI_PORT_INLINE='"my_port.h"'
```

`aiui/port.h` 会改为包含你的头文件，SDK 源码不需要改。

---

## 6. 跨 OS / 跨进程：线上协议

`aiui/protocol.h` 定义的是**字节级**格式，与 CPU、编译器、结构体 padding 无关：

```
+------+---------+------+-------+--------+--------+---------+-------+
| 0xA5 | version | type | flags | seq LE | len LE | payload | crc16 |
+------+---------+------+-------+--------+--------+---------+-------+
  1        1        1      1       2        2       len        2
```

| type | payload |
|---|---|
| 1 STATE | id:u16, type:u8, pad:u8, value(4B 或 `AIUI_STR_LEN` 字节) |
| 2 CMD   | id:u16, arg:i32 |
| 3 EVENT | id:u16, arg:i32 |
| 4 HELLO | proto_ver:u16, contract_ver:u16 |

- 整数小端、补码；字符串 NUL 补齐。
- CRC16-CCITT（0x1021，初值 0xFFFF），覆盖 header+payload。
- 发送端：`aiui_proto_encode_state/cmd/event()`。
- 接收端：逐字节喂 `aiui_parser_feed()`，它会自动重同步（坏 magic / 坏 CRC / 超长都会丢 1 字节重找）。
- 连接建立时双方先交换 HELLO：`proto_ver` 不等就拒绝；`contract_ver` 不等就告警（字段可能已变）。

典型用法：

```c
/* V 侧（GUI 进程/MCU） */
uint8_t frame[AIUI_FRAME_MAX];
aiui_cmd c = { .id = AIUI_CMD_UP, .arg = 0 };
size_t n = aiui_proto_encode_cmd(frame, sizeof(frame), &c, seq++);
uart_write(frame, n);

/* M 侧 */
aiui_parser p;
aiui_frame f;
aiui_parser_init(&p);
while (uart_read_byte(&b)) {
    if (aiui_parser_feed(&p, b, &f) == 1 && f.type == AIUI_FRAME_CMD)
        aiui_post_cmd(f.u.cmd.id, f.u.cmd.arg);
}
```

> 传输层只做"一帧一帧搬运"，不管重传。需要可靠传输时在 seq 上加 ack/重发，
> 命令/事件丢一条就是丢一次用户操作；状态帧丢了没关系（latest-wins）。

---

## 7. 资源占用（默认配置，32 位 ARM 上实测同量级）

v2 的 RAM 模型是"正比于当前屏实际绑定"，不与字段总数/屏幕数挂钩：

| 项 | 32 位目标上的大小 |
|---|---|
| `aiui_state`（id + type + 指针/数值） | 12 B |
| 待消费环 | `AIUI_PENDING_DEPTH` × 12 B（默认 16 → 192 B） |
| 命令 + 事件环 | 32×6 + 32×6 = 384 B（可调） |
| 每个"被绑定"的 subject | ≈ 56 B（`lv_subject_t`），只给用到的建 |
| 每个 RAM 字符串 subject | 2 × `AIUI_STR_LEN` = 48 B（默认最多 6 个） |
| 每个控件注册项 | 8 B（名字指针 + 对象指针），只保留当前屏 |
| 屏幕 | 只保留当前屏对象；屏幕表在 flash |
| `aiui_view` 固定开销 | ≈ 800 B |

`test_examples/demo-2s`（5 个 subject、1 个 RAM 字符串、约 10 控件/屏）的 host 仿真约 **2 KB** 中间件开销；
v1 的默认配置是 **≈ 14 KB**。字段数再多也不会线性增长——只有真正绑定到
控件的 subject 才占 RAM。

调整 `AIUI_PENDING_DEPTH` / `AIUI_MAX_BOUND_SUBJECTS` / `AIUI_MAX_WIDGETS_PER_SCREEN` /
`AIUI_MAX_RAM_STRINGS` / `AIUI_MAX_FMT_BINDINGS` 即可继续压缩。

---

## 8. 新平台自检清单

1. `-std=c99`（或 C11），无 VLA、无 `//` 之外的扩展依赖。
2. 打开 `-DAIUI_WITH_STDIO=0`（除非确实要文件加载/ stdout 报表）。
3. 链接一个 port 实现（host / bare / 自己写）。
4. 跑 `tests/test_protocol.c`：它检查**字节布局**，能立刻发现大小端/对齐问题。
5. 跑 `tests/test_bus.c`：它检查 coalescing、环形队列顺序、port 锁调用。
6. 如果目标是大端：不用改代码，`protocol.c` 显式按字节拼装。
