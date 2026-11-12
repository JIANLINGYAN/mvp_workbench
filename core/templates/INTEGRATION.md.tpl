# @PROJECT@ 便携 MVP 集成指南

本文说明如何把导出的 `@PROJECT@-mvp` 当作可丢进固件工程的组件使用。
API 名称保持英文；步骤面向板级工程师。

## 前提

- LVGL **9.x**（与生成时的 `@LVGL_VERSION@` 对齐；用你板子上已有的 LVGL 树，不要依赖本包里的拷贝——本包**不含** `lvgl/`）。
- 色深 **@COLOR_DEPTH@** bit，分辨率 **@WIDTH@ x @HEIGHT@**（见 `ui/ui.h` 的 `SCREEN_WIDTH` / `SCREEN_HEIGHT`，以及包内 `lv_conf.h` 的 `LV_COLOR_DEPTH`）。
- 你已经完成：`lv_init()`、注册 `lv_display`、注册输入设备（如有）。

## 三步接入

1. **加入构建**  
   把下列目录编进固件（或链接生成的 `lib@PROJECT@_mvp.a`）：
   - `mvp/`（含公开头 `mvp_app.h`、`mvp_config.h`）
   - `ui/`
   - `runtime/`
   - `user/`  
   CMake 示例：

   ```bash
   cmake -S . -B build -DLVGL_DIR=/path/to/lvgl
   cmake --build build
   ```

2. **调用 init / tick**（紧挨你的 LVGL port）

   ```c
   #include "mvp_app.h"

   lv_init();
   /* ... 注册 display / indev ... */
   mvp_init();

   /* 在 5ms 左右的 LVGL 定时器里： */
   lv_timer_handler();
   mvp_tick(/* now_ms */ lv_tick_get());
   ```

3. **映射事件与变量**

   ```c
   /* 编码器顺时针 / 按键 UP */
   mvp_send_cmd(MVP_CMD_UP);

   /* 产品侧写模型字段（见 mvp_config.h 清单） */
   mvp_set_var(MVP_VAR_SPEED, 42);
   int32_t v = mvp_get_var(MVP_VAR_BACKLIGHT);
   ```

完整命令 / 字段 / 屏 / 绑定清单见 `mvp/mvp_config.h`（根目录也有一份拷贝 `mvp_config.h`）。

## 启动画面

默认 bootstrap：`MVP_SCREEN_@BOOTSTRAP@`（由 IR 的 bootstrap 标记生成）。  
要改开机画面：改 `project.json` 里对应 screen 的 `"bootstrap": true`，然后重新 `generate` / `export --portable`，不要手改生成 C。

## 运行时 vs 生成物

| 类别 | 说明 |
|------|------|
| 生成 | 屏、命令枚举、导航边、displayBinds、菜单行为、`mvp_app` / `mvp_config` |
| 运行时 | `mvp_tick` 钩子、LVGL 动画/定时器、你在 `user/` 钩子里写的逻辑 |
| 不在本包 | SDL、`host/`、完整 LVGL 树、板级 display/indev 驱动 |

## 两种导出模式

| 模式 | 命令 | 产物 | 用途 |
|------|------|------|------|
| 完整（默认，兼容） | `python -m core.cli export @PROJECT@` | `dist/@PROJECT@-ui-bundle/` 含 `lvgl/` + `port/sdl` + `host/` | PC 仿真 |
| 便携 | `python -m core.cli export @PROJECT@ --portable` | `dist/@PROJECT@-mvp/` 无 SDL/host/lvgl 拷贝 | 固件 drop-in |

## 参考例程

`example/main_portable.c`：内存 framebuffer + `mvp_init` + scripted `CMD` 输入，无窗口。  
无脚本时会跑一小段空闲循环并打印 `STATE`；验证脚本会喂入与 KnobDash sim 相同的命令序列。
