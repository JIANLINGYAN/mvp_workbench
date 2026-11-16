# 第二个 LVGL 示例：Tymphany PA / 调音台 LCD 160×128

参考实现：`C:\Users\Penn.Xie.TYMPHANY\Downloads\Tymphany-LCD-160x128.html`
（工作区内的可读副本：`docs/_tymphany_lcd_source_trimmed.html`，已剔除 240KB 内嵌字体）

## 参考规模

- 逻辑分辨率 **160×128**（HTML 里放大 3× 显示）
- 设备外观：3 个通道小旋钮 + 1 个主编码器 + Back 键 + LCD 下方提示行
- `PAGES` 注册表：**68 个页面**，含 arc 页、列表页（滚动/焦点/调节）、EQ/PEQ/HPF、FX、
  Gate/Compressor/Ducking/Limiter、输出、Mixout、Settings（TWS/NFC/节能/屏保/无线）、
  Soundcheck、多个 popup，以及 `knobSnake` 彩蛋
- 内容以 DSP 取值表为主（EQ 频率/增益/Q、压缩比/阈值、门限等）

## 范围：全部 68 页，不分阶段

不做子集、不交"第一阶段"，参考里的每一页都要实现。

1. **设备外观 + LCD 外框**：160×128、暗色主题、提示行文案与配色对齐参考。
2. **全部页面**：`startup` / `mainMenu` / `lock` / `channelVolume` / `knobSnake` /
   全部 `standardListPage` 家族（input、各 EQ、FX、Gate、Compressor、Ducking、
   Output、Limiter、Mixout、Settings 全家、Soundcheck…）以及全部 load/save/delete
   预设页和 popup。
3. **IO 契约**：3 个通道旋钮 + 主编码器（正转/反转/按下）+ Back 键 → IR 命令。
4. **README.md**：逐页列出 68 页的实现状态（已实现 / 部分 / 有意偏差及原因）、
   如何运行、如何对应 MVP 架构。

实践建议：

- **数据驱动**，不要一页一手写。参考里的取值表（EQ 增益/频率/Q、主音量/通道电平 dB、
  压缩/门限/Ducking/Limiter/FX 参数表）先搬进 IR 或 model 层表，再由**一个**列表页渲染器
  + **一个** arc 页渲染器覆盖整族。
- 页面注册表要与参考一致：相同 page id、相同菜单文案、相同顺序、相同返回目标，
  这样页面索引才对得上。
- popup 是**覆盖层**不是页面，底层页要保持挂载（参考里 popup 背后能看见上一页）。
- `knobSnake` 是彩蛋；架构上代价小就实现，若有取舍必须在 README 里明确写出来，
  不允许静默跳过。
- 分批推进、**每批都验证**（export → validate → check → build → sim 断言 + 截图），
  任何一批都不能让工程不可构建。

## 工程约定（沿用 KnobDash）

目录结构、`mcp-steps/`、`user/` 钩子、验证命令、以及那些踩过的坑，
见 `MCP-GUIDE.md` §4/§7 与 `projects/KnobDash/README.md`。

关键红线：

- `project.json`（IR）是唯一真值；`mvp/`、`ui/` 都是生成物，禁止手改。
- 控件名在 EEZ 里是 **`identifier`** 字段，不是 `name`。
- 尺寸必须用 px（不给显式像素尺寸的 label 会塌成 `LV_SIZE_CONTENT`）。
- `settings.general.darkTheme` 必须为 `true`。
- 禁止用 `SCREEN_LOAD_START` 触发导航（会死循环）。
- 导航要有两个入口：控件 `CLICKED` → 节点 `@seqin`（人可在 EEZ 里点），
  以及 `mvp:cmd:<CMD>` 引脚（MVP/SDL 注入）。
- 单向依赖：`port → view → nav → presenter → model → domain`；只有 view/nav/port 可包含 LVGL。
- 演示代码必须在 `MVP_DEMO_SIMULATION` 宏后面（上位机可关闭）。