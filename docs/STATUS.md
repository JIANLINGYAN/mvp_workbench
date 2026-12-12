# 实现状态

> 最后更新：2026-12-13。规范见 `docs/WORKFLOW.md`、`docs/PROTO-SPEC.md`。

## 里程碑

- **P0-A 设计闭环**：完成。
- **P0-B 生成与验证闭环**：完成（本仓库 fixture 全绿）。
- **P1/P2 广度**：部分完成（导入器为源码级；Figma/原生 IDE/设备传输桥仍在后续）。

## 已完成

### 设计（P0-A）

- 固定格式 HTML 运行时：spec 渲染、LVGL 子集控件、bind/events、rules/nav、
  设计期 IO 面板、`?shot=1`、`?selftest=1`。
- 手写校验器：`SPxxx` 错误码 + JSON Pointer + 修复提示；LVGL 不可表达直接拒绝。
- 自包含构建：字体/图片内联；字体用 `FontFace(ArrayBuffer)` 注册（避开
  headless Chromium 的 data-URI 字体随机失败）。
- 确定性截图：CDP 会话、精确视口/DPR、等 `document.fonts.ready` + 2 帧、重试。
- scenario 自测：`tap/set/expect subject/screen/widget`。
- 批准门禁：spec/shots/scenarios/brief/blocking/用户原话；冻结
  `design/approved/` + sha256；spec 改动自动失效并归档旧批准。

### 生成（P0-B）

- `aiui gen`：from approved HTML（内嵌 spec）→ contract v2 / IR v1 / panel manifest /
  presenter plan / scenario JSONL / reference PNG / contract C 头。
- C 代码生成：
  - `app_model.{h,c}`、`presenter.c`（seed）、`app.h`；
  - `ui_screens.c`、`ui_runtime.c`、`ui_assets_gen.c`、`ui_fonts_gen.c`；
  - `sim/sim_app.c`、`sim/CMakeLists.txt`；
  - `tests/{test_contract,test_ui,test_scenarios}.c` + headless display。
- 字体：`lv_font_conv` 把同一 TTF 转成 LVGL 字体；缺失时回退内置
  Montserrat 并记录 warning。
- C 运行时新增：`AIUI_BIND_CHECKED/DROPDOWN/HIDDEN_IF_TRUE/DISABLED_IF_TRUE/
  CLICK_EVENT/VALUE_CMD`、`SCREEN_READY`、host state cache、view 内省
  （WIDGETS?/TREE?/点击命中）。
- 仿真协议 v2：`CMD/EVENT/TAP/SET/STATE?/STATE k=v/WIDGETS?/SNAP/SCREEN?/SCREEN/
  TICK/TREE?/PERF?/QUIT`；SDL 窗口 + `--headless`。
- 构建：`aiui build`（CMake + GCC + LVGL 9.5 + SDL2，精确工具链发现）。
- 测试：契约、每屏构建、bind 触发、200 次切屏泄漏、场景（V/M 变体）。
- 验证：`aiui verify` 一次性完成 lint、gen 一致性、构建、测试、逐屏像素
  （热力图 overlay）、结构 F1、200 次切屏泄漏、heap/帧耗时门禁、HTML 报告。
- 像素热力图：`tools/vision/heatmap.py`（diff/overlay/side-by-side）。
- 性能/体积：`aiui perf`（heap/帧耗时）、`aiui size`（section 体积）。
- Web IO 面板：`aiui panel`（screens/commands/events/subjects/widgets TAP-SET/
  实时帧/点击命中/录制回放/参考对比热力图/状态树）。
- MCP：19 个工具，覆盖设计、生成、构建、测试、验证、性能、体积；批准工具
  强制 `user_confirmed`。
- 分发：`aiui install` / `fetch-lvgl` / `init` / `doctor`；
  `tools/scripts/bootstrap.sh` 可无 root 安装便携 GCC/CMake/SDL2/LVGL。
- ASAN：`aiui build --sanitize` + 10k 步 fuzz（随机 cmd/event/state/切屏），无崩溃。
- 资源：`aiui size` 输出 `.text/.rodata/.data/.bss` 的 host proxy；`perf` 输出
  heap/帧耗时。
- fixture：`fixtures/demo-2s` 已生成/构建/验证，stage=`verified`。

### 导入

- `aiui import lvgl-c --src <dir>`：源码级扫描 IDE 导出的 screen init、
  控件创建、pos/size、文本、字面颜色、圆角，产出 spec 草稿 + evidence；
  事件/字体/图片明确列为后续 grill 项。
- `aiui import ref`：图片/HTML 参考走 `design ingest`，HTML 会渲染参考图。
- `aiui import figma --file-key`：Figma REST（`FIGMA_TOKEN`）→ FRAME/TEXT/
  RECTANGLE/FRAME 节点 → spec 草稿；图片填充仍需单独导出。未在真实 token 下验证。
- 图片仅作像素参考；外部 HTML 不是固定格式原型。

## 未完成 / 后续

1. **Figma REST 导入**：`aiui import figma` 当前返回明确的未实现错误；需要 token
   与节点树 → IR 映射（P2）。
2. **原生 IDE 工程文件导入**：SquareLine `.spj` / GUI Guider `.guiguider` / EEZ
   工程文件（P2/P3，按需）。
3. **LVGL C 运行时内省**：当前是源码级解析；共享库 + dlopen 的对象树内省
   （可拿真实几何/样式/文本，事件仍需映射）是 P1/P2 增强。
4. **外部 HTML DOM 结构导入**：目前是像素参考。
5. **CJK 字体**：需 Noto CJK 子集 + `lv_font_conv`；当前 demo 英文。
6. **设备传输桥**：UART/TCP + 远程面板；目前 sim 为本地 pipe。
7. **ASAN/fuzz 进 verify**：已有泄漏/场景门禁，ASAN 可选构建尚未接入 CI。
8. **Windows / 9.3/9.6 矩阵**：CMake/工具链按 Linux 验证；兼容层已留。
10. **CI workflow**：本地 `tools/scripts/verify.sh` 已可跑；GitHub Actions 未加。

## 本地工具链

本机没有系统 gcc/cmake/SDL2；`tools/scripts/bootstrap.sh` 用 apt 包（无需 root）
解压到 `.tools/sysroot`，并提供 `.tools/bin/{gcc,cmake,ctest,make}` 包装。
`.tools/` 不入库。`tools/scripts/bootstrap.sh --check` 可自检。
