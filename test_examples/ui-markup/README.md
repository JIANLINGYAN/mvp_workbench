# ui-markup — P0 共享一致性 fixture

`app.ui.xml` 是 **UI-MARKUP v1** 的一致性输入，供以下工作包独立开发：

- **A（标记前端）**：解析/校验后得到规范 IR；
- **B（二进制编译）**：IR → `ui.bin`；
- **C（C loader）**：加载 `ui.bin` 并构建 LVGL 控件树；
- **E（控制台/API）**：用同一份 IR 驱动场景、截图、覆盖率；
- **G（AI live 接口）**：对 fixture 做结构化编辑/自测。

## 不变量

1. 文件必须符合 `middleware/docs/UI-MARKUP.md`；只使用 9.5.0 策展词汇
   （`middleware/generator/aiui/lvgl95_vocab.json`）。
2. ID 稳定：`tests/`、trace、截图和文档都按这些 ID 引用；改名是破坏性变更。
3. 不依赖外部素材：字体用 builtin，图片/字体文件为可选。
4. 覆盖核心能力：theme token、subject/command/event、flex 容器、label/slider/button/switch、
   bind/event、rules/nav、scenario、shot、question。
5. **不要手改**由 CLI 生成的 IR / `ui.bin` / 截图 / 报告；只改 `app.ui.xml`。

## 期望

- A：`parse(app.ui.xml)` 无 error；错误码/行列信息可定位到具体属性。
- B：同一输入两次编译得到逐字节相同的 `ui.bin`（`sha256` 一致）。
- C：加载后 `home`/`settings` 两屏可构建；`temp_value` 绑定 `target_c`；点击
  `btn_plus` 发 `TEMP_UP`；滑杆发 `TEMP_SET`；切换 `child_lock_switch` 发
  `CHILD_LOCK_CHANGED`。
- E/G：场景 `temp_buttons`、`slider`、`nav`、`settings_controls`、`clamp` 全过；
  `home_idle`/`home_warm`/`settings` 三张截图可重现。

## 本地 mock

- `middleware/tests/python/fixtures/ui_live_stub.py`：LIVE-API v1 的桩服务，返回
  固定 status/state/tree/coverage/send 响应，供 E/G 在 sim 未就绪时开发。
  启动：`python3 -m middleware.tests.python.fixtures.ui_live_stub --port 8787`。
- C loader 在 B 完成前可使用 B 产出的最小 `ui.bin`，或由 A/B 的 golden 测试提供；
  fixture 本身不提交二进制。

## 后续

编译器落地后，本目录会增加：

```
expected.spec.json     由 aiui ui compile 生成（不手改）
expected.ui.bin        由 aiui ui compile 生成（不手改）
shots/*.png            由真实 LVGL live 截图生成（不手改）
```
