# Design brief — AURA Mini (demo-2s)

> 这是 `test_examples/demo-2s` 的 grill 记录，用来演示「输入 → 追问 → 固定格式 HTML →
> 用户批准」的完整形状。它不是真实产品需求，数值与文案均为演示。

## 1. 目标

- 产品/页面一句话：480×480 壁挂温控器的两个核心页面（主界面 + 设置），用来验证
  aiui 的设计闭环：HTML 原型可交互、可截图、可通过门禁、批准后能投影成代码。
- 参考来源：无外部参考图；本 demo 由维护者手工定义 spec，太阳图标由脚本生成。
  `test_examples/html/` 目录里的 AURA S1 是**后续外部 HTML 输入**的测试素材，**不是**本 demo 的原型，
  也不是固定格式的一部分。
- 成功标准（用户视角）：
  1. 主界面能通过 +/− 与滑杆调温，数值与模式文字同步；
  2. 能进入设置页调亮度、切儿童锁，再返回；
  3. 所有交互在 HTML 面板里可点、可录、可回放；
  4. 批准后 `aiui gen` 能冻结同一份 spec 的哈希。

## 2. 显示与输入

| 项 | 值 | 来源 | 已确认 |
|---|---|---|---|
| 分辨率 | 480 × 480 | user（demo 约定） | ☑ |
| 色深 | RGB565（16-bit） | user（demo 约定） | ☑ |
| 输入方式 | touch | user | ☑ |
| 语言 | en（演示用英文；CJK 在 P1） | user | ☑ |
| 目标 LVGL | 9.5.0 | 组件约定 | ☑ |

## 3. 屏幕与导航

| 屏幕 | 目的 | 进入方式 | 退出方式 |
|---|---|---|---|
| home | 温度显示、调温、进入设置 | 启动默认 / `GO_HOME` | `GO_SETTINGS` |
| settings | 亮度、儿童锁、返回 | `GO_SETTINGS` | `GO_HOME` / Back / Home |

## 4. 交互 / 状态

| 交互 | 触发 | 命令或事件 | 状态变化 | 视觉反馈 |
|---|---|---|---|---|
| 升温 | `btn_plus` 点击 | `TEMP_UP` | `target_c = target_c + 1`，clamp 10..30 | 大数字与滑杆同步 |
| 降温 | `btn_minus` 点击 | `TEMP_DOWN` | `target_c - 1`，clamp 10..30 | 同上 |
| 调温滑杆 | `temp_slider` 拖动 | event `TEMP_SET` | `target_c = arg` | knob/fill 跟随 |
| 进入设置 | `btn_settings` 点击 | `GO_SETTINGS` | 切到 settings | 屏幕切换 |
| 返回 | Back / Home | `GO_HOME` | 切回 home | 屏幕切换 |
| 亮度 | `brightness_slider` 拖动 | event `BRIGHTNESS_SET` | `brightness = arg`，0..100 | 数值 `%` 与 fill |
| 儿童锁 | `child_lock_switch` 点击 | event `CHILD_LOCK_CHANGED` | `child_lock = !child_lock` | 开关滑块 |
| 外部温度 | 面板事件按钮 | event `TEMP_SENSOR` | `target_c = arg` | 大数字更新 |
| 模式显示 | — | — | `mode` 只读 0..2，映射 Heat/Cool/Auto | 文字 |

## 5. 假设台账

| # | 条目 | 取值 | 来源 | 已确认 |
|---|---|---|---|---|
| 1 | 480×480 / touch（单指 tap，鼠标模拟）/ RGB565 | demo 约定 | user | ☑ |
| 2 | 温度范围 10..30 °C，初始 21 | demo 约定 | user | ☑ |
| 3 | 亮度 0..100，初始 70 | demo 约定 | user | ☑ |
| 4 | 儿童锁默认关 | demo 约定 | user | ☑ |
| 5 | 字体 Noto Sans（OFL-1.1），英文 | 维护者提供 | user | ☑ |
| 6 | 图标允许程序化生成 | 太阳图标，CC0 | user | ☑ |
| 7 | 不接真实硬件/传感器 | 用事件模拟 | user | ☑ |

> 真实项目里，1–7 中任何一条 `assumed` 且影响实现，都必须在 approve 前变成
> `user` 或从 spec 删除；对应 `open_questions` 的 `status` 必须是 `answered`。

## 6. 素材与字体

| 素材 | 类型 | 来源 / 许可 | 状态 |
|---|---|---|---|
| AURA MINI logo | 文字 | — | 有 |
| 太阳图标 | PNG 64×64 | aiui 脚本生成，CC0-1.0 | 有 |
| 字体 | Noto Sans Latin WOFF（Google Fonts 子集） | OFL-1.1，见 `assets/fonts/OFL-1.1.txt` | 有 |
| 产品照片/背景图 | — | — | 不需要 |

- 缺失素材裁决：本 demo 不需要用户提供素材；生成图标已获维护者授权。
- CJK：P1 接 `lv_font_conv` + Noto Sans SC 子集；当前只覆盖英文。

## 7. 性能与目标平台

- MCU / RAM / Flash：P0 只跑 PC 端 SDL；P1 用 arm-none-eabi-gcc 估算。
- 帧率预算：暂无硬预算；验收时记录 p95。
- 已有 LVGL 工程：无（demo 从零生成）。
- 设备接口：暂无；P2 接 UART/TCP 桥。

## 8. 明确不做

- 不做真实温控算法、不做传感器驱动、不做背光 PWM。
- 不做多语言切换、不做深色主题（P2）。
- 不做 7 屏完整复刻（那是后续 thermostat 示例的目标）。

## 9. 批准记录

- 用户原话：由维护者在 P0-A 验收时明确批准，见 `design/approved/approval.json`。
- 批准时间：见 approval.json 的 `created_at`。
- 批准产物哈希：spec / html / 每张 shot 的 sha256 均记录在 approval.json。
