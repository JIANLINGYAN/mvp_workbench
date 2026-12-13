# aiui — 可移植的 LVGL 解耦中间件

把 UI（V）和业务（M）用 **状态 + 事实** 隔开，并且**不假设任何操作系统**。

```
M（纯 C）  ── subject 最新值 ──▶  bus  ──▶  V（LVGL / fake）
          ◀── cmd / event ─────
```

- 核心 `libaiui.a`：**零 libc、零 OS、零 LVGL**，只有 `aiui_port_*` 5 个外部符号。
- 端口层：host / bare 两套现成实现，或自己写 30 行接 FreeRTOS/Zephyr/RT-Thread。
- 线上协议：定长、显式小端、CRC16，跨 CPU/编译器/进程字节一致。
- 可选 `libaiui_lvgl.a`：把 subject 绑到控件、把控件事件变成命令。
- 契约里**永远没有 widget id**：页面改版不影响 M。

---

## 目录

```
include/aiui/
  config.h      编译期尺寸与特性开关（可被 AIUI_CONFIG_FILE 覆盖）
  port.h        OS/编译器抽象：alloc / lock / log / tick
  version.h     版本与协议版本
  types.h       状态/命令/事件（定长、可序列化）
  schema.h      运行期契约 + 名字查找 + 范围收敛
  bus.h         唯一接缝：状态 latest-wins，命令/事件有序
  protocol.h    线上帧格式 + 增量解析器
  scenario.h    JSONL 剧本（内存 buffer 版，无 stdio）
  backend.h     测试用 V 接口
  lvgl_view.h   LVGL 适配器（可选）

src/
  bus.c schema.c scenario.c protocol.c   ← 核心，无 libc
  port_host.c port_bare.c               ← 端口实现
  scenario_stdio.c                      ← 可选：文件加载 + stdout 报表
  lvgl_view.c                           ← 可选：LVGL 绑定

generator/
  gen_contract.py                       contract.json → contract_gen.{h,c}
  aiui/                                 spec 校验 / 固定 HTML 原型 / 投影 / 生成
skills/                                 Agent 工作流
tooling/
  engine/                               SDL/LVGL 仿真宿主 + 原生 review
  vision/                               PNG 比较 / 热力图 / HTML 渲染
  devpanel/                             Web 开发面板（非人类验收）
  mcp/                                  MCP stdio server
  scripts/                              bootstrap.sh / verify.sh / ci.sh
docs/                                   PROTO-SPEC / WORKFLOW / 布局 / CI 等
tests/                                  protocol / bus 自检
tests/python/                           Python 单测 + 导入样例
bin/aiui                                CLI 启动器
```

---

## 构建

### CMake（推荐，任何平台）

```bash
cmake -S . -B build -DAIUI_WITH_HOST_PORT=ON -DAIUI_BUILD_TESTS=ON
cmake --build build
ctest --test-dir build
cmake --install build --prefix /path/to/sdk
```

消费方：

```cmake
find_package(aiui CONFIG REQUIRED)
target_link_libraries(app PRIVATE aiui::aiui aiui::host)   # 或 aiui::bare
```

### Makefile（快速验证）

```bash
make            # build/libaiui.a
make host       # build/libaiui_host.a（port_host + scenario_stdio）
make bare       # build/libaiui_bare.a
make lvgl       # build/libaiui_lvgl.a
make test
make install PREFIX=/path/to/sdk PORT=host LVGL=1
```

---

## 一个工程怎么用

1. 写 `contract.json`（subject / command / event）。
2. 用安装好的 `gen_contract.py` 生成 `contract_gen.{h,c}` 到**你自己的 build 目录**。
3. M 侧：实现 `aiui_app_hooks { init, tick }`，在 tick 里 `aiui_pop_cmd/event` 并 `aiui_pub_*`。
4. V 侧：`aiui_view_create()` + 绑定表；控件名字只属于 V。
5. 测试：`aiui_run_m_buffer()` / `aiui_run_v_buffer()`（或 host 版的 `*_file`）。

完整示范见 `test_examples/demo-2s`。

---

## 契约规则

| | 方向 | 语义 | 传输 |
|---|---|---|---|
| subject | M → V | 权威状态的当前值 | latest-wins，可丢中间值 |
| command | V → M | 用户意图 | 有序，不可丢 |
| event | V → M | 需要业务判断的输入事实 | 有序，不可丢 |

- 生成器 v2 会自动追加保留项：subject `SCREEN`（当前屏下标）与 event
  `SCREEN_READY`（V 加载完一屏后发出）；用户契约里禁止声明它们。
- v0.3 新增 bind：`AIUI_BIND_CHECKED` / `AIUI_BIND_DROPDOWN` /
  `AIUI_BIND_HIDDEN_IF_TRUE` / `AIUI_BIND_DISABLED_IF_TRUE` /
  `AIUI_BIND_CLICK_EVENT` / `AIUI_BIND_VALUE_CMD`。
- `AIUI_STATE_CACHE=1`（host/仿真）让 `aiui_latest()` 读到已被 V 取走的当前值；
  设备默认关闭。
- `aiui_view` 新增 `widget_count/name/obj/name_of/hit_test/screen_index/state`
  内省，供 `TREE?`、`WIDGETS?` 与 PC 面板点击命中。
- `aiui_view_cfg.viewport` / `aiui_view_create_in()`：屏幕根对象可挂到容器里，
  用于单窗口 review（左设备右面板）；为空时保持旧行为。
- `screen_ready_event` 在每屏加载后 post；`aiui_view_pump` 用端口 tick 推进 LVGL。
- 瞬时 UI 状态（hover/pressed/scroll/动画）**不进契约**。
- V 可以本地反应，但不能本地做业务决定。
- `aiui_pub_*` 在值没变时直接丢弃（`aiui_stat_coalesced()` 可观测），
  这是 slider → event → state → slider 环路的第二道保险。

## 线程模型

- LVGL 只在一个 task 里调；`aiui_view_pump()` 必须在 UI task 里。
- 其他 task 只 `aiui_post_cmd/event`；`bus.c` 里每次操作都包在
  `aiui_port_lock/unlock` 里，端口层决定是互斥锁、关中断还是空操作。
- 跨进程/跨 MCU：用 `aiui/protocol.h` 的帧格式，传输层（UART/TCP/pipe）自理。

## 已知边界

- 一个进程一个 `aiui_view`（LVGL 回调需要一个 view 指针）。
- 同一时刻只存在**当前屏**：切屏时先建新屏、加载后再删旧屏（嵌入式常规做法）。
  屏幕数没有编译期上限；`aiui_screen_def` 表放在 flash。
- `lv_subject` 只为"被绑定表引用到"的字段惰性创建，切屏不丢状态。
- 没有跨语言代码生成：`gen_contract.py` 只生成 C。
- 没有内建的可靠传输（ack/重传）；只在 `seq` 上留了钩子。


## 两种页面接入方式

| 页面来源 | 谁拥有屏幕生命周期 | 接法 |
|---|---|---|
| 为 aiui 写的页面（如 `test_examples/demo-2s`） | `aiui_view` | 声明 `aiui_screen_def[]` + 绑定表，切屏由 screen subject 驱动 |
| GUI Guider / 其他生成器 | 生成代码（`gg_load_screen_animation` + `auto_del`） | 不接管屏幕；在"屏幕加载完成"时把 subject 绑到控件，生成器留给用户的钩子只发命令 |

第二种模式的关键是：**生成代码里的业务钩子只 `aiui_post_cmd/event`，不直接改控件**；
M 改状态，再由绑定把值写回界面。导航归生成器，M 通过 `SCREEN_CHANGED` 事件同步。

移植到 FreeRTOS / Zephyr / 裸机、以及线上协议的细节，见 **[PORTING.md](PORTING.md)**。
