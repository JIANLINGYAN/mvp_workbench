# KnobDash · 160×120 旋钮仪表（示例工程 #1）

工作台的**第一个示例工程**，也是 MCP 工具面的回归用例。

- **设计来源**：`deepseek_html_20261112_c1da46.html`（网页版「LVGL Demo · 160×120 · Knob Only」）
- **复刻方式**：界面**全部由 MCP（`eez-mvp-bridge`，46 个工具）从零创建**，没有手写一行界面 C；
  `mvp/` 与 `ui/` 都由 `project.json` 生成。
- **屏幕**：160×120、LVGL 9.3.0、色深 32；三页 62 个控件，纯旋钮（编码器）操作。

| RIDE | TRIP | SETTINGS | SETTINGS 编辑态 |
|---|---|---|---|
| ![RIDE](shots/zoom_ride.png) | ![TRIP](shots/zoom_trip.png) | ![SETTINGS](shots/zoom_settings.png) | ![EDIT](shots/zoom_settings_edit.png) |

---

## 1. 操作逻辑（与网页版一致）

| 动作 | RIDE | TRIP | SETTINGS |
|---|---|---|---|
| 旋钮顺时针 `UP` | → TRIP | → SETTINGS | 焦点上移 / 调整态下 +1 档 |
| 旋钮逆时针 `DOWN` | → SETTINGS | → RIDE | 焦点下移 / 调整态下 −1 档（toggle 置 0） |
| 按下 `PUSH` | → SETTINGS | → SETTINGS | 进入/退出调整态 |
| 返回 `BACK` | — | — | → RIDE |

进入 SETTINGS 时焦点复位到第一行、退出编辑态（`user/app_model_hooks.c`）。
`SETTINGS` 的 `UP/DOWN/PUSH` 先被通用菜单逻辑消费（`mvp/model/menu_behaviour.c`），
所以这三条命令不会触发页面跳转。

## 2. 数据流

```
KnobDash.eez-project ──export_mvp──▶ project.json（IR，唯一真源）
                                        ├─▶ mvp/     纯 C 骨架（domain/model/presenter/view）
                                        └─▶ ui/      LVGL 页面树
                                                └─▶ sim_sdl.exe（SDL2 仿真）
KnobDash.io.json     ──export_mvp──▶ IR inputs[] / outputs[]（IO 契约投影）
```

## 3. 用到的 MCP 工具（131 次调用）

调用序列保存在 `mcp-steps/`，可用 `scripts/mcp-cli.mjs` 原样重放（换一个空工程目录即可）。

| 阶段 | 步骤文件 | 次数 | 工具 |
|---|---|---|---|
| 建界面 | `mcp-steps/steps-design.json` | 65 | `create_project` ×1、`create_page` ×2、`create_widget` ×62 |
| 导出 | `mcp-steps/steps-export.json` | 2 | `get_project`、`export_mvp` |
| 建架构 | `mcp-steps/steps-ir.json` | 36 | `expose_model_field` ×13、`add_mvp_command` ×4、`add_navigation` ×7、`set_screen_menu` ×1、`add_display_bind` ×11 |
| IO 契约 | `mcp-steps/steps-io-contract.json` | 1 | `set_io_contract`（5 输入 / 3 输出 / 面板布局，并保留 devices） |
| 仿真验证 | `mcp-steps/steps-sim.json` | 26 | `add_io_device`、`sim_start`、`emit_io_event`、`sim_send`、`assert_state` ×9、`capture_screenshot` ×6、`sim_stop` |

复现（PowerShell，工作台根目录）：

```powershell
node scripts/dash-steps.mjs                      # 参数化生成 62 个控件的 create_widget 序列
node scripts/mcp-cli.mjs --steps projects/KnobDash/mcp-steps/steps-design.json --out result-design.json
node scripts/mcp-cli.mjs --steps projects/KnobDash/mcp-steps/steps-export.json --out result-export.json
node scripts/mcp-cli.mjs --steps projects/KnobDash/mcp-steps/steps-ir.json     --out result-ir.json
node scripts/mcp-cli.mjs --steps projects/KnobDash/mcp-steps/steps-io-contract.json --out result-io-contract.json
python -m core.cli build KnobDash
node scripts/mcp-cli.mjs --steps projects/KnobDash/mcp-steps/steps-sim.json    --out result-sim.json
```

> `scripts/mcp-cli.mjs` 是一个零依赖的 stdio JSON-RPC 客户端：拉起
> `EEZ-Studio-MVP/resources/app/build/mvp-bridge/mcp-server.js`，依次执行步骤文件里的
> `{tool, args}`，把文本结果和 `capture_screenshot` 返回的图片落盘。
> MCP server 本身仍是标准 stdio，没有端口。

## 4. IR 结构（`project.json`）

| 项 | 数量 | 内容 |
|---|---|---|
| screens | 3 | `RIDE`（bootstrap）/ `TRIP` / `SETTINGS` |
| widgets | 62 | 每页 6 个框架件（状态栏、提示条、时钟/温度/油量）+ 页面内容 |
| fields | 13 | `speed gear rpm fuel backlight units clock focus_settings adjust_settings trip_dist trip_time avg_speed fuel_used` |
| commands | 4 | `UP` / `DOWN` / `PUSH` / `BACK` |
| flows | 7 | RIDE↔TRIP、RIDE/TRIP→SETTINGS、SETTINGS→RIDE(BACK) |
| menu | 1 | SETTINGS：3 行、行高 27、焦点框 `frame`、`focus_settings` / `adjust_settings` |
| displayBinds | 11 | 数值与枚举 → 文本（`"%d km/h"`、`km/h｜mph`、`N｜1..5`、`"%d%%"` 等） |
| inputs | 5 | 由 IO 契约投影：4 个旋钮事件 + 1 个油量传感器 |

## 5. IO 契约与虚拟外设（`KnobDash.io.json`）

IO 是**侧车文件**（side-car）：改 IO 不碰 `.eez-project`，也不进页面设计。

| 分类 | 内容 |
|---|---|
| 契约头 | `version: 1`、`id: KnobDash`、`description`、`panel: 160×128 dark` |
| inputs ×5 | `knob_cw`→`CMD UP`、`knob_ccw`→`CMD DOWN`、`knob_press`→`CMD PUSH`、`btn_esc`→`CMD BACK`（kind `key`）；`fuel_sensor`→`SET fuel`（kind `sensor`，0–100） |
| outputs ×3 | `speed` / `gear` / `backlight`（读 `STATE?` 回显） |
| devices ×1 | `knob`（kind `encoder`）：`cw→UP`、`ccw→DOWN`、`press→PUSH`、`escape→BACK` |
| 面板 | 每个点带 `panel{x,y,w,h}`，`get_io_panel` 直接渲染成 8 个控件（`line` 字段就是它要发的管道行） |

数据流：`KnobDash.io.json` →（`export_mvp` 投影）→ IR `inputs[]`（5 条，`kind` 变 `button`/`sensor`、
`bind.type` 变 `cmd`/`field`）→ `core.cli generate` 写出 `io.json`（v2 投影，供 C 侧 IO 表）；
`devices`/`scenarios` 由 `core.project.generate` 原样带过去。

驱动方式（都实测过）：

```text
emit_io_event    {device:"knob", event:"cw"}       -> CMD UP      （本示例用它从 RIDE 翻到 TRIP）
io_dispatch      {input:"knob_press"}              -> CMD PUSH
set_sensor_value {device:"fuel_sensor", value:42}  -> SET fuel 42
```

> ⚠️ `set_io_contract` 是**整文件替换**：只写你传入的文档。要保留 `devices`/`scenarios`
> （以及 `fields`/`flows` 投影），必须把现有内容一起传进去 ——
> `mcp-steps/steps-io-contract.json` 就是这么做的；只传 `{version,id,inputs}` 会把外设冲掉。

## 6. 设计态 = 运行态（一致性保证）

早期版本里「EEZ Studio 画布看到的」和「SDL 仿真看到的」不一致：样式/弧线几何只存在于
运行时用户代码里，Flow 面板也是空的。现在**设计文件本身就是唯一的外观与行为真源**：

| 项目 | 落点 | 校验 |
|---|---|---|
| 尺寸 | 每个控件都是显式 px（`widthUnit/heightUnit = px`），画布与 C 用同一个盒 | `design-parity` 检查 `lv_obj_set_size` |
| 样式 | part 级（`MAIN` / `INDICATOR` / `KNOB`）× state，`pad_all` 展开成四边 | 颜色/字体逐项比对生成 C |
| 弧线 | `rangeMin/rangeMax/value/bgStartAngle/bgEndAngle/startAngle/endAngle/useAngle/rotation` + `knob=false` | 比对 `lv_arc_set_range/_bg_angles/_angles/_value` |
| 事件流 | `userPages[].components`（InputAction → changeScreen）+ `connectionLines` | IR 7 条边 ↔ 设计 7 条边、4 个命令 |
| 文本 | 标签文本、`text_align` 在固定盒内对齐 | 解码 C 字面量逐字比对 |

```powershell
node tools/design-parity.mjs KnobDash        # 266 项设计 ↔ IR ↔ C 比对
powershell -File tools/run-knobdash-verify.ps1   # 一条命令跑完重建/迁移/导出/编译/仿真/校验
```

改过 MCP 工具（`eez-studio/packages/mvp-bridge/*.ts`）之后**必须**执行
`scripts\sync-bridge.ps1`：它跑 `npm run build-src` 并把编译产物同步到
`EEZ-Studio-MVP/resources/app/build/mvp-bridge/`，否则便携版 Studio 仍在用旧 bridge。

手动验收（2 分钟）：`START-EEZ-MVP.bat projects\KnobDash\KnobDash.eez-project`

1. RIDE 页的环形应是 240° 开口、**无旋钮**、青色指示条，刻度/档位/RPM 条与 `shots/ride.png` 同构；
2. Flow 面板应能看到 4 个命令动作与 7 条 `InputAction → changeScreen` 连线；
3. SETTINGS 的焦点框、三行布局与 SDL 一致。

仍属**运行时**的部分（画布只显示空闲帧）：速度缓动、时钟走秒、背光遮罩、提示文案随状态变化。
画布的空闲帧（`0 km/h` / `N`）与仿真启动帧一致，这是刻意的。

## 7. 生成层 vs 手写层

| 层 | 文件 | 负责 |
|---|---|---|
| 设计文件 | `KnobDash.eez-project` | 静态外观真源（含 arc 量程/角度、INDICATOR/KNOB 样式、Flow 导航图） |
| IR 生成 | `project.json → mvp/*`、`ui/*` | 页面结构、样式、arc 几何、菜单焦点/调整规则、display binds |
| 用户代码 | `user/app_view_hooks.c` | **仅运行时**：速度缓动（arc value + 指示色）、档位/RPM、时钟、背光遮罩、提示文案、编辑态高亮 |
| 用户代码 | `user/app_model_hooks.c` | 进入 SETTINGS 时复位焦点、离开时退出编辑态 |

用户代码只落在 `user/`，`python -m core.cli generate KnobDash` 重生成骨架时不会被覆盖。

**设计态 vs 运行态（诚实边界）**：Studio 画布与 SDL 的静态构图应对齐（状态栏、11 刻度、档位、5 根 RPM、三行菜单、焦点框、240° 无旋钮环）。画布用 `field.init` / `previewValue` 显示代表值；速度缓动、时钟跳动、背光遮罩、提示文案切换只存在于仿真。`add_mvp_command` / `add_navigation` 会双写进 EEZ Flow（InputAction → changeScreen），可用 `get_flow` 读回。

## 8. 验证结果

- `python -m core.cli validate KnobDash` → `valid: true`
- `python -m core.cli check KnobDash` → `valid: true`（单向依赖 `port → view → nav → presenter → model → domain`）
- IO：`get_io_contract` 返回 5 输入 / 3 输出；`get_io_panel` 返回 8 个控件；`list_io_devices` 返回 1 个外设
- 仿真 9 条 `assert_state` 全通过：RIDE →（**IO 事件** `knob.cw`）TRIP → SETTINGS → 焦点 0→1 →
  进入调整 → `units` 0→1 → BACK 回 RIDE → 再次进入 SETTINGS（焦点复位 0）→ 调整背光 80→70
- 截图：`shots/`（160×120 原始 + `zoom_*.png` 3 倍最近邻放大）

## 9. 已知差异（都是平台能力边界，不是缺陷）

| 网页版 | 本工程 | 原因 |
|---|---|---|
| 状态栏 5.5 px、提示条 5 px 字 | 统一 8 px | LVGL 内置 Montserrat 最小 8 px；提示文案按状态缩短（`ROTATE:SEL ENTER:EDIT ESC:BACK`） |
| SVG 线性渐变环（青→绿→红） | 单色随速度插值 | LVGL arc 指示器无渐变；`speed_color()` 做同样三色插值 |
| 编辑态 `‹ 80% ›` 箭头 | 黄色边框 + 黄色数值 | 46 px 数值列放不下箭头，且生成器的菜单高亮是通用样式，由用户层覆写 |
| 速度表刻度（SVG 11 条线） | 11 个 1×6 的 obj，`transform_angle` 旋转 | LVGL 的 arc 无内建刻度；`lv_scale` 不在控件白名单 |
| 触摸/点击 | 只走旋钮命令 | 本示例聚焦编码器；要加触摸用 `bind_widget_event`（CLICKED → PUSH 等） |
| 页面循环 0→1→2→0 | SETTINGS 上旋钮被菜单消费，不翻页 | 与网页版一致（SETTINGS 上旋钮用于选行/调值） |

**Studio 运行/调试 vs SDL 仿真**：运行/调试用 EEZ 内嵌 LVGL——在画面上点击或按键，走的是
widget 事件（如 `CLICKED`）连到导航节点 `@seqin` 的 EEZ Flow。SDL 仿真（F7）打开独立
「虚拟 IO 控制台」，外设事件发 `CMD <NAME>`，注入同一导航节点的 `mvp:cmd:<CMD>` 引脚。
两条入口并存，都要能翻页；IO 面板只属于 SDL 控制台，不在运行/调试布局里。

## 11. 移植到板端（portable export）

```powershell
python -m core.cli export KnobDash --portable --out dist\portable
```

产物 `dist/portable/KnobDash-mvp/`：`mvp/`（含公开 API `mvp_app.h` + 配置 `mvp_config.h`）、
`ui/`、`runtime/`、`user/`、`example/main_portable.c`、`CMakeLists.txt`、`lv_conf.h`、`INTEGRATION.md`。
**不含** `lvgl/`、`port/sdl`、`host/` —— 它是要塞进你固件的组件，不是仿真器。

接入三步：

1. 把 `mvp/ ui/ runtime/ user/` 加进你的构建，LVGL 用你自己的 9.x（`-DLVGL_DIR=...`，CMake 会产 `libKnobDash_mvp.a`）；
2. `lv_init()` + 注册 display/indev 之后调 `mvp_init()`；
3. 在你的 LVGL 定时器里调 `mvp_tick(ms)`，把按键/编码器接到 `mvp_send_cmd(MVP_CMD_UP)`。

变量走 `mvp_set_var(MVP_VAR_FUEL, 42)` / `mvp_get_var(...)`；命令、字段、控件绑定的完整清单在
`mvp/mvp_config.h`，接入说明在 `INTEGRATION.md`。`mvp_app.h` 只依赖 `stdint.h`/`stdbool.h`，
纯 C 固件可以直接包含。

验证：`powershell -File tools\verify-portable.ps1` —— 导出 → **只用 LVGL（无 SDL/engine）** 编译 →
无窗口脚本驱动 9 条跳转断言。

### 内存（嵌入式必看）

移植包的 `lv_conf.h` **不再沿用仿真器的 512 kB 堆**。`export --portable` 按设计规模估算：

```
LV_MEM_SIZE = 控件数x180B + 带样式控件x120B + labelx48B，x2.5 余量，向上取 4 kB
```


导出规则只带**这个项目用得到的东西**：

| 项 | 仿真器配置 | 移植包 | 说明 |
|---|---|---|---|
| 控件开关 | 55 项 | **2 项**（ARC / LABEL） | 日历/键盘/图表/tabview 等 29 个未使用控件关闭 |
| 字号 | 11 个 | **5 个**（设计实际用到的） | LV_FONT_DEFAULT 指向其中最小档 |
| LVGL 堆 | 512 kB | **53 kB** | 按控件数估算，可用 -DLV_MEM_SIZE 覆盖 |
| demos/examples/ThorVG | 编译 | **不编译** | CONFIG_LV_BUILD_* 关闭 |

裁剪清单写在生成的 lv_conf.h 注释里，需要全量时加 -DLV_BUILD_ALL_WIDGETS=1。
KnobDash（62 控件）得到 **52 kB**，是原来的 1/10。这只是起点：用 `-DLV_MEM_SIZE=...` 覆盖，
或直接改 `lv_conf.h`。显示/帧缓冲由集成方自己分配，不计入此项。53 kB 下 9 条跳转实测全通过。

构建成本：移植 CMake 只编 LVGL 库本体（`CONFIG_LV_BUILD_DEMOS/EXAMPLES` 与 ThorVG 均关闭，
省掉约 300 个用不到的目标文件），`lv_conf.h` 只保留本项目用到的 5 个字号
（`LV_FONT_DEFAULT` 同步指向其中最小的一档，否则主题会引用不存在的 14 号）；
脚本默认按 CPU 核数 `--parallel` 编译，可用 `MVP_JOBS` 覆盖。首次全量约 7 分钟，
之后增量 10 秒左右。

## 12. 目录

```
KnobDash/
  KnobDash.eez-project   EEZ 设计文件（可用 START-EEZ-MVP.bat 打开继续手绘）
  KnobDash.io.json       IO 契约 + 虚拟外设（knob 编码器 + 油量传感器 + IO 面板布局）
  io.json                IR 的 IO 投影（v2，生成物）
  project.json           IR，唯一真源
  mvp/                   生成的纯 C 骨架（勿手改）
  ui/                    生成的 LVGL 页面树（勿手改）
  user/                  手写逻辑（唯一落点）
  shots/                 仿真截图
  mcp-steps/             MCP 步骤与结果（可重放）
```

## 演示逻辑开关

本工程自带一段台架演示代码（车速漂移、本地时钟、软件调光），让 UI 在桌面上动起来。
接真实产品时用不上它，所以有一个开关：

- 虚拟 IO 控制台工具栏的「演示逻辑」勾选 +「应用并重编译」；
- 或 MCP set_demo_mode { simulation: false } 后重新 export_mvp / uild；
- 或直接改 KnobDash.io.json 的 demo.simulation。

关掉后生成代码里 MVP_DEMO_SIMULATION 为 0，演示函数被宏裁掉，
UI 只接受外部 CMD / SET，由板子或上位机完全接管。
