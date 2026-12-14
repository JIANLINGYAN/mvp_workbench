# ui-markup — live 验收 fixture（P0 共享一致性输入）

`app.ui.xml` 是 **UI-MARKUP v1** 的一致性输入，也是 **live 验收 fixture**：

- `python3 middleware/tooling/scripts/live_smoke.py` 把它复制进临时工程，跑完整 live
  回执链：`aiui live --sim real` → 6 个 scenario → `live inspect` → `live apply`（含
  坏编辑原子回滚）→ 真实截图 → 录制 trace → 控制台 HTTP 批准 →
  `aiui design approve --receipt` → `extract`/`lint`/`gen --check`/`design check`。
- 本目录 **不提交** 生成的 `ui.bin`/IR/截图/回执；只保留源标记与草稿样例。
- `app.ui.xml` 直接放在本目录根（不是 `design/app.ui.xml`）；脚本复制进临时工程的
  `design/app.ui.xml`，**不要**直接 `aiui live --project test_examples/ui-markup`
  （会在 fixture 目录里写 `design/`/`.aiui/`）。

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

## 本地 mock 与测试

- `middleware/tests/python/fixtures/ui_live_stub.py`：LIVE-API v1 的桩服务，返回
  固定 status/state/tree/coverage/send 响应（E/G 早期开发用；真实路径用
  `aiui live --sim real`）。
- 测试：`test_ui_markup.py`、`test_ui_bin.py`、`test_ui_markup_fixture.py`（A→B 接缝）、
  `test_live.py`（真实 sim 热重载，`AIUI_TEST_TOOLCHAIN=1`）、`test_ui_draft.py`
  （`drafts/` 草稿样例）、`test_gate.py`（回执/构建链/审计）、`test_cli_live.py`
  （CLI/MCP live 工具）与 `live_smoke.py`（端到端临时工程）。

## 草稿样例（`drafts/`）

`drafts/` 是 `ui_draft.draft_from_evidence()` 的 evidence→草稿 fixture（`image-note`、
`lvgl-c`、`html`、`unknown`），见 `drafts/README.md`；`DRAFTxxx` 为草稿级诊断，
`expected.json` 记录期望的编译结果/诊断/`DRAFTxxx`。草稿产物是 `design/draft.ui.xml`，
审阅后推广为 `design/app.ui.xml` 再走 live。

## 后续

本目录不提交生成物；真实截图由 `live_smoke.py` 在临时工程的 `design/shots/` 生成，
回执/批准在临时工程的 `design/approved/`。固件 C codegen from markup 落地后，再在本
目录增加 `expected.*` 的确定性 golden（只由 CLI 生成、不手改）。
