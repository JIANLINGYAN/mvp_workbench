# 增量生成（incremental generation）

## 为什么

功能更新后重新生成，不应把整个 `ui_screens.c` / `test_ui.c` 全部替换。aiui 用稳定 ID、
按屏幕拆分、内容哈希写入和 baseline 冲突检测，让 `git diff` 只落在真正变化的单元。

## 稳定 ID

`.aiui/ids.json`（入库）保存 subject/command/event/screen 的永久 id：

```json
{"subjects":{"target_c":0,"mode":1},"next":{"subjects":2,...}}
```

- 新名字只在末尾分配，旧名字永不复用。
- 删除的条目保留 id 槽位（contract 中空名字/reserved），后续 id 不平移。
- `contract_gen.h` 输出显式 enum 值；`contract.json` 每条带 `id`。

## 文件布局

```text
ui/src/screens/<screen>.c       # 每屏 build 代码
ui/src/ui_screens.c             # 聚合表
ui/src/review_panel_gen.c       # 交互面板描述
contract/gen/aiui/*             # 稳定 enum/schema
sim/sim_app.c                   # 稳定壳 + 生成表
tests/...                       # 契约/场景/输入/fuzz 测试
```

（后续可把 panel/tests 进一步按屏拆分；当前已保证屏幕代码和 contract 不整文件重写。）

## 安全更新

```bash
aiui gen --plan --json          # 只看计划，不写盘
aiui gen --json                 # 只写变化文件；未变文件 mtime 不变
aiui gen --force                # 覆盖被手改的生成文件
aiui gen --adopt <path>         # 把生成文件转成 user-owned
aiui gen --new                  # 冲突时写 .new，不动原文件
aiui gen --migrate              # 旧布局迁移（当前安全更新）
```

规则：

- 内容相同 → 不写；
- 内容变化且当前哈希 == baseline → 原子写；
- 当前哈希 != baseline（手改）→ 默认 `E_GENERATED_MODIFIED`；
- 删除只发生在哈希匹配 baseline 的生成文件；
- seed（`app.h`/`presenter.c`/`budget.json`/`sim/CMakeLists.txt`）只在缺失时创建；
- user 文件（`app/src/user_*`、`ui/src/components_user.c`、`tests/scenarios/user/*`）永不触碰。

## 语义 diff

`gen --json` / `--plan` 输出 `semantic`：

- screens/subjects/commands/events 的增删；
- panel controls 增删；
- `update` 的 added/changed/unchanged/conflicts。

## 与现有工程

- 新项目：`sim/CMakeLists.txt`（seed）+ `sim/aiui_gen.cmake`（生成）。
- 已有工程：`aiui integrate` 插入标记块 include `aiui_gen.cmake`，不覆盖用户 CMake。
- 旧单文件布局：`--migrate` 一次性拆分；之后增量。
- 首次迁移会有一次较大 diff，这是最后一次整体布局变化。

## 测试

`middleware/tests/python/test_incremental.py` 覆盖：

- 插入 subject 不改变已有 enum；
- 删除后 id 保留；
- 二次 gen 无变化、mtime 不变；
- 手改生成文件冲突；
- `--force` / `--new`；
- 每屏文件独立。
