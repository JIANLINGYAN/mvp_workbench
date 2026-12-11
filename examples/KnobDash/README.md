# KnobDash — 中间件示例（160×120 / 3 屏）

用 `middleware/` 的 aiui 重写的 KnobDash：RIDE / TRIP / SETTINGS，
编码器 + 按键驱动，M 与 V 完全分开。

```
src/app_rules.c     M：模型 + 规则 + 驾驶模拟（无 LVGL）
src/ui_knobdash.c   V：3 个页面 + 绑定表（无业务）
src/main.c          demo / test-m / test-v
contract/           契约唯一真源
build/gen/          生成的 contract_gen.{h,c}
build/sdk/          中间件被**复制**到这里编译、安装
build/shots/        demo 输出的帧
```

## 跑

```bash
./run.sh          # 复制中间件 -> 编译 -> 测试 -> 出图
```

或者分步：

```bash
make all          # 1) copy middleware to build/sdk  2) install  3) build LVGL  4) link
make test         # M 只跑逻辑；V 只跑 LVGL
make demo         # 生成 build/shots/01..06.png
```

首次 `make` 会把 419 个 LVGL 源文件编成 `build/lvgl/liblvgl.a`（约 1–2 分钟），
之后复用。

## 它证明了什么

- `app_rules.c` 里没有一行 `lvgl.h`；`ui_knobdash.c` 里没有一行业务判断。
- **同一份 `scenario/knobdash.jsonl`**，`test-m` 只跑 M，`test-v` 只跑 LVGL：
  ```
  {"runner":"m","checks":8,"failures":0,"pass":true,"state_writes":30,"state_coalesced":17}
  {"runner":"v","backend":"knobdash-lvgl","checks":10,"failures":0,"pass":true}
  ```
- 中间件是**复制**到 `build/sdk/src` 后编译安装的，示例只 include
  `build/sdk/install/include`、只链接
  `build/sdk/install/lib/{libaiui,libaiui_host,libaiui_lvgl}.a`。
- 中间件现在没有 libc/OS 依赖：核心只调用 `aiui_port_*` 五个函数，
  换到 FreeRTOS/Zephyr/裸机时只需要换端口实现（见 `middleware/PORTING.md`）。

## demo 脚本

| 帧 | 内容 |
|---|---|
| 01_ride | RIDE，静止 |
| 02_ride_moving | 2 秒驾驶后，60 km/h，圆弧/转速/档位跟着变 |
| 03_settings | PUSH 进入设置，焦点在第 0 行 |
| 04_settings_units | 焦点移到 Units，PUSH 切到 mph |
| 05_settings_clock | 焦点移到 Clock，PUSH 切到 12h |
| 06_trip | BACK + ROTATE 到 TRIP，6 秒后里程/时间/均速 |

## 迁移到你的主仓库

| 这里 | 主仓库 |
|---|---|
| `contract/contract.json` | 新的 `contract/`（不要塞进 EEZ IR） |
| `src/app_rules.c` | `projects/<名>/mvp/{model,presenter}` + `user/app_model_hooks.c` |
| `src/ui_knobdash.c` | `projects/<名>/ui/` 的页面树 + 绑定表 |
| `build/sdk/lib/libaiui*.a` | `engine/vendor/aiui/` |
| `scenario/knobdash.jsonl` | `tests/transcripts/` |
